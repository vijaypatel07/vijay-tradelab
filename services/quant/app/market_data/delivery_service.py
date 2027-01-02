"""Server-side NSE EOD Bhavcopy %Delivery Scanner & Postgres aggregation."""

from __future__ import annotations

import csv
import io
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal, Optional

import httpx

from app.market_data.catalog import NSE_STOCK_CATALOG

logger = logging.getLogger(__name__)

DeliveryTimeframe = Literal["daily", "weekly", "monthly"]

_NSE_BHAV_URL = "https://archives.nseindia.com/products/content/sec_bhavdata_full_{ddmmyyyy}.csv"
_NSE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,application/octet-stream,*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
}

# Module-level shared cache so every HTTP request reuses fetched Bhavcopy data
_DELIVERY_CACHE_LOCK = threading.Lock()
_DELIVERY_CACHE: dict[tuple[DeliveryTimeframe, int], tuple[float, dict[str, Any]]] = {}
_DELIVERY_CACHE_TTL_SEC = 1800.0  # 30 minutes


@dataclass(frozen=True)
class BhavDeliveryRow:
    session_date: date
    symbol: str
    company_name: str
    sector: str
    close: float
    prev_close: float
    total_volume: float
    delivery_volume: float
    delivery_pct: float


def _safe_float(raw: Any) -> Optional[float]:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "")
    if not s or s == "-" or s.upper() == "NA":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_bhav_csv(csv_text: str, session_date: date) -> list[BhavDeliveryRow]:
    """Parse NSE sec_bhavdata_full CSV for EQ series stocks with valid delivery data."""
    rows: list[BhavDeliveryRow] = []
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        return rows

    for raw in reader:
        norm = {k.strip().upper(): (v.strip() if isinstance(v, str) else v) for k, v in raw.items() if k}
        series = norm.get("SERIES", "")
        if series != "EQ":
            continue
        symbol = norm.get("SYMBOL", "").upper()
        if not symbol:
            continue

        close = _safe_float(norm.get("CLOSE_PRICE"))
        prev_close = _safe_float(norm.get("PREV_CLOSE")) or close
        tot_qty = _safe_float(norm.get("TTL_TRD_QNTY"))
        deliv_qty = _safe_float(norm.get("DELIV_QTY"))
        deliv_per = _safe_float(norm.get("DELIV_PER"))

        if not close or not tot_qty or tot_qty <= 0 or deliv_qty is None:
            continue

        eff_deliv_per = deliv_per if deliv_per is not None else (deliv_qty / tot_qty) * 100.0
        entry = NSE_STOCK_CATALOG.get(symbol)
        company_name = entry.company_name if entry else symbol
        sector = (entry.sector.strip() if entry and entry.sector else "") or "Equity"

        rows.append(
            BhavDeliveryRow(
                session_date=session_date,
                symbol=symbol,
                company_name=company_name,
                sector=sector,
                close=close,
                prev_close=prev_close or close,
                total_volume=tot_qty,
                delivery_volume=deliv_qty,
                delivery_pct=eff_deliv_per,
            )
        )
    return rows


def aggregate_delivery_rows(
    rows: list[BhavDeliveryRow],
    timeframe: DeliveryTimeframe = "daily",
    *,
    limit: int = 120,
    source: str = "NSE_BHAVCOPY",
) -> dict[str, Any]:
    """Compute Daily, Weekly (5D weighted), and Monthly (20D weighted) delivery metrics."""
    if not rows:
        return {
            "status": "UNAVAILABLE",
            "timeframe": timeframe,
            "as_of_date": None,
            "sessions_available": 0,
            "source": source,
            "rows": [],
            "note": "No NSE Bhavcopy delivery data available.",
        }

    distinct_dates = sorted({r.session_date for r in rows})
    as_of = distinct_dates[-1]
    d5_set = set(distinct_dates[-5:])
    d20_set = set(distinct_dates[-20:])

    by_symbol: dict[str, list[BhavDeliveryRow]] = {}
    for r in rows:
        by_symbol.setdefault(r.symbol, []).append(r)

    win_len = 1 if timeframe == "daily" else 5 if timeframe == "weekly" else 20
    win_set = set(distinct_dates[-win_len:])

    results: list[dict[str, Any]] = []
    for sym, s_rows in by_symbol.items():
        s_rows.sort(key=lambda x: x.session_date)
        latest = s_rows[-1]
        if latest.session_date != as_of:
            continue

        win_rows = [r for r in s_rows if r.session_date in win_set]
        d5_rows = [r for r in s_rows if r.session_date in d5_set]
        d20_rows = [r for r in s_rows if r.session_date in d20_set]

        if not win_rows:
            continue

        base_px = win_rows[0].prev_close if win_rows[0].prev_close > 0 else win_rows[0].close
        price_pct = ((latest.close - base_px) / base_px) * 100.0 if base_px > 0 else 0.0

        tot_vol = sum(r.total_volume for r in win_rows)
        deliv_vol = sum(r.delivery_volume for r in win_rows)
        intraday_vol = max(0.0, tot_vol - deliv_vol)
        deliv_val_cr = (deliv_vol * latest.close) / 1e7

        d_pct = latest.delivery_pct
        w_tot = sum(r.total_volume for r in d5_rows)
        w_deliv = sum(r.delivery_volume for r in d5_rows)
        w_pct = (w_deliv / w_tot) * 100.0 if w_tot > 0 else d_pct

        m_tot = sum(r.total_volume for r in d20_rows)
        m_deliv = sum(r.delivery_volume for r in d20_rows)
        m_pct = (m_deliv / m_tot) * 100.0 if m_tot > 0 else w_pct

        active_pct = d_pct if timeframe == "daily" else w_pct if timeframe == "weekly" else m_pct
        avg_20d_pct = (
            sum(r.delivery_pct for r in d20_rows) / len(d20_rows) if d20_rows else active_pct
        )
        surge_x = (active_pct / avg_20d_pct) if avg_20d_pct > 0 else 1.0
        streak_days = sum(1 for r in d5_rows if r.delivery_pct >= 45.0)

        if price_pct >= 0 and active_pct >= 45.0 and surge_x >= 1.15:
            signal = "ACCUMULATION"
        elif price_pct < 0 and active_pct >= 45.0:
            signal = "DISTRIBUTION"
        elif price_pct >= 0 and active_pct < 35.0:
            signal = "WEAK_MOVE"
        else:
            signal = "ACCUMULATION" if (price_pct >= 0 and active_pct >= 40.0) else "DISTRIBUTION" if price_pct < 0 else "WEAK_MOVE"

        results.append(
            {
                "symbol": sym,
                "companyName": latest.company_name,
                "sector": latest.sector,
                "price": round(latest.close, 2),
                "pricePct": round(price_pct, 2),
                "totalVolume": round(tot_vol, 0),
                "deliveryVolume": round(deliv_vol, 0),
                "intradayVolume": round(intraday_vol, 0),
                "deliveryValueCr": round(deliv_val_cr, 2),
                "deliveryPctDaily": round(d_pct, 2),
                "deliveryPctWeekly": round(w_pct, 2),
                "deliveryPctMonthly": round(m_pct, 2),
                "deliverySurgeX": round(surge_x, 2),
                "streakDays": streak_days,
                "signal": signal,
            }
        )

    results.sort(key=lambda x: (x["deliveryValueCr"], x["deliverySurgeX"]), reverse=True)
    return {
        "status": "OK",
        "timeframe": timeframe,
        "as_of_date": as_of.isoformat(),
        "sessions_available": len(distinct_dates),
        "source": source,
        "rows": results[:limit],
    }


class DeliveryScannerService:
    """Fetches & caches NSE EOD Bhavcopy delivery data (DB first, archive fallback)."""

    def __init__(self, database_url: str = "") -> None:
        self._database_url = (database_url or "").strip()

    def get_delivery_scan(
        self,
        timeframe: DeliveryTimeframe = "daily",
        limit: int = 120,
    ) -> dict[str, Any]:
        cache_key = (timeframe, limit)
        now = time.monotonic()
        with _DELIVERY_CACHE_LOCK:
            cached = _DELIVERY_CACHE.get(cache_key)
            if cached and cached[0] > now:
                return cached[1]

        rows = self._load_from_db()
        source = "FLOW_DAILY_DB"
        if not rows:
            rows = self._fetch_recent_bhavcopy(max_sessions=20, max_calendar_days=34)
            source = "NSE_BHAVCOPY_LIVE"

        payload = aggregate_delivery_rows(rows, timeframe, limit=limit, source=source)
        with _DELIVERY_CACHE_LOCK:
            _DELIVERY_CACHE[cache_key] = (
                now + (_DELIVERY_CACHE_TTL_SEC if rows else 300.0),
                payload,
            )
        return payload

    def _load_from_db(self) -> list[BhavDeliveryRow]:
        if not self._database_url:
            return []
        try:
            import psycopg

            with psycopg.connect(self._database_url, connect_timeout=4) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT f.date, f.ticker,
                               COALESCE(m.company_name, f.ticker),
                               COALESCE(f.sector, 'Equity'),
                               f.close, f.prev_close, f.volume,
                               f.delivery_qty, f.delivery_ratio
                        FROM public.flow_daily f
                        LEFT JOIN public.sector_stock_map m ON m.ticker = f.ticker
                        WHERE f.delivery_qty IS NOT NULL
                          AND f.date >= CURRENT_DATE - INTERVAL '45 days'
                        ORDER BY f.date ASC
                        """
                    )
                    db_rows = cur.fetchall()
            out: list[BhavDeliveryRow] = []
            for r in db_rows:
                tot = float(r[6] or 0)
                dq = float(r[7] or 0)
                dr = float(r[8]) if r[8] is not None else ((dq / tot) if tot > 0 else 0.0)
                out.append(
                    BhavDeliveryRow(
                        session_date=r[0],
                        symbol=str(r[1]),
                        company_name=str(r[2] or r[1]),
                        sector=str(r[3] or "Equity"),
                        close=float(r[4] or 0),
                        prev_close=float(r[5] or r[4] or 0),
                        total_volume=tot,
                        delivery_volume=dq,
                        delivery_pct=dr * 100.0 if dr <= 1.0 else dr,
                    )
                )
            return out
        except Exception as exc:
            logger.debug("delivery DB read skipped: %s", exc)
            return []

    def _fetch_recent_bhavcopy(
        self,
        *,
        max_sessions: int = 20,
        max_calendar_days: int = 34,
    ) -> list[BhavDeliveryRow]:
        today = date.today()
        candidate_dates = [
            today - timedelta(days=offset)
            for offset in range(max_calendar_days)
            if (today - timedelta(days=offset)).weekday() < 5
        ]

        def _fetch_day(d: date) -> tuple[date, list[BhavDeliveryRow]]:
            url = _NSE_BHAV_URL.format(ddmmyyyy=d.strftime("%d%m%Y"))
            try:
                with httpx.Client(
                    headers=_NSE_HEADERS, timeout=8.0, follow_redirects=True
                ) as client:
                    resp = client.get(url)
                    if (
                        resp.status_code == 200
                        and resp.text
                        and "TTL_TRD_QNTY" in resp.text[:400]
                    ):
                        return (d, _parse_bhav_csv(resp.text, d))
            except Exception:
                pass
            return (d, [])

        by_date: dict[date, list[BhavDeliveryRow]] = {}
        with ThreadPoolExecutor(max_workers=6) as pool:
            futures = [pool.submit(_fetch_day, d) for d in candidate_dates]
            for fut in as_completed(futures):
                d, day_rows = fut.result()
                if day_rows:
                    by_date[d] = day_rows

        collected: list[BhavDeliveryRow] = []
        for d in sorted(by_date.keys(), reverse=True)[:max_sessions]:
            collected.extend(by_date[d])
        return collected
