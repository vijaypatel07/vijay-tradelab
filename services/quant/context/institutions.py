"""Institution context: best-effort public NSE adapters, parsing and service.

Providers never fabricate values. Missing/failed sources return explicit
NO_DATA/ERROR statuses; rules are evaluated later in ``context.apply``.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Optional, Protocol

import httpx

from signals.config import SignalConfig

from .models import (
    DealRecord,
    DeliveryPoint,
    FlowSnapshot,
    FnoSnapshot,
    InstitutionsData,
    ShareholdingQuarter,
    SourceStatus,
)

logger = logging.getLogger("context.institutions")

_NSE_HOME = "https://www.nseindia.com"
_NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/",
}
_SHAREHOLDING_URL = "https://www.nseindia.com/api/corporate-share-holdings"
_DELIVERY_URL = "https://www.nseindia.com/api/historical/securityArchives"
_DEALS_URL = "https://www.nseindia.com/api/snapshot-capital-market-largedeal"
_FNO_URL = "https://www.nseindia.com/api/option-chain-equities"
_FLOWS_URL = "https://www.nseindia.com/api/fiidiiTradeReact"


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(value or ""))).strip()


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        cleaned = str(value).strip().replace(",", "").replace("%", "")
        if not cleaned or cleaned.lower() in {"-", "na", "n/a", "null", "none"}:
            return None
        try:
            num = float(cleaned)
        except ValueError:
            return None
    return num if math.isfinite(num) else None


def _parse_date(value: Any) -> Optional[date]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    raw = raw.split(" ")[0].split("T")[0]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%Y%m%d", "%b %d, %Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def _pick(row: dict[str, Any], *keys: str) -> Any:
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for key in keys:
        if key.lower() in lowered and lowered[key.lower()] not in (None, ""):
            return lowered[key.lower()]
    return None


def _extract_rows(payload: Any, keys: tuple[str, ...]) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for key in keys:
            value = _pick(payload, key)
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)]
            if isinstance(value, dict):
                nested = _extract_rows(value, keys)
                if nested:
                    return nested
    return []


# ---------------------------------------------------------------------------
# Parsers (pure, offline-testable)
# ---------------------------------------------------------------------------
def parse_shareholding_quarters(payload: Any) -> list[ShareholdingQuarter]:
    rows = _extract_rows(payload, ("data", "shareholding", "shareholdingPattern", "records", "results"))
    quarters: dict[date, ShareholdingQuarter] = {}
    for row in rows:
        q_end = _parse_date(
            _pick(row, "quarter_end", "quarterEnd", "quarter", "qtr", "toDate", "date", "period", "asOnDate")
        )
        if q_end is None:
            continue
        reported = _parse_date(_pick(row, "as_of", "asOf", "filed_at", "filedDate", "broadcastDate", "submissionDate"))
        fii = _num(_pick(row, "fii", "fii_pct", "fiiHolding", "fiiPct", "foreignInstitutionalInvestors"))
        dii = _num(_pick(row, "dii", "dii_pct", "diiHolding", "diiPct", "domesticInstitutionalInvestors"))
        mf = _num(_pick(row, "mf", "mf_pct", "mutualFunds", "mutualFundPct", "mfHolding"))
        promoter = _num(_pick(row, "promoter", "promoter_pct", "promoterHolding", "promoterPct"))
        pledge = _num(
            _pick(row, "promoter_pledged_pct", "pledged_pct", "promoterPledge", "pledgedPercentage")
        )
        quarters[q_end] = ShareholdingQuarter(
            quarter_end=q_end,
            as_of=reported,
            fii_pct=fii,
            dii_pct=dii,
            mf_pct=mf,
            promoter_pct=promoter,
            promoter_pledged_pct=pledge,
            source="NSE_SHAREHOLDING",
        )
    return [quarters[d] for d in sorted(quarters)]


def parse_delivery_points(payload: Any) -> list[DeliveryPoint]:
    rows = _extract_rows(payload, ("data", "delivery", "records", "results"))
    points: dict[date, DeliveryPoint] = {}
    for row in rows:
        day = _parse_date(_pick(row, "date", "DATE", "trade_date", "tradingDate", "dt"))
        pct = _num(
            _pick(
                row,
                "delivery_pct",
                "deliveryPct",
                "deliv_pct",
                "DELIV_PER",
                "deliveryToTradedQuantity",
                "deliv_per",
            )
        )
        if day is None:
            continue
        if pct is not None and pct > 1.0 and pct <= 100.0:
            pass
        points[day] = DeliveryPoint(date=day, pct=pct)
    return [points[d] for d in sorted(points)]


def parse_deal_records(payload: Any, *, symbol: str = "") -> list[DealRecord]:
    rows = _extract_rows(payload, ("data", "deals", "Table", "records", "results"))
    out: list[DealRecord] = []
    sym_u = symbol.strip().upper()
    for row in rows:
        row_sym = str(_pick(row, "symbol", "SYMBOL", "scrip", "scripSymbol") or "").strip().upper()
        if sym_u and row_sym and row_sym != sym_u:
            continue
        day = _parse_date(_pick(row, "date", "DATE", "dealDate", "dt"))
        if day is None:
            continue
        deal_type = str(_pick(row, "deal_type", "dealType", "type") or "BULK").upper()
        side = str(_pick(row, "side", "buySell", "buy_sell", "transaction") or "").upper()
        out.append(
            DealRecord(
                date=day,
                deal_type="BLOCK" if "BLOCK" in deal_type else "BULK",
                side=side,
                quantity=_num(_pick(row, "quantity", "qty", "QUANTITY")),
                price=_num(_pick(row, "price", "PRICE", "rate")),
                client=_clean(_pick(row, "client", "clientName", "CLIENT_NAME")),
            )
        )
    out.sort(key=lambda d: d.date, reverse=True)
    return out


def parse_fno_snapshot(payload: Any) -> Optional[FnoSnapshot]:
    if not isinstance(payload, dict):
        return None
    records = payload.get("records") if isinstance(payload.get("records"), dict) else payload
    if not isinstance(records, dict):
        return None
    data = records.get("data") or []
    if not isinstance(data, list) or not data:
        return None
    ce_oi = 0.0
    pe_oi = 0.0
    found = False
    for row in data:
        if not isinstance(row, dict):
            continue
        ce = row.get("CE") if isinstance(row.get("CE"), dict) else None
        pe = row.get("PE") if isinstance(row.get("PE"), dict) else None
        if ce is not None:
            oi = _num(ce.get("openInterest") or ce.get("oi"))
            if oi is not None:
                ce_oi += oi
                found = True
        if pe is not None:
            oi = _num(pe.get("openInterest") or pe.get("oi"))
            if oi is not None:
                pe_oi += oi
                found = True
    if not found:
        return None
    underlying = _num(records.get("underlyingValue"))
    prev_close = _num(records.get("underlyingPrevClose") or records.get("prevClose"))
    price_change = None
    if underlying is not None and prev_close not in (None, 0):
        price_change = (underlying - prev_close) / prev_close * 100.0
    pcr = (pe_oi / ce_oi) if ce_oi > 0 else None
    day = _parse_date(records.get("timestamp")) or date.today()
    expiry_dates = records.get("expiryDates") if isinstance(records.get("expiryDates"), list) else []
    if expiry_dates:
        parsed = _parse_date(expiry_dates[0])
        if parsed is not None:
            day = parsed
    return FnoSnapshot(
        as_of=day,
        pcr=round(pcr, 4) if pcr is not None else None,
        oi_change_pct=None,
        price_change_pct=round(price_change, 2) if price_change is not None else None,
        build_up="UNKNOWN",
    )


def parse_fii_dii_flows(payload: Any) -> Optional[FlowSnapshot]:
    rows = _extract_rows(payload, ("data", "flows", "records", "results"))
    if not rows:
        rows = [payload] if isinstance(payload, dict) else []
    if not rows:
        return None
    by_day: dict[date, dict[str, float]] = {}
    latest_day: Optional[date] = None
    for row in rows:
        day = _parse_date(_pick(row, "date", "DATE", "tradeDate", "dt"))
        if day is None:
            continue
        category = str(_pick(row, "category", "CATEGORY", "type") or "").upper()
        net = _num(_pick(row, "net", "netValue", "net_value", "NET_VALUE"))
        buy = _num(_pick(row, "buy", "buyValue", "buy_value", "BUY_VALUE"))
        sell = _num(_pick(row, "sell", "sellValue", "sell_value", "SELL_VALUE"))
        if net is None and buy is not None and sell is not None:
            net = buy - sell
        if net is None:
            continue
        bucket = by_day.setdefault(day, {})
        if "FII" in category or "FPI" in category or "FOREIGN" in category:
            bucket["fii"] = bucket.get("fii", 0.0) + net
        elif "DII" in category or "DOMESTIC" in category:
            bucket["dii"] = bucket.get("dii", 0.0) + net
        if latest_day is None or day > latest_day:
            latest_day = day
    if latest_day is None:
        return None
    bucket = by_day.get(latest_day, {})
    return FlowSnapshot(
        as_of=latest_day,
        fii_net=bucket.get("fii"),
        dii_net=bucket.get("dii"),
    )


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------
class ShareholdingProvider(Protocol):
    name: str

    def fetch(self, symbol: str, exchange: str) -> list[ShareholdingQuarter]: ...


class DeliveryProvider(Protocol):
    name: str

    def fetch(self, symbol: str, exchange: str, avg_days: int) -> list[DeliveryPoint]: ...


class DealsProvider(Protocol):
    name: str

    def fetch(self, symbol: str, exchange: str, lookback_days: int) -> list[DealRecord]: ...


class FnoProvider(Protocol):
    name: str

    def fetch(self, symbol: str, exchange: str) -> Optional[FnoSnapshot]: ...


class FlowsProvider(Protocol):
    name: str

    def fetch(self) -> Optional[FlowSnapshot]: ...


class _NseJsonClient:
    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._timeout = timeout
        self._client = client
        self._fetcher = fetcher

    def get(self, url: str, params: dict[str, str]) -> Any:
        if self._fetcher is not None:
            return self._fetcher(url, params)
        client = self._client
        owns = client is None
        if client is None:
            client = httpx.Client(timeout=self._timeout, follow_redirects=True, headers=_NSE_HEADERS)
        try:
            try:
                client.get(_NSE_HOME, headers=_NSE_HEADERS)
            except Exception:  # noqa: BLE001
                pass
            resp = client.get(url, params=params, headers=_NSE_HEADERS)
            resp.raise_for_status()
            return resp.json()
        finally:
            if owns:
                client.close()


class NseShareholdingProvider:
    name = "NSE_SHAREHOLDING"

    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._http = _NseJsonClient(timeout=timeout, client=client, fetcher=fetcher)

    def fetch(self, symbol: str, exchange: str) -> list[ShareholdingQuarter]:
        payload = self._http.get(_SHAREHOLDING_URL, {"index": "equities", "symbol": symbol.upper()})
        return parse_shareholding_quarters(payload)


class NseDeliveryProvider:
    name = "NSE_DELIVERY"

    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._http = _NseJsonClient(timeout=timeout, client=client, fetcher=fetcher)

    def fetch(self, symbol: str, exchange: str, avg_days: int) -> list[DeliveryPoint]:
        today = datetime.now(timezone.utc).date()
        start = today - timedelta(days=max(45, int(avg_days) * 3))
        payload = self._http.get(
            _DELIVERY_URL,
            {
                "from": start.strftime("%d-%m-%Y"),
                "to": today.strftime("%d-%m-%Y"),
                "symbol": symbol.upper(),
                "dataType": "priceVolumeDeliverable",
                "series": "ALL",
            },
        )
        return parse_delivery_points(payload)


class NseDealsProvider:
    name = "NSE_DEALS"

    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._http = _NseJsonClient(timeout=timeout, client=client, fetcher=fetcher)

    def fetch(self, symbol: str, exchange: str, lookback_days: int) -> list[DealRecord]:
        payload = self._http.get(_DEALS_URL, {"symbol": symbol.upper()})
        return parse_deal_records(payload, symbol=symbol)


class NseFnoProvider:
    name = "NSE_FNO"

    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._http = _NseJsonClient(timeout=timeout, client=client, fetcher=fetcher)

    def fetch(self, symbol: str, exchange: str) -> Optional[FnoSnapshot]:
        payload = self._http.get(_FNO_URL, {"symbol": symbol.upper()})
        return parse_fno_snapshot(payload)


class NseFlowsProvider:
    name = "NSE_FLOWS"

    def __init__(
        self,
        *,
        timeout: float = 6.0,
        client: Optional[httpx.Client] = None,
        fetcher: Optional[Callable[[str, dict[str, str]], Any]] = None,
    ) -> None:
        self._http = _NseJsonClient(timeout=timeout, client=client, fetcher=fetcher)

    def fetch(self) -> Optional[FlowSnapshot]:
        payload = self._http.get(_FLOWS_URL, {})
        return parse_fii_dii_flows(payload)


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------
_SOURCE_SPECS: tuple[tuple[str, str], ...] = (
    ("shareholding", "Shareholding (FII/DII/MF & promoter pledge)"),
    ("delivery", "Delivery percentage"),
    ("deals", "Bulk/block deals"),
    ("fno", "F&O open interest / PCR"),
    ("flows", "Market FII/DII flows"),
)


class InstitutionsService:
    def __init__(
        self,
        config: SignalConfig,
        *,
        shareholding_provider: Optional[ShareholdingProvider] = None,
        delivery_provider: Optional[DeliveryProvider] = None,
        deals_provider: Optional[DealsProvider] = None,
        fno_provider: Optional[FnoProvider] = None,
        flows_provider: Optional[FlowsProvider] = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        timeout = config.context.provider_timeout_seconds
        self._config = config
        self._now_fn = now_fn
        self._shareholding = shareholding_provider or NseShareholdingProvider(timeout=timeout)
        self._delivery = delivery_provider or NseDeliveryProvider(timeout=timeout)
        self._deals = deals_provider or NseDealsProvider(timeout=timeout)
        self._fno = fno_provider or NseFnoProvider(timeout=timeout)
        self._flows = flows_provider or NseFlowsProvider(timeout=timeout)

    def _disabled_statuses(self, detail: str) -> tuple[SourceStatus, ...]:
        return tuple(SourceStatus(name=label, status="DISABLED", detail=detail) for _, label in _SOURCE_SPECS)

    def fetch(
        self,
        symbol: str,
        exchange: str,
        *,
        as_of: date,
        refresh: bool = False,
    ) -> InstitutionsData:
        cfg = self._config.context
        ins = cfg.institutions
        if not (cfg.enabled and ins.enabled):
            return InstitutionsData(
                source_statuses=self._disabled_statuses("Institutions context disabled in config.")
            )

        statuses: list[SourceStatus] = []
        flags: list[str] = []

        # Shareholding
        quarters: list[ShareholdingQuarter] = []
        if not ins.shareholding_enabled:
            statuses.append(
                SourceStatus(
                    name="Shareholding (FII/DII/MF & promoter pledge)",
                    status="DISABLED",
                    detail="Disabled in config.",
                )
            )
        else:
            try:
                fetched = self._shareholding.fetch(symbol, exchange) or []
                quarters = sorted(fetched, key=lambda q: q.quarter_end)[-int(ins.shareholding_quarters) :]
                statuses.append(
                    SourceStatus(
                        name="Shareholding (FII/DII/MF & promoter pledge)",
                        status="OK" if quarters else "NO_DATA",
                        detail=(
                            f"{len(quarters)} quarter(s); latest {quarters[-1].quarter_end.isoformat()}."
                            if quarters
                            else "No data"
                        ),
                        as_of=(quarters[-1].as_of or quarters[-1].quarter_end).isoformat()
                        if quarters
                        else None,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Shareholding provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Shareholding (FII/DII/MF & promoter pledge)",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:120]})",
                    )
                )

        lag_days: Optional[int] = None
        if quarters:
            latest_q = quarters[-1]
            reported = latest_q.as_of or latest_q.quarter_end
            lag_days = max(0, (as_of - reported).days)

        # Delivery
        delivery: list[DeliveryPoint] = []
        avg_days = int(ins.delivery_avg_days)
        if not ins.delivery_enabled:
            statuses.append(
                SourceStatus(name="Delivery percentage", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                fetched = self._delivery.fetch(symbol, exchange, avg_days) or []
                by_day = {d.date: d for d in fetched if d.date is not None}
                delivery = [by_day[d] for d in sorted(by_day)][-(avg_days + 5) :]
                statuses.append(
                    SourceStatus(
                        name="Delivery percentage",
                        status="OK" if delivery else "NO_DATA",
                        detail=(
                            f"{len(delivery)} session(s); latest {delivery[-1].date.isoformat()}."
                            if delivery
                            else "No data"
                        ),
                        as_of=delivery[-1].date.isoformat() if delivery else None,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Delivery provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Delivery percentage",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:120]})",
                    )
                )

        # Deals
        deals: list[DealRecord] = []
        if not ins.bulk_block_deals_enabled:
            statuses.append(
                SourceStatus(name="Bulk/block deals", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                cutoff = as_of - timedelta(days=int(ins.bulk_deal_lookback_days))
                fetched = self._deals.fetch(symbol, exchange, int(ins.bulk_deal_lookback_days)) or []
                deals = sorted(
                    [d for d in fetched if d.date >= cutoff], key=lambda d: d.date, reverse=True
                )
                statuses.append(
                    SourceStatus(
                        name="Bulk/block deals",
                        status="OK" if deals else "NO_DATA",
                        detail=(
                            f"{len(deals)} deal(s) in last {ins.bulk_deal_lookback_days} day(s)."
                            if deals
                            else "No data"
                        ),
                        as_of=deals[0].date.isoformat() if deals else None,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Deals provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Bulk/block deals",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:120]})",
                    )
                )

        # F&O
        fno: Optional[FnoSnapshot] = None
        if not ins.fno_enabled:
            statuses.append(
                SourceStatus(name="F&O open interest / PCR", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                fno = self._fno.fetch(symbol, exchange)
                statuses.append(
                    SourceStatus(
                        name="F&O open interest / PCR",
                        status="OK" if fno else "NO_DATA",
                        detail=(
                            f"As of {fno.as_of.isoformat()}"
                            if fno
                            else "No data"
                        ),
                        as_of=fno.as_of.isoformat() if fno else None,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("F&O provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="F&O open interest / PCR",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:120]})",
                    )
                )

        # Flows
        flows: Optional[FlowSnapshot] = None
        if not ins.flows_enabled:
            statuses.append(
                SourceStatus(name="Market FII/DII flows", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                flows = self._flows.fetch()
                statuses.append(
                    SourceStatus(
                        name="Market FII/DII flows",
                        status="OK" if flows else "NO_DATA",
                        detail=f"As of {flows.as_of.isoformat()}" if flows else "No data",
                        as_of=flows.as_of.isoformat() if flows else None,
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Flows provider failed: %s", str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Market FII/DII flows",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:120]})",
                    )
                )

        return InstitutionsData(
            shareholding=tuple(quarters),
            delivery=tuple(delivery),
            deals=tuple(deals),
            fno=fno,
            flows=flows,
            source_statuses=tuple(statuses),
            shareholding_lag_days=lag_days,
            flags=tuple(dict.fromkeys(flags)),
        )
