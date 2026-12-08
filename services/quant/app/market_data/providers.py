"""Market data provider interfaces and concrete NSE/BSE feed adapters."""

from __future__ import annotations

import gzip
import json
import math
import threading
import time as time_mod
from abc import ABC, abstractmethod
from collections import deque
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable, Optional, Protocol, Sequence, runtime_checkable
from urllib.parse import quote as url_quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
import pandas as pd

try:
    import yfinance as yf
except ImportError:  # pragma: no cover - optional runtime fallback
    yf = None  # type: ignore[assignment]

try:
    import pyotp
except ImportError:  # pragma: no cover - optional runtime fallback
    pyotp = None  # type: ignore[assignment]

try:
    from SmartApi import SmartConnect
except ImportError:  # pragma: no cover - optional runtime fallback
    SmartConnect = None  # type: ignore[assignment]

from app.market_data.catalog import (
    get_catalog_entry,
    get_sector,
    normalize_symbol,
    resolve_exchange,
)
from app.schemas.common import Exchange, FreshnessTier
from app.schemas.market import CandleBar, QuoteSnapshot

try:
    IST: timezone | ZoneInfo = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:  # pragma: no cover - minimal Windows/Alpine fallback
    IST = timezone(timedelta(hours=5, minutes=30), name="IST")

INTRADAY_TIMEFRAMES = frozenset({"1m", "5m", "15m", "30m", "1h"})
HISTORICAL_TIMEFRAMES = frozenset({"1d", "1wk", "1mo"})
SUPPORTED_TIMEFRAMES = INTRADAY_TIMEFRAMES | HISTORICAL_TIMEFRAMES

# Major NSE annual trading holidays (2025-2026) in ISO YYYY-MM-DD IST
_NSE_HOLIDAYS: frozenset[str] = frozenset(
    {
        "2025-02-26",
        "2025-03-14",
        "2025-03-31",
        "2025-04-10",
        "2025-04-14",
        "2025-04-18",
        "2025-05-01",
        "2025-08-15",
        "2025-08-27",
        "2025-10-02",
        "2025-10-21",
        "2025-10-22",
        "2025-11-05",
        "2025-12-25",
        "2026-01-26",
        "2026-03-03",
        "2026-03-26",
        "2026-03-31",
        "2026-04-03",
        "2026-04-14",
        "2026-05-01",
        "2026-05-28",
        "2026-06-26",
        "2026-09-14",
        "2026-10-02",
        "2026-10-20",
        "2026-11-10",
        "2026-11-24",
        "2026-12-25",
    }
)


def get_indian_market_status(now_ist: Optional[datetime] = None) -> dict[str, Any]:
    """Return current NSE/BSE regular equity market status in IST."""
    curr = now_ist.astimezone(IST) if now_ist is not None else datetime.now(IST)
    iso_day = curr.date().isoformat()
    weekday = curr.weekday()  # 0=Mon..6=Sun

    if weekday >= 5:
        return {
            "status": "CLOSED",
            "is_open": False,
            "reason": "Weekend (Market Closed)",
            "ist_time": curr,
            "session_window": "09:15 – 15:30 IST",
        }
    if iso_day in _NSE_HOLIDAYS:
        return {
            "status": "CLOSED",
            "is_open": False,
            "reason": "Exchange Holiday (Market Closed)",
            "ist_time": curr,
            "session_window": "09:15 – 15:30 IST",
        }

    hm = curr.time()
    if time(9, 0) <= hm < time(9, 15):
        return {
            "status": "PRE_OPEN",
            "is_open": False,
            "reason": "Pre-Open Session (09:00 – 09:15 IST)",
            "ist_time": curr,
            "session_window": "09:15 – 15:30 IST",
        }
    if time(9, 15) <= hm <= time(15, 30):
        return {
            "status": "OPEN",
            "is_open": True,
            "reason": "Live Equity Session (09:15 – 15:30 IST)",
            "ist_time": curr,
            "session_window": "09:15 – 15:30 IST",
        }
    if time(15, 30) < hm <= time(16, 0):
        return {
            "status": "POST_CLOSE",
            "is_open": False,
            "reason": "Post-Close / Closing Auction (Market Closed)",
            "ist_time": curr,
            "session_window": "09:15 – 15:30 IST",
        }
    return {
        "status": "CLOSED",
        "is_open": False,
        "reason": "After Market Hours (Showing Last Close)",
        "ist_time": curr,
        "session_window": "09:15 – 15:30 IST",
    }


class MarketDataUnavailableError(RuntimeError):
    """Raised when live feeds, public feeds, and cached market bars are unavailable."""

    def __init__(
        self,
        message: str,
        *,
        symbol: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.symbol = symbol
        self.provider = provider


def validate_timeframe(timeframe: str) -> str:
    """Validate and canonicalize supported OHLCV candle timeframes."""
    tf = timeframe.strip().lower()
    if tf not in SUPPORTED_TIMEFRAMES:
        supported = ", ".join(sorted(SUPPORTED_TIMEFRAMES))
        raise ValueError(f"Unsupported timeframe '{timeframe}'. Expected one of: {supported}.")
    return tf


def to_price_decimal(value: Any, places: str = "0.01") -> Decimal:
    """Convert a positive finite numeric value into a quantized Decimal."""
    if value is None or isinstance(value, bool):
        raise MarketDataUnavailableError("Missing numeric price value.")
    try:
        if isinstance(value, float) and not math.isfinite(value):
            raise MarketDataUnavailableError("Non-finite price value.")
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise MarketDataUnavailableError(f"Invalid numeric price value: {value!r}") from exc
    if not dec.is_finite() or dec <= Decimal("0"):
        raise MarketDataUnavailableError(f"Price must be positive and finite, got {dec}.")
    return dec.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def to_signed_decimal(value: Any, places: str = "0.01") -> Decimal:
    """Convert a signed finite numeric value (zero/negative allowed) into Decimal."""
    if value is None or isinstance(value, bool):
        raise MarketDataUnavailableError("Missing numeric value.")
    try:
        if isinstance(value, float) and not math.isfinite(value):
            raise MarketDataUnavailableError("Non-finite numeric value.")
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise MarketDataUnavailableError(f"Invalid numeric value: {value!r}") from exc
    if not dec.is_finite():
        raise MarketDataUnavailableError(f"Value must be finite, got {dec}.")
    return dec.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def to_optional_price_decimal(value: Any, places: str = "0.01") -> Optional[Decimal]:
    """Convert optional positive numeric value into Decimal, returning None if invalid."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return to_price_decimal(value, places=places)
    except MarketDataUnavailableError:
        return None


def parse_ist_datetime(value: Any) -> datetime:
    """Parse timestamps (datetime, pd.Timestamp, ISO str, or epoch) into IST datetime."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            raise MarketDataUnavailableError("Empty timestamp string.")
        ts = pd.Timestamp(raw)
        if pd.isna(ts):
            raise MarketDataUnavailableError(f"Unparseable timestamp: {value!r}")
        dt = ts.to_pydatetime()
    else:
        ts = pd.Timestamp(value)
        if pd.isna(ts):
            raise MarketDataUnavailableError(f"Unparseable timestamp: {value!r}")
        dt = ts.to_pydatetime()

    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def normalize_ohlcv_dataframe(
    df: Optional[pd.DataFrame],
    preferred_symbol: Optional[str] = None,
) -> pd.DataFrame:
    """Flatten Yahoo/pandas MultiIndex columns, drop invalid OHLC rows, and convert index to IST."""
    empty = pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    if df is None or df.empty:
        return empty

    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        lvl0 = [str(x) for x in out.columns.get_level_values(0)]
        lvl1 = [str(x) for x in out.columns.get_level_values(1)]
        ohlc_names = {"open", "high", "low", "close"}

        if preferred_symbol and preferred_symbol in lvl1:
            out = out.xs(preferred_symbol, axis=1, level=1)
        elif preferred_symbol and preferred_symbol in lvl0:
            out = out.xs(preferred_symbol, axis=1, level=0)
        elif any(name.lower() in ohlc_names for name in lvl0):
            out = out.droplevel(1, axis=1)
        elif any(name.lower() in ohlc_names for name in lvl1):
            out = out.droplevel(0, axis=1)
        else:
            out.columns = ["_".join(str(part) for part in col) for col in out.columns]

    out = out.loc[:, ~out.columns.duplicated()]
    col_map: dict[str, str] = {}
    for col in out.columns:
        lower = str(col).strip().lower()
        if lower == "open":
            col_map[col] = "Open"
        elif lower == "high":
            col_map[col] = "High"
        elif lower == "low":
            col_map[col] = "Low"
        elif lower == "close":
            col_map[col] = "Close"
        elif lower == "volume":
            col_map[col] = "Volume"

    out = out.rename(columns=col_map)
    required = ["Open", "High", "Low", "Close"]
    if any(col not in out.columns for col in required):
        return empty

    if "Volume" not in out.columns:
        out["Volume"] = 0

    out = out[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=required)
    if out.empty:
        return empty

    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None:
        idx = idx.tz_localize(IST)
    else:
        idx = idx.tz_convert(IST)
    out.index = idx
    out = out[~out.index.duplicated(keep="last")]
    return out.sort_index()


def dataframe_to_candle_bars(
    df: pd.DataFrame,
    *,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    limit: Optional[int] = None,
) -> list[CandleBar]:
    """Convert normalized OHLCV DataFrame into validated Decimal CandleBar objects."""
    bars: list[CandleBar] = []
    for ts, row in df.iterrows():
        bar_dt = parse_ist_datetime(ts)
        bar_date = bar_dt.date()
        if start_date is not None and bar_date < start_date:
            continue
        if end_date is not None and bar_date > end_date:
            continue
        try:
            open_p = to_price_decimal(row["Open"])
            high_p = to_price_decimal(row["High"])
            low_p = to_price_decimal(row["Low"])
            close_p = to_price_decimal(row["Close"])
        except MarketDataUnavailableError:
            continue

        raw_vol = row.get("Volume", 0)
        vol = 0 if pd.isna(raw_vol) else max(0, int(float(raw_vol)))
        bars.append(
            CandleBar(
                ts=bar_dt,
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                volume=vol,
            )
        )

    if limit is not None and limit > 0 and len(bars) > limit:
        bars = bars[-limit:]
    return bars


def _resample_bars(bars: Sequence[CandleBar], rule: str) -> list[CandleBar]:
    """Resample finer-granularity CandleBars (e.g. 1m -> 5m/15m, 30m -> 1h) aligned to 09:15 IST."""
    if not bars:
        return []
    records = [
        {
            "ts": bar.ts,
            "Open": float(bar.open),
            "High": float(bar.high),
            "Low": float(bar.low),
            "Close": float(bar.close),
            "Volume": bar.volume,
        }
        for bar in bars
    ]
    df = pd.DataFrame(records).set_index("ts").sort_index()
    resampled = (
        df.resample(rule, offset="15min", label="left", closed="left")
        .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
        .dropna(subset=["Open", "High", "Low", "Close"])
    )
    return dataframe_to_candle_bars(resampled)


@runtime_checkable
class MarketDataProvider(Protocol):
    """Protocol implemented by every NSE/BSE market data provider."""

    provider_id: str
    label: str
    freshness_tier: FreshnessTier
    cost_label: str

    def is_configured(self) -> bool: ...

    def status_notes(self) -> str: ...

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot: ...

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]: ...


class BaseMarketDataProvider(ABC):
    """Abstract base class offering shared quote construction and freshness helpers."""

    provider_id: str
    label: str
    freshness_tier: FreshnessTier
    cost_label: str

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True when required credentials or runtime dependencies are available."""

    def status_notes(self) -> str:
        """Return human-readable readiness note for /market/provider-status."""
        return "Configured and ready." if self.is_configured() else "Not configured."

    def resolve_candles_freshness(
        self,
        timeframe: str,
        end_date: Optional[date] = None,
    ) -> FreshnessTier:
        """Return effective freshness tier for a candle query."""
        _ = (timeframe, end_date)
        return self.freshness_tier

    @abstractmethod
    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        """Fetch latest quote snapshot for a symbol."""

    @abstractmethod
    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        """Fetch OHLCV bars sorted ascending by timestamp."""

    def _build_quote(
        self,
        *,
        clean_symbol: str,
        effective_exchange: Exchange,
        company_name: str,
        last_price: Decimal,
        prev_close: Decimal,
        day_open: Decimal,
        day_high: Decimal,
        day_low: Decimal,
        volume: int,
        quote_ts: datetime,
        week52_high: Optional[Decimal] = None,
        week52_low: Optional[Decimal] = None,
        freshness_tier: Optional[FreshnessTier] = None,
    ) -> QuoteSnapshot:
        change = (last_price - prev_close).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if prev_close > Decimal("0"):
            change_pct = ((change / prev_close) * Decimal("100")).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        else:
            change_pct = Decimal("0.00")

        return QuoteSnapshot(
            symbol=clean_symbol,
            exchange=effective_exchange,
            company_name=company_name,
            sector=get_sector(clean_symbol),
            last_price=last_price,
            prev_close=prev_close,
            change=change,
            change_pct=change_pct,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=max(0, volume),
            week52_high=week52_high,
            week52_low=week52_low,
            source=self.provider_id,
            freshness_tier=freshness_tier or self.freshness_tier,
            quote_ts=quote_ts,
            cached=False,
        )


class AngelOneSmartAPIProvider(BaseMarketDataProvider):
    """Live NSE/BSE quote and candle adapter backed by Angel One SmartAPI.

    Authentication & Session Lifecycle:
    - Generates a time-based 6-digit OTP on login using ``pyotp.TOTP(angel_totp_secret)``
      and calls ``SmartConnect.generateSession(client_code, pin, totp)``.
    - Caches the authenticated ``SmartConnect`` client and refresh token under an RLock
      for up to ``session_ttl_seconds`` (default 6h, well inside SmartAPI's daily expiry).
    - Automatically attempts ``generateToken(refresh_token)`` or a fresh TOTP login once
      when SmartAPI returns session-expiry error codes (e.g. ``AG8001`` / ``AB1010``).
    - Resolves numeric ``symboltoken`` values from catalog metadata, SmartAPI ``searchScrip``,
      or the public Angel OpenAPI Scrip Master JSON fallback.
    """

    provider_id = "ANGEL_SMARTAPI"
    label = "Angel One SmartAPI"
    freshness_tier = FreshnessTier.LIVE
    cost_label = "₹0 (Personal Demat)"

    _SCRIP_MASTER_URL = (
        "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
    )
    _INTERVAL_MAP: dict[str, str] = {
        "1m": "ONE_MINUTE",
        "5m": "FIVE_MINUTE",
        "15m": "FIFTEEN_MINUTE",
        "30m": "THIRTY_MINUTE",
        "1h": "ONE_HOUR",
        "1d": "ONE_DAY",
    }
    _TOKEN_ERROR_CODES = frozenset({"AG8001", "AG8002", "AG8003", "AB1010", "AB1007"})

    def __init__(
        self,
        *,
        api_key: str = "",
        client_code: str = "",
        pin: str = "",
        totp_secret: str = "",
        smart_connect_factory: Optional[Callable[[str], Any]] = None,
        token_overrides: Optional[dict[str, str]] = None,
        session_ttl_seconds: float = 21600.0,
    ) -> None:
        self._api_key = api_key.strip()
        self._client_code = client_code.strip()
        self._pin = pin.strip()
        self._totp_secret = totp_secret.strip()
        self._smart_connect_factory = smart_connect_factory
        self._session_ttl_seconds = session_ttl_seconds
        self._lock = threading.RLock()
        self._client: Any = None
        self._refresh_token: str = ""
        self._session_created_at: float = 0.0
        self._token_cache: dict[tuple[str, str], tuple[str, str]] = {}
        self._master_loaded = False
        if token_overrides:
            for sym, tok in token_overrides.items():
                clean = sym.strip().upper()
                self._token_cache[("NSE", clean)] = (f"{clean}-EQ", str(tok).strip())

    def is_configured(self) -> bool:
        return bool(
            self._api_key
            and self._client_code
            and self._pin
            and self._totp_secret
        )

    def status_notes(self) -> str:
        if not self.is_configured():
            return (
                "Set ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, and "
                "ANGEL_TOTP_SECRET for live broker quotes."
            )
        if SmartConnect is None and self._smart_connect_factory is None:
            return "Credentials set, but smartapi-python package is unavailable."
        if pyotp is None:
            return "Credentials set, but pyotp package is unavailable."
        return "Live TOTP-authenticated NSE/BSE feed configured."

    def _create_client(self) -> Any:
        if self._smart_connect_factory is not None:
            return self._smart_connect_factory(self._api_key)
        if SmartConnect is None:
            raise MarketDataUnavailableError(
                "smartapi-python is not installed.", provider=self.provider_id
            )
        return SmartConnect(api_key=self._api_key)

    def _ensure_session(self, *, force_refresh: bool = False) -> Any:
        if not self.is_configured():
            raise MarketDataUnavailableError(
                "Angel One SmartAPI credentials are not configured.",
                provider=self.provider_id,
            )
        if pyotp is None:
            raise MarketDataUnavailableError(
                "pyotp is required for Angel One SmartAPI TOTP authentication.",
                provider=self.provider_id,
            )

        with self._lock:
            now = time_mod.monotonic()
            if (
                self._client is not None
                and not force_refresh
                and (now - self._session_created_at) < self._session_ttl_seconds
            ):
                return self._client

            if force_refresh and self._client is not None and self._refresh_token:
                try:
                    refreshed = self._client.generateToken(self._refresh_token)
                    if isinstance(refreshed, dict) and refreshed.get("status"):
                        data = refreshed.get("data") or {}
                        self._refresh_token = str(data.get("refreshToken") or self._refresh_token)
                        self._session_created_at = now
                        return self._client
                except Exception:
                    pass

            try:
                client = self._create_client()
                cleaned_secret = self._totp_secret.replace(" ", "")
                totp = pyotp.TOTP(cleaned_secret).now()
                resp = client.generateSession(self._client_code, self._pin, totp)
            except MarketDataUnavailableError:
                raise
            except Exception as exc:
                raise MarketDataUnavailableError(
                    f"Angel SmartAPI authentication failed: {exc}",
                    provider=self.provider_id,
                ) from exc

            if not isinstance(resp, dict) or not resp.get("status"):
                msg = resp.get("message", "Unknown auth error") if isinstance(resp, dict) else resp
                raise MarketDataUnavailableError(
                    f"Angel SmartAPI session rejected: {msg}",
                    provider=self.provider_id,
                )

            data = resp.get("data") or {}
            self._client = client
            self._refresh_token = str(data.get("refreshToken") or "")
            self._session_created_at = now
            return self._client

    def _is_auth_error(self, payload: Any) -> bool:
        if not isinstance(payload, dict):
            return False
        code = str(payload.get("errorcode") or "").upper()
        msg = str(payload.get("message") or "").lower()
        return code in self._TOKEN_ERROR_CODES or "invalid token" in msg or "session" in msg

    def _call_with_session_retry(
        self, symbol: str, fn: Callable[[Any], Any]
    ) -> Any:
        client = self._ensure_session(force_refresh=False)
        try:
            resp = fn(client)
        except MarketDataUnavailableError:
            raise
        except Exception as exc:
            err_msg = str(exc).lower()
            if "token" in err_msg or "session" in err_msg:
                client = self._ensure_session(force_refresh=True)
                try:
                    resp = fn(client)
                except Exception as retry_exc:
                    raise MarketDataUnavailableError(
                        f"Angel SmartAPI request failed after session refresh: {retry_exc}",
                        symbol=symbol,
                        provider=self.provider_id,
                    ) from retry_exc
            else:
                raise MarketDataUnavailableError(
                    f"Angel SmartAPI request failed: {exc}",
                    symbol=symbol,
                    provider=self.provider_id,
                ) from exc

        if self._is_auth_error(resp):
            client = self._ensure_session(force_refresh=True)
            try:
                resp = fn(client)
            except Exception as retry_exc:
                raise MarketDataUnavailableError(
                    f"Angel SmartAPI request failed after session refresh: {retry_exc}",
                    symbol=symbol,
                    provider=self.provider_id,
                ) from retry_exc

        return resp

    def _load_scrip_master(self) -> None:
        with self._lock:
            if self._master_loaded:
                return
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.get(self._SCRIP_MASTER_URL)
                resp.raise_for_status()
                items = resp.json()
        except Exception:
            return

        if not isinstance(items, list):
            return
        with self._lock:
            for item in items:
                if not isinstance(item, dict):
                    continue
                exch = str(item.get("exch_seg") or "").upper()
                tsym = str(item.get("symbol") or "").upper()
                token = str(item.get("token") or "").strip()
                if not token or not tsym:
                    continue
                if exch == "NSE" and tsym.endswith("-EQ"):
                    self._token_cache.setdefault(("NSE", tsym[:-3]), (tsym, token))
                elif exch == "BSE":
                    self._token_cache.setdefault(("BSE", tsym), (tsym, token))
            self._master_loaded = True

    def _resolve_instrument(
        self,
        client: Any,
        clean_symbol: str,
        effective_exchange: Exchange,
    ) -> tuple[str, str]:
        exch_str = effective_exchange.value
        expected_tsym = f"{clean_symbol}-EQ" if effective_exchange == Exchange.NSE else clean_symbol

        with self._lock:
            cached = self._token_cache.get((exch_str, clean_symbol))
            if cached is not None:
                return cached

        if effective_exchange == Exchange.NSE:
            entry = get_catalog_entry(clean_symbol)
            if entry is not None and entry.angel_token:
                resolved = (entry.angel_symbol, entry.angel_token)
                with self._lock:
                    self._token_cache[(exch_str, clean_symbol)] = resolved
                return resolved

        if hasattr(client, "searchScrip"):
            try:
                resp = client.searchScrip(exch_str, clean_symbol)
                if isinstance(resp, dict) and resp.get("status"):
                    matches = resp.get("data") or []
                    for item in matches:
                        tsym = str(item.get("tradingsymbol") or "").upper()
                        token = str(item.get("symboltoken") or "").strip()
                        if token and tsym in (expected_tsym, clean_symbol):
                            resolved = (tsym, token)
                            with self._lock:
                                self._token_cache[(exch_str, clean_symbol)] = resolved
                            return resolved
            except Exception:
                pass

        self._load_scrip_master()
        with self._lock:
            cached = self._token_cache.get((exch_str, clean_symbol))
            if cached is not None:
                return cached

        raise MarketDataUnavailableError(
            f"Unable to resolve Angel One symboltoken for {clean_symbol} ({exch_str}).",
            symbol=clean_symbol,
            provider=self.provider_id,
        )

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        clean_symbol, _, company_name = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        exch_str = effective_exchange.value

        def _fetch(client: Any) -> dict[str, Any]:
            trading_symbol, token = self._resolve_instrument(
                client, clean_symbol, effective_exchange
            )
            if hasattr(client, "getMarketData"):
                full_resp = client.getMarketData("FULL", {exch_str: [token]})
                if isinstance(full_resp, dict) and full_resp.get("status"):
                    fetched = (full_resp.get("data") or {}).get("fetched") or []
                    if fetched:
                        return {"status": True, "data": fetched[0]}
            return client.ltpData(exch_str, trading_symbol, token)

        resp = self._call_with_session_retry(clean_symbol, _fetch)
        if not isinstance(resp, dict) or not resp.get("status"):
            msg = resp.get("message", "No quote payload") if isinstance(resp, dict) else resp
            raise MarketDataUnavailableError(
                f"Angel SmartAPI quote unavailable for {clean_symbol}: {msg}",
                symbol=clean_symbol,
                provider=self.provider_id,
            )

        payload = resp.get("data") or {}
        last_price = to_price_decimal(payload.get("ltp"))
        prev_close = to_optional_price_decimal(payload.get("close")) or last_price
        day_open = to_optional_price_decimal(payload.get("open")) or last_price
        day_high = to_optional_price_decimal(payload.get("high")) or max(last_price, day_open)
        day_low = to_optional_price_decimal(payload.get("low")) or min(last_price, day_open)
        volume = int(float(payload.get("tradeVolume") or payload.get("volume") or 0))
        week52_high = to_optional_price_decimal(payload.get("52WeekHigh"))
        week52_low = to_optional_price_decimal(payload.get("52WeekLow"))

        raw_ts = payload.get("exchTradeTime") or payload.get("lastUpdateTime")
        quote_ts = datetime.now(IST)
        if raw_ts:
            try:
                quote_ts = parse_ist_datetime(raw_ts)
            except MarketDataUnavailableError:
                quote_ts = datetime.now(IST)

        return self._build_quote(
            clean_symbol=clean_symbol,
            effective_exchange=effective_exchange,
            company_name=company_name,
            last_price=last_price,
            prev_close=prev_close,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            quote_ts=quote_ts,
            week52_high=week52_high,
            week52_low=week52_low,
        )

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        tf = validate_timeframe(timeframe)
        smart_interval = self._INTERVAL_MAP.get(tf)
        if smart_interval is None:
            raise MarketDataUnavailableError(
                f"Angel SmartAPI does not support timeframe '{tf}'.",
                symbol=symbol,
                provider=self.provider_id,
            )

        clean_symbol, _, _ = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        exch_str = effective_exchange.value

        now_ist = datetime.now(IST)
        end_dt = (
            datetime.combine(end_date, time(15, 30), tzinfo=IST)
            if end_date is not None
            else now_ist
        )
        if start_date is not None:
            start_dt = datetime.combine(start_date, time(9, 15), tzinfo=IST)
        else:
            default_days = {
                "1m": 5,
                "5m": 25,
                "15m": 45,
                "30m": 60,
                "1h": 120,
                "1d": max(365, (limit or 120) * 2),
            }[tf]
            start_dt = end_dt - timedelta(days=default_days)

        def _fetch(client: Any) -> dict[str, Any]:
            _, token = self._resolve_instrument(client, clean_symbol, effective_exchange)
            params = {
                "exchange": exch_str,
                "symboltoken": token,
                "interval": smart_interval,
                "fromdate": start_dt.strftime("%Y-%m-%d %H:%M"),
                "todate": end_dt.strftime("%Y-%m-%d %H:%M"),
            }
            return client.getCandleData(params)

        resp = self._call_with_session_retry(clean_symbol, _fetch)
        if not isinstance(resp, dict) or not resp.get("status"):
            msg = resp.get("message", "No candle data") if isinstance(resp, dict) else resp
            raise MarketDataUnavailableError(
                f"Angel SmartAPI candles unavailable for {clean_symbol}: {msg}",
                symbol=clean_symbol,
                provider=self.provider_id,
            )

        rows = resp.get("data") or []
        bars: list[CandleBar] = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 5:
                continue
            try:
                bar_ts = parse_ist_datetime(row[0])
                bar_date = bar_ts.date()
                if start_date is not None and bar_date < start_date:
                    continue
                if end_date is not None and bar_date > end_date:
                    continue
                vol = int(float(row[5])) if len(row) > 5 and row[5] is not None else 0
                bars.append(
                    CandleBar(
                        ts=bar_ts,
                        open=to_price_decimal(row[1]),
                        high=to_price_decimal(row[2]),
                        low=to_price_decimal(row[3]),
                        close=to_price_decimal(row[4]),
                        volume=max(0, vol),
                    )
                )
            except MarketDataUnavailableError:
                continue

        bars.sort(key=lambda b: b.ts)
        if limit is not None and limit > 0 and len(bars) > limit:
            bars = bars[-limit:]
        if not bars:
            raise MarketDataUnavailableError(
                f"Angel SmartAPI returned empty candles for {clean_symbol}.",
                symbol=clean_symbol,
                provider=self.provider_id,
            )
        return bars


class UpstoxProvider(BaseMarketDataProvider):
    """Live NSE/BSE quote and candle adapter using Upstox REST API v2 via httpx."""

    provider_id = "UPSTOX_V2"
    label = "Upstox v2 Market Feed"
    freshness_tier = FreshnessTier.LIVE
    cost_label = "₹0 (Personal Demat)"

    _BASE_URL = "https://api.upstox.com/v2"
    _INSTRUMENTS_URL = "https://assets.upstox.com/market-quote/instruments/exchange/{exch}.json.gz"

    def __init__(
        self,
        *,
        access_token: str = "",
        client: Optional[httpx.Client] = None,
        timeout: float = 10.0,
        instrument_keys: Optional[dict[str, str]] = None,
    ) -> None:
        self._access_token = access_token.strip()
        self._client = client
        self._timeout = timeout
        self._lock = threading.RLock()
        self._instrument_keys: dict[tuple[str, str], str] = {}
        self._loaded_exchanges: set[str] = set()
        if instrument_keys:
            for sym, key in instrument_keys.items():
                clean = sym.strip().upper()
                exch = "BSE" if clean.startswith("BSE:") or key.startswith("BSE_EQ|") else "NSE"
                bare = clean.split(":", 1)[-1]
                self._instrument_keys[(exch, bare)] = key.strip()

    def is_configured(self) -> bool:
        return bool(self._access_token)

    def status_notes(self) -> str:
        if not self.is_configured():
            return "Set UPSTOX_ACCESS_TOKEN for live Upstox v2 market quotes and intraday bars."
        return "Upstox v2 Bearer token configured."

    def _headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self._access_token}",
        }

    def _get_json(self, url: str, *, params: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        try:
            if self._client is not None:
                resp = self._client.get(url, params=params, headers=self._headers())
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(url, params=params, headers=self._headers())
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPError as exc:
            raise MarketDataUnavailableError(
                f"Upstox v2 HTTP request failed: {exc}",
                provider=self.provider_id,
            ) from exc
        except ValueError as exc:
            raise MarketDataUnavailableError(
                f"Upstox v2 returned invalid JSON: {exc}",
                provider=self.provider_id,
            ) from exc

        if not isinstance(payload, dict) or payload.get("status") == "error":
            raise MarketDataUnavailableError(
                f"Upstox v2 API error: {payload}",
                provider=self.provider_id,
            )
        return payload

    def _load_exchange_instruments(self, exch_code: str) -> None:
        with self._lock:
            if exch_code in self._loaded_exchanges:
                return

        segment = f"{exch_code}_EQ"
        url = self._INSTRUMENTS_URL.format(exch=exch_code)
        try:
            if self._client is not None:
                resp = self._client.get(url)
            else:
                with httpx.Client(timeout=12.0) as client:
                    resp = client.get(url)
            resp.raise_for_status()
            raw_bytes = resp.content
            if raw_bytes[:2] == b"\x1f\x8b":
                raw_bytes = gzip.decompress(raw_bytes)
            records = json.loads(raw_bytes.decode("utf-8"))
        except Exception:
            return

        if not isinstance(records, list):
            return
        with self._lock:
            for item in records:
                if not isinstance(item, dict):
                    continue
                if str(item.get("segment") or "").upper() != segment:
                    continue
                tsym = str(item.get("trading_symbol") or "").strip().upper()
                ikey = str(item.get("instrument_key") or "").strip()
                if tsym and ikey:
                    self._instrument_keys.setdefault((exch_code, tsym), ikey)
            self._loaded_exchanges.add(exch_code)

    def _resolve_instrument_key(self, clean_symbol: str, effective_exchange: Exchange) -> str:
        exch_code = effective_exchange.value
        with self._lock:
            cached = self._instrument_keys.get((exch_code, clean_symbol))
            if cached is not None:
                return cached

        entry = get_catalog_entry(clean_symbol)
        if entry is not None:
            if effective_exchange == Exchange.NSE and entry.upstox_instrument_key:
                return entry.upstox_instrument_key
            if entry.isin:
                key = f"{exch_code}_EQ|{entry.isin}"
                with self._lock:
                    self._instrument_keys[(exch_code, clean_symbol)] = key
                return key

        self._load_exchange_instruments(exch_code)
        with self._lock:
            cached = self._instrument_keys.get((exch_code, clean_symbol))
            if cached is not None:
                return cached

        raise MarketDataUnavailableError(
            f"Unable to resolve Upstox instrument_key for {clean_symbol} ({exch_code}).",
            symbol=clean_symbol,
            provider=self.provider_id,
        )

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        if not self.is_configured():
            raise MarketDataUnavailableError(
                "Upstox access token is not configured.",
                symbol=symbol,
                provider=self.provider_id,
            )

        clean_symbol, _, company_name = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        instrument_key = self._resolve_instrument_key(clean_symbol, effective_exchange)

        payload = self._get_json(
            f"{self._BASE_URL}/market-quote/quotes",
            params={"instrument_key": instrument_key},
        )
        data = payload.get("data") or {}
        if not isinstance(data, dict) or not data:
            raise MarketDataUnavailableError(
                f"Upstox returned empty quote payload for {clean_symbol}.",
                symbol=clean_symbol,
                provider=self.provider_id,
            )

        preferred_key = f"{effective_exchange.value}_EQ:{clean_symbol}"
        quote_obj = data.get(preferred_key) or next(iter(data.values()))
        if not isinstance(quote_obj, dict):
            raise MarketDataUnavailableError(
                f"Malformed Upstox quote entry for {clean_symbol}.",
                symbol=clean_symbol,
                provider=self.provider_id,
            )

        ohlc = quote_obj.get("ohlc") or {}
        last_price = to_price_decimal(quote_obj.get("last_price"))
        net_change_raw = quote_obj.get("net_change")
        if net_change_raw is not None:
            net_change = to_signed_decimal(net_change_raw)
            candidate_prev = (last_price - net_change).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            prev_close = candidate_prev if candidate_prev > Decimal("0") else last_price
        else:
            prev_close = to_optional_price_decimal(ohlc.get("close")) or last_price

        day_open = to_optional_price_decimal(ohlc.get("open")) or last_price
        day_high = to_optional_price_decimal(ohlc.get("high")) or max(last_price, day_open)
        day_low = to_optional_price_decimal(ohlc.get("low")) or min(last_price, day_open)
        volume = int(float(quote_obj.get("volume") or 0))
        raw_ts = quote_obj.get("timestamp")
        quote_ts = parse_ist_datetime(raw_ts) if raw_ts else datetime.now(IST)

        return self._build_quote(
            clean_symbol=clean_symbol,
            effective_exchange=effective_exchange,
            company_name=company_name,
            last_price=last_price,
            prev_close=prev_close,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            quote_ts=quote_ts,
        )

    @staticmethod
    def _parse_candle_rows(rows: Sequence[Any]) -> list[CandleBar]:
        bars: list[CandleBar] = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 5:
                continue
            try:
                bar_ts = parse_ist_datetime(row[0])
                vol = int(float(row[5])) if len(row) > 5 and row[5] is not None else 0
                bars.append(
                    CandleBar(
                        ts=bar_ts,
                        open=to_price_decimal(row[1]),
                        high=to_price_decimal(row[2]),
                        low=to_price_decimal(row[3]),
                        close=to_price_decimal(row[4]),
                        volume=max(0, vol),
                    )
                )
            except MarketDataUnavailableError:
                continue
        return bars

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        if not self.is_configured():
            raise MarketDataUnavailableError(
                "Upstox access token is not configured.",
                symbol=symbol,
                provider=self.provider_id,
            )

        tf = validate_timeframe(timeframe)
        clean_symbol, _, _ = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        instrument_key = self._resolve_instrument_key(clean_symbol, effective_exchange)
        encoded_key = url_quote(instrument_key, safe="")

        interval_spec = {
            "1m": ("1minute", None),
            "5m": ("1minute", "5min"),
            "15m": ("1minute", "15min"),
            "30m": ("30minute", None),
            "1h": ("30minute", "60min"),
            "1d": ("day", None),
            "1wk": ("week", None),
            "1mo": ("month", None),
        }
        upstox_interval, resample_rule = interval_spec[tf]

        today_ist = datetime.now(IST).date()
        to_d = end_date or today_ist
        if start_date is not None:
            from_d = start_date
        else:
            lookback_days = {
                "1m": 5,
                "5m": 15,
                "15m": 25,
                "30m": 60,
                "1h": 120,
                "1d": max(365, (limit or 120) * 2),
                "1wk": max(730, (limit or 100) * 8),
                "1mo": max(1825, (limit or 60) * 32),
            }[tf]
            from_d = to_d - timedelta(days=lookback_days)

        merged: dict[datetime, CandleBar] = {}
        need_intraday = tf in INTRADAY_TIMEFRAMES and to_d >= today_ist
        need_historical = (from_d < today_ist) or (tf in HISTORICAL_TIMEFRAMES and from_d <= today_ist)

        if need_historical:
            hist_to = min(to_d, today_ist - timedelta(days=1)) if (tf in INTRADAY_TIMEFRAMES and to_d >= today_ist) else to_d
            if from_d <= hist_to:
                hist_url = (
                    f"{self._BASE_URL}/historical-candle/"
                    f"{encoded_key}/{upstox_interval}/{hist_to.isoformat()}/{from_d.isoformat()}"
                )
                try:
                    hist_payload = self._get_json(hist_url)
                    hist_rows = (hist_payload.get("data") or {}).get("candles") or []
                    for bar in self._parse_candle_rows(hist_rows):
                        merged[bar.ts] = bar
                except MarketDataUnavailableError:
                    if not need_intraday:
                        raise

        if need_intraday:
            intraday_url = (
                f"{self._BASE_URL}/historical-candle/intraday/{encoded_key}/{upstox_interval}"
            )
            try:
                intra_payload = self._get_json(intraday_url)
                intra_rows = (intra_payload.get("data") or {}).get("candles") or []
                for bar in self._parse_candle_rows(intra_rows):
                    merged[bar.ts] = bar
            except MarketDataUnavailableError:
                if not merged:
                    raise

        bars = sorted(merged.values(), key=lambda b: b.ts)
        if resample_rule is not None:
            bars = _resample_bars(bars, resample_rule)

        filtered = [
            bar
            for bar in bars
            if (start_date is None or bar.ts.date() >= start_date)
            and (end_date is None or bar.ts.date() <= end_date)
        ]
        if limit is not None and limit > 0 and len(filtered) > limit:
            filtered = filtered[-limit:]

        if not filtered:
            raise MarketDataUnavailableError(
                f"Upstox returned empty candles for {clean_symbol} ({tf}).",
                symbol=clean_symbol,
                provider=self.provider_id,
            )
        return filtered


class TwelveDataProvider(BaseMarketDataProvider):
    """Delayed secondary market data adapter for Twelve Data with <= 8 req/min guard."""

    provider_id = "TWELVE_DATA"
    label = "Twelve Data"
    freshness_tier = FreshnessTier.DELAYED
    cost_label = "₹0 (Free Tier · 8 req/min)"

    _BASE_URL = "https://api.twelvedata.com"
    _INTERVAL_MAP: dict[str, str] = {
        "1m": "1min",
        "5m": "5min",
        "15m": "15min",
        "30m": "30min",
        "1h": "1h",
        "1d": "1day",
        "1wk": "1week",
        "1mo": "1month",
    }

    def __init__(
        self,
        *,
        api_key: str = "",
        client: Optional[httpx.Client] = None,
        timeout: float = 10.0,
        max_requests_per_minute: int = 8,
    ) -> None:
        self._api_key = api_key.strip()
        self._client = client
        self._timeout = timeout
        self._max_requests_per_minute = max(1, max_requests_per_minute)
        self._rate_lock = threading.Lock()
        self._request_timestamps: deque[float] = deque()

    def is_configured(self) -> bool:
        return bool(self._api_key)

    def status_notes(self) -> str:
        if not self.is_configured():
            return "Set TWELVEDATA_API_KEY to enable secondary delayed feed."
        return f"Configured with <= {self._max_requests_per_minute} requests/minute guard."

    def _acquire_rate_slot(self, symbol: str) -> None:
        now = time_mod.monotonic()
        with self._rate_lock:
            while self._request_timestamps and (now - self._request_timestamps[0]) >= 60.0:
                self._request_timestamps.popleft()
            if len(self._request_timestamps) >= self._max_requests_per_minute:
                raise MarketDataUnavailableError(
                    f"Twelve Data per-minute rate limit ({self._max_requests_per_minute}/min) reached.",
                    symbol=symbol,
                    provider=self.provider_id,
                )
            self._request_timestamps.append(now)

    @staticmethod
    def _map_symbol(clean_symbol: str, effective_exchange: Exchange) -> str:
        return f"{clean_symbol}:{effective_exchange.value}"

    def _get_json(self, path: str, params: dict[str, Any], symbol: str) -> dict[str, Any]:
        self._acquire_rate_slot(symbol)
        query = {**params, "apikey": self._api_key}
        url = f"{self._BASE_URL}/{path.lstrip('/')}"
        try:
            if self._client is not None:
                resp = self._client.get(url, params=query)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    resp = client.get(url, params=query)
            if resp.status_code == 429:
                raise MarketDataUnavailableError(
                    "Twelve Data HTTP 429 rate limit exceeded.",
                    symbol=symbol,
                    provider=self.provider_id,
                )
            resp.raise_for_status()
            payload = resp.json()
        except MarketDataUnavailableError:
            raise
        except httpx.HTTPError as exc:
            from app.core.auth import redact_secrets

            raise MarketDataUnavailableError(
                f"Twelve Data HTTP request failed: {redact_secrets(str(exc))}",
                symbol=symbol,
                provider=self.provider_id,
            ) from exc
        except ValueError as exc:
            from app.core.auth import redact_secrets

            raise MarketDataUnavailableError(
                f"Twelve Data returned invalid JSON: {redact_secrets(str(exc))}",
                symbol=symbol,
                provider=self.provider_id,
            ) from exc

        if not isinstance(payload, dict) or payload.get("status") == "error":
            msg = payload.get("message", "Unknown API error") if isinstance(payload, dict) else payload
            raise MarketDataUnavailableError(
                f"Twelve Data API error for {symbol}: {msg}",
                symbol=symbol,
                provider=self.provider_id,
            )
        return payload

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        if not self.is_configured():
            raise MarketDataUnavailableError(
                "Twelve Data API key is not configured.",
                symbol=symbol,
                provider=self.provider_id,
            )

        clean_symbol, _, company_name = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        td_symbol = self._map_symbol(clean_symbol, effective_exchange)

        payload = self._get_json("quote", {"symbol": td_symbol}, clean_symbol)
        last_price = to_price_decimal(payload.get("close") or payload.get("price"))
        prev_close = to_optional_price_decimal(payload.get("previous_close")) or last_price
        day_open = to_optional_price_decimal(payload.get("open")) or last_price
        day_high = to_optional_price_decimal(payload.get("high")) or max(last_price, day_open)
        day_low = to_optional_price_decimal(payload.get("low")) or min(last_price, day_open)
        volume = int(float(payload.get("volume") or 0))
        ftw = payload.get("fifty_two_week") or {}
        week52_high = to_optional_price_decimal(ftw.get("high"))
        week52_low = to_optional_price_decimal(ftw.get("low"))

        raw_ts = payload.get("timestamp") or payload.get("datetime")
        quote_ts = datetime.now(IST)
        if raw_ts is not None:
            try:
                quote_ts = parse_ist_datetime(raw_ts)
            except MarketDataUnavailableError:
                quote_ts = datetime.now(IST)

        return self._build_quote(
            clean_symbol=clean_symbol,
            effective_exchange=effective_exchange,
            company_name=company_name,
            last_price=last_price,
            prev_close=prev_close,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            quote_ts=quote_ts,
            week52_high=week52_high,
            week52_low=week52_low,
        )

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        if not self.is_configured():
            raise MarketDataUnavailableError(
                "Twelve Data API key is not configured.",
                symbol=symbol,
                provider=self.provider_id,
            )

        tf = validate_timeframe(timeframe)
        td_interval = self._INTERVAL_MAP[tf]
        clean_symbol, _, _ = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        td_symbol = self._map_symbol(clean_symbol, effective_exchange)

        params: dict[str, Any] = {
            "symbol": td_symbol,
            "interval": td_interval,
            "timezone": "Asia/Kolkata",
            "outputsize": min(max(limit or 200, 1), 5000),
        }
        if start_date is not None:
            params["start_date"] = start_date.isoformat()
        if end_date is not None:
            params["end_date"] = end_date.isoformat()

        payload = self._get_json("time_series", params, clean_symbol)
        values = payload.get("values") or []
        bars: list[CandleBar] = []
        for row in values:
            if not isinstance(row, dict):
                continue
            try:
                bar_ts = parse_ist_datetime(row.get("datetime"))
                bar_date = bar_ts.date()
                if start_date is not None and bar_date < start_date:
                    continue
                if end_date is not None and bar_date > end_date:
                    continue
                vol = int(float(row.get("volume") or 0))
                bars.append(
                    CandleBar(
                        ts=bar_ts,
                        open=to_price_decimal(row.get("open")),
                        high=to_price_decimal(row.get("high")),
                        low=to_price_decimal(row.get("low")),
                        close=to_price_decimal(row.get("close")),
                        volume=max(0, vol),
                    )
                )
            except MarketDataUnavailableError:
                continue

        bars.sort(key=lambda b: b.ts)
        if limit is not None and limit > 0 and len(bars) > limit:
            bars = bars[-limit:]
        if not bars:
            raise MarketDataUnavailableError(
                f"Twelve Data returned empty candles for {clean_symbol} ({tf}).",
                symbol=clean_symbol,
                provider=self.provider_id,
            )
        return bars


class YFinanceProvider(BaseMarketDataProvider):
    """Zero-key primary delayed/historical NSE (.NS) & BSE (.BO) adapter using yfinance."""

    provider_id = "YFINANCE"
    label = "Yahoo Finance (yfinance)"
    freshness_tier = FreshnessTier.DELAYED
    cost_label = "₹0 (Zero-Key Default)"

    _MAX_LOOKBACK_DAYS: dict[str, int] = {
        "1m": 6,
        "5m": 58,
        "15m": 58,
        "30m": 58,
        "1h": 720,
    }

    def is_configured(self) -> bool:
        return yf is not None

    def status_notes(self) -> str:
        if not self.is_configured():
            return "yfinance package is unavailable."
        return "Zero-key NSE (.NS) / BSE (.BO) delayed intraday & EOD historical feed active."

    def resolve_candles_freshness(
        self,
        timeframe: str,
        end_date: Optional[date] = None,
    ) -> FreshnessTier:
        tf = validate_timeframe(timeframe)
        today_ist = datetime.now(IST).date()
        if tf in HISTORICAL_TIMEFRAMES or (end_date is not None and end_date < today_ist):
            return FreshnessTier.EOD_HISTORICAL
        return FreshnessTier.DELAYED

    @staticmethod
    def _select_period(timeframe: str, limit: Optional[int]) -> str:
        bars_needed = limit or 120
        if timeframe == "1m":
            return "5d"
        if timeframe == "5m":
            return "1mo" if bars_needed <= 1200 else "60d"
        if timeframe in ("15m", "30m"):
            return "1mo" if bars_needed <= 450 else "60d"
        if timeframe == "1h":
            return "6mo" if bars_needed <= 700 else "1y"
        if timeframe == "1wk":
            if bars_needed <= 105:
                return "2y"
            if bars_needed <= 270:
                return "5y"
            return "max"
        if timeframe == "1mo":
            return "5y" if bars_needed <= 60 else "max"
        if bars_needed <= 220:
            return "1y"
        if bars_needed <= 520:
            return "2y"
        if bars_needed <= 1300:
            return "5y"
        return "max"

    def _safe_fast_info(self, ticker: Any) -> dict[str, Any]:
        info: dict[str, Any] = {}
        try:
            fi = getattr(ticker, "fast_info", None)
            if fi is None:
                return info
            for key in (
                "last_price",
                "previous_close",
                "regular_market_previous_close",
                "open",
                "day_high",
                "day_low",
                "last_volume",
                "year_high",
                "year_low",
            ):
                try:
                    val = fi[key] if hasattr(fi, "__getitem__") else getattr(fi, key, None)
                    if val is not None:
                        info[key] = val
                except Exception:
                    continue
        except Exception:
            return {}
        return info

    def _quote_from_hist_and_fast(
        self,
        *,
        clean_symbol: str,
        effective_exchange: Exchange,
        company_name: str,
        hist: pd.DataFrame,
        fast: Optional[dict[str, Any]] = None,
    ) -> QuoteSnapshot:
        fast = fast or {}
        last_row = hist.iloc[-1] if not hist.empty else None
        prev_row = hist.iloc[-2] if len(hist) >= 2 else None

        mkt_status = get_indian_market_status()
        is_market_open = bool(mkt_status["is_open"])

        last_price = to_optional_price_decimal(fast.get("last_price")) if is_market_open else None
        if last_price is None and last_row is not None:
            last_price = to_optional_price_decimal(last_row["Close"])
        if last_price is None:
            last_price = to_optional_price_decimal(fast.get("last_price"))
        if last_price is None:
            raise MarketDataUnavailableError(
                f"yfinance returned no valid price for {clean_symbol}.",
                symbol=clean_symbol,
                provider=self.provider_id,
            )

        prev_close = (
            (to_optional_price_decimal(prev_row["Close"]) if prev_row is not None else None)
            or to_optional_price_decimal(fast.get("previous_close"))
            or to_optional_price_decimal(fast.get("regular_market_previous_close"))
            or (to_optional_price_decimal(last_row["Open"]) if last_row is not None else None)
            or last_price
        )
        day_open = (
            (to_optional_price_decimal(last_row["Open"]) if last_row is not None else None)
            or to_optional_price_decimal(fast.get("open"))
            or last_price
        )
        day_high = (
            (to_optional_price_decimal(last_row["High"]) if last_row is not None else None)
            or to_optional_price_decimal(fast.get("day_high"))
            or max(last_price, day_open)
        )
        day_low = (
            (to_optional_price_decimal(last_row["Low"]) if last_row is not None else None)
            or to_optional_price_decimal(fast.get("day_low"))
            or min(last_price, day_open)
        )

        raw_vol = (last_row.get("Volume", None) if last_row is not None else None)
        if raw_vol is None or pd.isna(raw_vol):
            raw_vol = fast.get("last_volume")
        volume = 0 if raw_vol is None or pd.isna(raw_vol) else max(0, int(float(raw_vol)))

        week52_high = to_optional_price_decimal(fast.get("year_high"))
        week52_low = to_optional_price_decimal(fast.get("year_low"))

        if not hist.empty:
            bar_ts = parse_ist_datetime(hist.index[-1])
            today_ist = datetime.now(IST).date()
            if is_market_open and bar_ts.date() == today_ist and fast.get("last_price") is not None:
                quote_ts = datetime.now(IST)
                tier = FreshnessTier.DELAYED
            elif is_market_open and bar_ts.date() == today_ist:
                quote_ts = datetime.now(IST)
                tier = FreshnessTier.DELAYED
            else:
                quote_ts = bar_ts
                tier = FreshnessTier.EOD_HISTORICAL
        else:
            quote_ts = datetime.now(IST)
            tier = FreshnessTier.DELAYED if is_market_open else FreshnessTier.EOD_HISTORICAL

        return self._build_quote(
            clean_symbol=clean_symbol,
            effective_exchange=effective_exchange,
            company_name=company_name,
            last_price=last_price,
            prev_close=prev_close,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            quote_ts=quote_ts,
            week52_high=week52_high,
            week52_low=week52_low,
            freshness_tier=tier,
        )

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        if yf is None:
            raise MarketDataUnavailableError(
                "yfinance package is not installed.",
                symbol=symbol,
                provider=self.provider_id,
            )

        clean_symbol, yahoo_symbol, company_name = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        is_market_open = bool(get_indian_market_status()["is_open"])

        try:
            ticker = yf.Ticker(yahoo_symbol)
            raw_hist = ticker.history(period="5d", interval="1d", auto_adjust=False)
            hist = normalize_ohlcv_dataframe(raw_hist, preferred_symbol=yahoo_symbol)
            # Only fetch fast_info when market is open or if 1y/52w stats are missing and needed
            fast = self._safe_fast_info(ticker) if (is_market_open or hist.empty) else {}
        except Exception as exc:
            raise MarketDataUnavailableError(
                f"yfinance failed fetching quote for {yahoo_symbol}: {exc}",
                symbol=clean_symbol,
                provider=self.provider_id,
            ) from exc

        if hist.empty and not fast.get("last_price"):
            try:
                dl = yf.download(
                    yahoo_symbol,
                    period="5d",
                    interval="1d",
                    auto_adjust=False,
                    progress=False,
                )
                hist = normalize_ohlcv_dataframe(dl, preferred_symbol=yahoo_symbol)
            except Exception:
                hist = pd.DataFrame()

        return self._quote_from_hist_and_fast(
            clean_symbol=clean_symbol,
            effective_exchange=effective_exchange,
            company_name=company_name,
            hist=hist,
            fast=fast,
        )

    def get_quotes_batch(
        self, items: Sequence[tuple[str, Exchange]]
    ) -> dict[tuple[str, str], QuoteSnapshot]:
        """Fetch quotes for multiple symbols in one threaded yfinance batch call."""
        if yf is None or not items:
            return {}

        resolved: list[tuple[str, Exchange, str, str]] = []
        yahoo_to_keys: dict[str, list[tuple[str, Exchange, str]]] = {}
        for raw_sym, exch in items:
            clean_sym, yahoo_sym, company_name = normalize_symbol(raw_sym, exch)
            eff_exch = resolve_exchange(raw_sym, exch)
            resolved.append((clean_sym, eff_exch, yahoo_sym, company_name))
            yahoo_to_keys.setdefault(yahoo_sym, []).append((clean_sym, eff_exch, company_name))

        unique_yahoo = list(yahoo_to_keys.keys())
        if len(unique_yahoo) == 1:
            sym, exch, _, _ = resolved[0]
            try:
                return {(sym, exch.value): self.get_quote(sym, exch)}
            except MarketDataUnavailableError:
                return {}

        try:
            dl = yf.download(
                unique_yahoo,
                period="5d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
        except Exception:
            return {}

        out: dict[tuple[str, str], QuoteSnapshot] = {}
        if dl is None or dl.empty:
            return out

        for yahoo_sym, meta_list in yahoo_to_keys.items():
            try:
                if isinstance(dl.columns, pd.MultiIndex):
                    if yahoo_sym in dl.columns.get_level_values(0):
                        sub_df = dl[yahoo_sym]
                    elif yahoo_sym in dl.columns.get_level_values(1):
                        sub_df = dl.xs(yahoo_sym, axis=1, level=1)
                    else:
                        continue
                elif len(unique_yahoo) == 1:
                    sub_df = dl
                else:
                    # Non-MultiIndex on multi-symbol yf.download is ambiguous; fetch individually cleanly
                    for clean_sym, eff_exch, _ in meta_list:
                        try:
                            out[(clean_sym, eff_exch.value)] = self.get_quote(clean_sym, eff_exch)
                        except MarketDataUnavailableError:
                            continue
                    continue
                hist = normalize_ohlcv_dataframe(sub_df, preferred_symbol=yahoo_sym)
                if hist.empty:
                    continue
                for clean_sym, eff_exch, company_name in meta_list:
                    try:
                        out[(clean_sym, eff_exch.value)] = self._quote_from_hist_and_fast(
                            clean_symbol=clean_sym,
                            effective_exchange=eff_exch,
                            company_name=company_name,
                            hist=hist,
                            fast=None,
                        )
                    except MarketDataUnavailableError:
                        continue
            except Exception:
                continue

        return out

    def _build_fetch_kwargs(
        self,
        tf: str,
        start_date: Optional[date],
        end_date: Optional[date],
        limit: Optional[int],
    ) -> dict[str, Any]:
        if start_date is None and end_date is None:
            return {
                "period": self._select_period(tf, limit),
                "interval": tf,
                "auto_adjust": False,
            }

        today_ist = datetime.now(IST).date()
        eff_end = end_date or today_ist
        eff_start = start_date or (eff_end - timedelta(days=365))
        if tf in self._MAX_LOOKBACK_DAYS:
            min_allowed = today_ist - timedelta(days=self._MAX_LOOKBACK_DAYS[tf])
            if eff_end < min_allowed:
                raise MarketDataUnavailableError(
                    f"yfinance {tf} intraday history is only available within the last "
                    f"{self._MAX_LOOKBACK_DAYS[tf]} days.",
                    provider=self.provider_id,
                )
            eff_start = max(eff_start, min_allowed)

        return {
            "start": eff_start.isoformat(),
            "end": (eff_end + timedelta(days=1)).isoformat(),
            "interval": tf,
            "auto_adjust": False,
        }

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        if yf is None:
            raise MarketDataUnavailableError(
                "yfinance package is not installed.",
                symbol=symbol,
                provider=self.provider_id,
            )

        tf = validate_timeframe(timeframe)
        clean_symbol, yahoo_symbol, _ = normalize_symbol(symbol, exchange)
        fetch_kwargs = self._build_fetch_kwargs(tf, start_date, end_date, limit)

        try:
            ticker = yf.Ticker(yahoo_symbol)
            raw = ticker.history(**fetch_kwargs)
        except Exception as exc:
            raise MarketDataUnavailableError(
                f"yfinance failed fetching {tf} candles for {yahoo_symbol}: {exc}",
                symbol=clean_symbol,
                provider=self.provider_id,
            ) from exc

        df = normalize_ohlcv_dataframe(raw, preferred_symbol=yahoo_symbol)
        if df.empty:
            try:
                dl = yf.download(yahoo_symbol, progress=False, **fetch_kwargs)
                df = normalize_ohlcv_dataframe(dl, preferred_symbol=yahoo_symbol)
            except Exception:
                df = pd.DataFrame()

        bars = dataframe_to_candle_bars(
            df,
            start_date=start_date,
            end_date=end_date,
            limit=limit,
        )
        if not bars:
            raise MarketDataUnavailableError(
                f"yfinance returned empty {tf} candles for {yahoo_symbol}.",
                symbol=clean_symbol,
                provider=self.provider_id,
            )
        return bars
