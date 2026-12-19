"""Angel One market data, NSE research helpers, and ECharts/Plotly chart specs."""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.graph_objects as go
import requests
from plotly.subplots import make_subplots
from dotenv import load_dotenv

from core.db import IST

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

try:
    import pyotp
    from SmartApi import SmartConnect
except ImportError:
    pyotp = None
    SmartConnect = None

KEY_INDICES: dict[str, str] = {
    "NIFTY 50": "^NSEI",
    "SENSEX": "^BSESN",
    "BANK NIFTY": "^NSEBANK",
}

INDEX_ALIASES: dict[str, str] = {
    "NIFTY": "^NSEI",
    "NIFTY 50": "^NSEI",
    "NIFTY50": "^NSEI",
    "^NSEI": "^NSEI",
    "SENSEX": "^BSESN",
    "^BSESN": "^BSESN",
    "BANKNIFTY": "^NSEBANK",
    "BANK NIFTY": "^NSEBANK",
    "NIFTY BANK": "^NSEBANK",
    "^NSEBANK": "^NSEBANK",
}

POPULAR_NSE_STOCKS: list[str] = [
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
    "BHARTIARTL.NS",
    "ITC.NS",
    "LT.NS",
    "AXISBANK.NS",
    "KOTAKBANK.NS",
    "HINDUNILVR.NS",
    "BAJFINANCE.NS",
    "MARUTI.NS",
    "SUNPHARMA.NS",
    "TITAN.NS",
    "WIPRO.NS",
    "HCLTECH.NS",
    "NTPC.NS",
    "POWERGRID.NS",
    "ONGC.NS",
    "TATASTEEL.NS",
    "JSWSTEEL.NS",
    "M&M.NS",
    "ADANIENT.NS",
    "ADANIPORTS.NS",
    "TRENT.NS",
    "BEL.NS",
    "ASIANPAINT.NS",
    "DRREDDY.NS",
    "CIPLA.NS",
]

INTERVAL_ALLOWED_PERIODS: dict[str, tuple[str, ...]] = {
    "1d": ("1mo", "3mo", "6mo", "1y", "2y"),
    "1wk": ("6mo", "1y", "2y", "5y"),
}

DEFAULT_PERIOD_FOR_INTERVAL: dict[str, str] = {
    "1d": "6mo",
    "1wk": "1y",
}

_NSE_BASE_URL = "https://www.nseindia.in"
_NSE_SESSION = requests.Session()
_NSE_SESSION.headers.update(
    {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.in/",
    }
)
_NSE_LOCK = threading.RLock()
_NSE_SESSION_INITIALIZED = False
_ANGEL_LOCK = threading.RLock()
_ANGEL_CLIENT: Any = None
_ANGEL_SESSION_CREATED_AT = 0.0
_ANGEL_SESSION_TTL_SECONDS = 21600.0
_ANGEL_TOKEN_CACHE: dict[tuple[str, str], tuple[str, str]] = {}
_ANGEL_INTERVAL_MAP = {
    "1m": "ONE_MINUTE",
    "5m": "FIVE_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "1h": "ONE_HOUR",
    "1d": "ONE_DAY",
}
_ANGEL_INDEX_SEARCH = {
    "^NSEI": ("NSE", "Nifty 50"),
    "^NSEBANK": ("NSE", "Nifty Bank"),
    "^BSESN": ("BSE", "SENSEX"),
    "^CNXIT": ("NSE", "Nifty IT"),
}


def _nse_get_json(path: str, params: dict[str, str]) -> dict[str, Any]:
    """Fetch a public NSE API response with the cookie session its site requires."""
    global _NSE_SESSION_INITIALIZED
    with _NSE_LOCK:
        if not _NSE_SESSION_INITIALIZED:
            response = _NSE_SESSION.get(f"{_NSE_BASE_URL}/", timeout=12)
            response.raise_for_status()
            _NSE_SESSION_INITIALIZED = True
        response = _NSE_SESSION.get(
            f"{_NSE_BASE_URL}{path}",
            params=params,
            timeout=12,
        )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("NSE public feed returned an invalid response.")
    return payload


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def normalize_indian_symbol(raw_symbol: str) -> str:
    """Normalize an Indian equity or index ticker."""
    cleaned = raw_symbol.strip().upper()
    if not cleaned:
        return ""
    if cleaned in INDEX_ALIASES:
        return INDEX_ALIASES[cleaned]
    if cleaned.startswith("^") or cleaned.endswith(".NS") or cleaned.endswith(".BO"):
        return cleaned
    return f"{cleaned}.NS"


def coerce_period_for_interval(interval: str, requested_period: str | None) -> str:
    """Return a supported historical period for the requested interval."""
    valid_periods = ("1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "max")
    if (
        interval in _ANGEL_INTERVAL_MAP
        and interval != "1d"
        and requested_period in valid_periods
    ):
        return requested_period
    allowed = INTERVAL_ALLOWED_PERIODS.get(interval, ("6mo", "1y"))
    if requested_period in allowed:
        return requested_period
    return DEFAULT_PERIOD_FOR_INTERVAL.get(interval, allowed[0])


def normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Standardize OHLCV columns and convert timestamps to IST."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [str(col[0]) for col in out.columns]

    required = ["Open", "High", "Low", "Close"]
    for col in required:
        if col not in out.columns:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    if "Volume" not in out.columns:
        out["Volume"] = 0

    out = out[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    if out.empty:
        return out

    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None:
        idx = idx.tz_localize(IST)
    else:
        idx = idx.tz_convert(IST)
    out.index = idx
    return out.sort_index()


def _fetch_nse_history(symbol: str, period: str) -> pd.DataFrame:
    if not symbol.endswith(".NS"):
        raise ValueError("NSE public historical data supports NSE-listed equities only.")
    days_by_period = {
        "1d": 1,
        "5d": 7,
        "1mo": 31,
        "3mo": 93,
        "6mo": 186,
        "1y": 366,
        "2y": 732,
        "5y": 1830,
        "max": 3650,
    }
    end_date = datetime.now(IST).date()
    start_date = end_date - timedelta(days=days_by_period.get(period, 186))
    payload = _nse_get_json(
        "/api/historical/cm/equity",
        {
            "symbol": symbol[:-3],
            "series": '["EQ"]',
            "from": start_date.strftime("%d-%m-%Y"),
            "to": end_date.strftime("%d-%m-%Y"),
        },
    )
    rows = payload.get("data") or []
    records: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        records.append(
            {
                "Open": row.get("CH_OPENING_PRICE"),
                "High": row.get("CH_TRADE_HIGH_PRICE"),
                "Low": row.get("CH_TRADE_LOW_PRICE"),
                "Close": row.get("CH_CLOSING_PRICE"),
                "Volume": row.get("CH_TOT_TRADED_QTY", 0),
                "Timestamp": row.get("CH_TIMESTAMP"),
            }
        )
    if not records:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    data = pd.DataFrame.from_records(records).set_index("Timestamp")
    data.index = pd.to_datetime(data.index, format="%d-%b-%Y", errors="coerce")
    data = data.loc[~data.index.isna()]
    data.index = pd.DatetimeIndex(data.index).tz_localize(IST)
    return normalize_ohlcv_df(data)


def _angel_credentials() -> tuple[str, str, str, str]:
    credentials = (
        os.getenv("ANGEL_API_KEY", "").strip(),
        os.getenv("ANGEL_CLIENT_CODE", "").strip(),
        os.getenv("ANGEL_PIN", "").strip(),
        os.getenv("ANGEL_TOTP_SECRET", "").strip(),
    )
    if not all(credentials):
        raise RuntimeError(
            "Configure ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PIN, and "
            "ANGEL_TOTP_SECRET in the root .env file."
        )
    return credentials


def _safe_angel_error(error: Any) -> str:
    message = str(error)
    for key in ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET"):
        secret = os.getenv(key, "").strip()
        if secret:
            message = message.replace(secret, "[REDACTED]")
    return message


def _angel_session(*, refresh: bool = False) -> Any:
    global _ANGEL_CLIENT, _ANGEL_SESSION_CREATED_AT
    if SmartConnect is None or pyotp is None:
        raise RuntimeError(
            "Angel One support is missing. Install the project requirements, "
            "including smartapi-python and pyotp."
        )
    api_key, client_code, pin, totp_secret = _angel_credentials()
    with _ANGEL_LOCK:
        now = time.monotonic()
        if (
            _ANGEL_CLIENT is not None
            and not refresh
            and now - _ANGEL_SESSION_CREATED_AT < _ANGEL_SESSION_TTL_SECONDS
        ):
            return _ANGEL_CLIENT

        client = SmartConnect(api_key=api_key)
        try:
            response = client.generateSession(
                client_code,
                pin,
                pyotp.TOTP(totp_secret.replace(" ", "")).now(),
            )
        except Exception as exc:
            _ANGEL_CLIENT = None
            raise RuntimeError(f"Angel One login failed: {exc}") from exc
        if not isinstance(response, dict) or not response.get("status"):
            _ANGEL_CLIENT = None
            message = (
                response.get("message", "Authentication rejected.")
                if isinstance(response, dict)
                else "Authentication rejected."
            )
            raise RuntimeError(f"Angel One login failed: {message}")

        _ANGEL_CLIENT = client
        _ANGEL_SESSION_CREATED_AT = now
        return client


def _angel_call(call: Any) -> Any:
    try:
        response = call(_angel_session())
    except Exception as exc:
        message = str(exc).lower()
        if "token" not in message and "session" not in message:
            raise
        response = call(_angel_session(refresh=True))
    if isinstance(response, dict) and not response.get("status"):
        error_code = str(response.get("errorcode") or "").upper()
        message = str(response.get("message") or "").lower()
        if (
            error_code in {"AG8001", "AG8002", "AG8003", "AB1010", "AB1007"}
            or "token" in message
            or "session" in message
        ):
            response = call(_angel_session(refresh=True))
    return response


def _resolve_angel_instrument(client: Any, symbol: str) -> tuple[str, str, str]:
    clean = normalize_indian_symbol(symbol)
    if clean in _ANGEL_INDEX_SEARCH:
        exchange, search_name = _ANGEL_INDEX_SEARCH[clean]
    else:
        exchange = "BSE" if clean.endswith(".BO") else "NSE"
        search_name = clean[:-3] if clean.endswith((".NS", ".BO")) else clean

    cache_key = (exchange, clean)
    cached = _ANGEL_TOKEN_CACHE.get(cache_key)
    if cached:
        return exchange, cached[0], cached[1]

    response = client.searchScrip(exchange, search_name)
    if not isinstance(response, dict) or not response.get("status"):
        message = (
            response.get("message", "Symbol lookup failed.")
            if isinstance(response, dict)
            else "Symbol lookup failed."
        )
        raise RuntimeError(f"Angel One symbol lookup failed for {clean}: {message}")

    expected = search_name.upper()
    candidates = response.get("data") or []
    match = next(
        (
            item
            for item in candidates
            if isinstance(item, dict)
            and str(item.get("tradingsymbol") or "").upper()
            in {expected, f"{expected}-EQ"}
            and str(item.get("symboltoken") or "").strip()
        ),
        None,
    )
    if match is None and clean in _ANGEL_INDEX_SEARCH:
        match = next(
            (
                item
                for item in candidates
                if isinstance(item, dict) and str(item.get("symboltoken") or "").strip()
            ),
            None,
        )
    if match is None:
        raise RuntimeError(f"Angel One did not find an instrument for {clean}.")

    trading_symbol = str(match.get("tradingsymbol") or "").strip()
    token = str(match.get("symboltoken") or "").strip()
    _ANGEL_TOKEN_CACHE[cache_key] = (trading_symbol, token)
    return exchange, trading_symbol, token


def _angel_candle_frame(
    symbol: str,
    interval: str,
    start_dt: datetime,
    end_dt: datetime,
) -> pd.DataFrame:
    smart_interval = _ANGEL_INTERVAL_MAP.get(interval)
    if smart_interval is None:
        raise ValueError(f"Angel One does not support candle interval '{interval}'.")

    def request(client: Any) -> Any:
        exchange, _, token = _resolve_angel_instrument(client, symbol)
        return client.getCandleData(
            {
                "exchange": exchange,
                "symboltoken": token,
                "interval": smart_interval,
                "fromdate": start_dt.strftime("%Y-%m-%d %H:%M"),
                "todate": end_dt.strftime("%Y-%m-%d %H:%M"),
            }
        )

    response = _angel_call(request)
    if not isinstance(response, dict) or not response.get("status"):
        message = (
            response.get("message", "Candle request failed.")
            if isinstance(response, dict)
            else "Candle request failed."
        )
        raise RuntimeError(f"Angel One candle request failed: {message}")
    rows = response.get("data") or []
    records: list[dict[str, Any]] = []
    timestamps: list[Any] = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        timestamps.append(row[0])
        records.append(
            {
                "Open": row[1],
                "High": row[2],
                "Low": row[3],
                "Close": row[4],
                "Volume": row[5] if len(row) > 5 else 0,
            }
        )
    if not records:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    frame = pd.DataFrame.from_records(
        records, index=pd.to_datetime(timestamps, errors="coerce")
    )
    frame = frame.loc[~frame.index.isna()]
    return normalize_ohlcv_df(frame)


def fetch_ohlcv(
    symbol: str,
    period: str = "5d",
    interval: str = "15m",
    max_retries: int = 2,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch OHLCV candles exclusively from Angel One SmartAPI."""
    norm_symbol = normalize_indian_symbol(symbol)
    if not norm_symbol:
        return pd.DataFrame(), {
            "symbol": "",
            "latency_ms": 0.0,
            "source": "ANGEL_SMARTAPI",
            "error": "Empty symbol",
        }

    safe_period = coerce_period_for_interval(interval, period)
    start = time.perf_counter()
    _ = max_retries
    period_days = {
        "1d": 1,
        "5d": 5,
        "1mo": 31,
        "3mo": 93,
        "6mo": 186,
        "1y": 366,
        "2y": 732,
        "5y": 1830,
        "max": 3650,
    }.get(safe_period, 31)
    now = datetime.now(IST)
    start_dt = now - timedelta(days=period_days)
    request_interval = "1d" if interval in ("1wk", "1mo") else interval
    try:
        frame = _angel_candle_frame(norm_symbol, request_interval, start_dt, now)
        if interval == "1wk" and not frame.empty:
            frame = frame.resample("W-FRI").agg(
                {
                    "Open": "first",
                    "High": "max",
                    "Low": "min",
                    "Close": "last",
                    "Volume": "sum",
                }
            ).dropna(subset=["Close"])
        if interval == "1mo" and not frame.empty:
            frame = frame.resample("ME").agg(
                {
                    "Open": "first",
                    "High": "max",
                    "Low": "min",
                    "Close": "last",
                    "Volume": "sum",
                }
            ).dropna(subset=["Close"])
        latency_ms = round((time.perf_counter() - start) * 1000.0, 1)
        error = "" if not frame.empty else f"Angel One returned no candles for {norm_symbol}."
        return frame, {
            "symbol": norm_symbol,
            "period": safe_period,
            "interval": interval,
            "latency_ms": latency_ms,
            "source": "ANGEL_SMARTAPI",
            "error": error,
        }
    except Exception as exc:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"]), {
            "symbol": norm_symbol,
            "period": safe_period,
            "interval": interval,
            "latency_ms": round((time.perf_counter() - start) * 1000.0, 1),
            "source": "ANGEL_SMARTAPI",
            "error": _safe_angel_error(exc),
        }


def fetch_quote_snapshot(symbol: str) -> dict[str, Any]:
    """Fetch a quote exclusively from Angel One SmartAPI."""
    norm_symbol = normalize_indian_symbol(symbol)
    daily_df, daily_meta = fetch_ohlcv(
        norm_symbol, period="1mo", interval="1d", max_retries=1
    )
    try:
        def request(client: Any) -> Any:
            exchange, trading_symbol, token = _resolve_angel_instrument(client, norm_symbol)
            if hasattr(client, "getMarketData"):
                full_response = client.getMarketData("FULL", {exchange: [token]})
                if isinstance(full_response, dict) and full_response.get("status"):
                    fetched = (full_response.get("data") or {}).get("fetched") or []
                    if fetched:
                        return {"status": True, "data": fetched[0]}
            return client.ltpData(exchange, trading_symbol, token)

        quote_response = _angel_call(request)
        if not isinstance(quote_response, dict) or not quote_response.get("status"):
            message = (
                quote_response.get("message", "Quote request failed.")
                if isinstance(quote_response, dict)
                else "Quote request failed."
            )
            raise RuntimeError(f"Angel One quote request failed: {message}")
        quote_payload = quote_response.get("data") or {}
    except Exception as exc:
        quote_payload = {}
        quote_error = _safe_angel_error(exc)
    else:
        quote_error = ""

    latest = daily_df.iloc[-1] if not daily_df.empty else None
    ltp_value = _as_float(quote_payload.get("ltp"))
    if ltp_value is None:
        return {
            "symbol": norm_symbol,
            "ltp": None,
            "prev_close": None,
            "change": 0.0,
            "change_pct": 0.0,
            "day_high": None,
            "day_low": None,
            "volume": 0,
            "ema20": None,
            "above_ema20": None,
            "latency_ms": daily_meta.get("latency_ms", 0.0),
            "source": "ANGEL_SMARTAPI",
            "error": quote_error or "Angel One returned no quote.",
        }

    ltp = ltp_value
    prev_close = _as_float(quote_payload.get("close"))
    if prev_close is None:
        prev_close = (
            daily_df["Close"].iloc[-2]
            if len(daily_df) >= 2
            else latest["Open"] if latest is not None else ltp
        )
    day_high = _as_float(quote_payload.get("high")) or (
        float(latest["High"]) if latest is not None else ltp
    )
    day_low = _as_float(quote_payload.get("low")) or (
        float(latest["Low"]) if latest is not None else ltp
    )
    volume_value = (
        quote_payload.get("tradeVolume")
        or quote_payload.get("volume")
        or (latest["Volume"] if latest is not None else 0)
    )
    try:
        volume = max(0, int(float(volume_value or 0)))
    except (TypeError, ValueError):
        volume = 0
    latency_ms = daily_meta.get("latency_ms", 0.0)

    change = round(ltp - prev_close, 2)
    change_pct = round((change / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    ema20: float | None = None
    above_ema20: bool | None = None
    month_high: float | None = None
    month_low: float | None = None
    month_return_pct: float | None = None
    if not daily_df.empty:
        month_high = round(float(daily_df["High"].max()), 2)
        month_low = round(float(daily_df["Low"].min()), 2)
        first_close = float(daily_df["Close"].iloc[0])
        if first_close > 0:
            month_return_pct = round(((ltp - first_close) / first_close) * 100.0, 2)
    if len(daily_df) >= 5:
        ema_series = daily_df["Close"].ewm(span=20, adjust=False).mean()
        ema20 = round(float(ema_series.iloc[-1]), 2)
        above_ema20 = ltp >= ema20

    return {
        "symbol": norm_symbol,
        "ltp": round(ltp, 2),
        "prev_close": round(prev_close, 2),
        "change": change,
        "change_pct": change_pct,
        "day_high": round(day_high, 2),
        "day_low": round(day_low, 2),
        "month_high": month_high,
        "month_low": month_low,
        "month_return_pct": month_return_pct,
        "volume": volume,
        "ema20": ema20,
        "above_ema20": above_ema20,
        "latency_ms": latency_ms,
        "source": "ANGEL_SMARTAPI",
        "error": "",
    }


def fetch_candles_for_sl_check(symbol: str, opened_at_iso: str) -> pd.DataFrame:
    """Fetch verified daily candles for stop checks."""
    _ = opened_at_iso
    df, _ = fetch_ohlcv(symbol, period="1y", interval="1d", max_retries=1)
    return df


def build_echarts_candlestick_option(
    df: pd.DataFrame,
    symbol: str,
    interval: str = "15m",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_volume: bool = True,
    open_position: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a TradingView-style Apache ECharts option using dataset.source."""
    if df is None or df.empty:
        return {}

    chart_df = df.copy()
    time_fmt = "%d %b %y" if interval in ("1d", "1wk") else "%d %b %H:%M"
    chart_df["Time"] = chart_df.index.strftime(time_fmt)
    chart_df["Open"] = chart_df["Open"].round(2)
    chart_df["Close"] = chart_df["Close"].round(2)
    chart_df["Low"] = chart_df["Low"].round(2)
    chart_df["High"] = chart_df["High"].round(2)
    chart_df["EMA20"] = chart_df["Close"].ewm(span=20, adjust=False).mean().round(2)
    chart_df["EMA50"] = chart_df["Close"].ewm(span=50, adjust=False).mean().round(2)
    source_df = chart_df[["Time", "Open", "Close", "Low", "High", "Volume", "EMA20", "EMA50"]].reset_index(
        drop=True
    )

    mark_lines: list[dict[str, Any]] = []
    if open_position is not None:
        if open_position.get("avg_entry_price") is not None:
            val = round(float(open_position["avg_entry_price"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "Entry",
                    "lineStyle": {"color": "#38BDF8", "type": "dashed"},
                    "label": {"formatter": f"Entry {val}"},
                }
            )
        if open_position.get("stop_loss") is not None:
            val = round(float(open_position["stop_loss"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "SL",
                    "lineStyle": {"color": "#F23645", "type": "dashed"},
                    "label": {"formatter": f"SL {val}"},
                }
            )
        if open_position.get("target_price") is not None:
            val = round(float(open_position["target_price"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "Target",
                    "lineStyle": {"color": "#089981", "type": "dashed"},
                    "label": {"formatter": f"Target {val}"},
                }
            )

    candle_series: dict[str, Any] = {
        "name": symbol,
        "type": "candlestick",
        "xAxisIndex": 0,
        "yAxisIndex": 0,
        "encode": {"x": "Time", "y": ["Open", "Close", "Low", "High"]},
        "itemStyle": {
            "color": "#089981",
            "color0": "#F23645",
            "borderColor": "#089981",
            "borderColor0": "#F23645",
        },
    }
    if mark_lines:
        candle_series["markLine"] = {
            "symbol": ["none", "none"],
            "silent": True,
            "data": mark_lines,
        }

    series: list[dict[str, Any]] = [candle_series]
    if show_ema20 and len(source_df) >= 2:
        series.append(
            {
                "name": "EMA 20",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "showSymbol": False,
                "lineStyle": {"width": 1.6, "color": "#2962FF"},
                "encode": {"x": "Time", "y": "EMA20"},
            }
        )
    if show_ema50 and len(source_df) >= 2:
        series.append(
            {
                "name": "EMA 50",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "showSymbol": False,
                "lineStyle": {"width": 1.6, "color": "#F59E0B"},
                "encode": {"x": "Time", "y": "EMA50"},
            }
        )

    if show_volume:
        series.append(
            {
                "name": "Volume",
                "type": "bar",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "encode": {"x": "Time", "y": "Volume"},
                "itemStyle": {"color": "#3B82F6", "opacity": 0.45},
            }
        )
        grids = [
            {"left": "6%", "right": "3%", "top": "10%", "height": "55%"},
            {"left": "6%", "right": "3%", "top": "71%", "height": "15%"},
        ]
        x_axes = [
            {"type": "category", "gridIndex": 0, "boundaryGap": True, "axisLine": {"onZero": False}},
            {
                "type": "category",
                "gridIndex": 1,
                "boundaryGap": True,
                "axisLabel": {"show": False},
                "axisTick": {"show": False},
            },
        ]
        y_axes = [
            {"scale": True, "gridIndex": 0},
            {"scale": True, "gridIndex": 1, "splitNumber": 2, "axisLabel": {"show": False}},
        ]
        zoom_axes = [0, 1]
    else:
        grids = [{"left": "6%", "right": "3%", "top": "10%", "height": "74%"}]
        x_axes = [{"type": "category", "gridIndex": 0, "boundaryGap": True, "axisLine": {"onZero": False}}]
        y_axes = [{"scale": True, "gridIndex": 0}]
        zoom_axes = [0]

    return {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": grids,
        "xAxis": x_axes,
        "yAxis": y_axes,
        "dataZoom": [
            {"type": "inside", "xAxisIndex": zoom_axes, "start": 35, "end": 100},
            {"type": "slider", "xAxisIndex": zoom_axes, "top": "91%", "height": 18, "start": 35, "end": 100},
        ],
        "series": series,
    }


def build_echarts_equity_option(curve_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts equity curve & drawdown spec using dataset.source."""
    if curve_df is None or curve_df.empty:
        return {}

    plot_df = curve_df.copy()
    plot_df["Trade"] = "#" + plot_df["trade_num"].astype(str)
    source_df = plot_df[["Trade", "equity", "drawdown_pct", "symbol", "net_pnl"]].reset_index(
        drop=True
    )

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": [
            {"left": 14, "right": 14, "top": 38, "height": "48%"},
            {"left": 14, "right": 14, "top": "68%", "height": "17%"},
        ],
        "xAxis": [
            {"type": "category", "gridIndex": 0, "boundaryGap": False, "axisTick": {"show": False}},
            {"type": "category", "gridIndex": 1, "axisLabel": {"show": False}, "axisTick": {"show": False}},
        ],
        "yAxis": [
            {"type": "value", "gridIndex": 0, "scale": True, "axisLabel": {"formatter": "₹%,.0f"}},
            {"type": "value", "gridIndex": 1, "axisLabel": {"formatter": "%.1f%%"}},
        ],
        "dataZoom": [
            {"type": "inside", "xAxisIndex": [0, 1]},
            {"type": "slider", "xAxisIndex": [0, 1], "top": "91%", "height": 16},
        ],
        "series": [
            {
                "name": "Equity (₹)",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "smooth": 0.3,
                "showSymbol": len(source_df) <= 12,
                "areaStyle": {"opacity": 0.18},
                "lineStyle": {"width": 2.5},
                "encode": {"x": "Trade", "y": "equity", "tooltip": ["equity", "net_pnl", "symbol"]},
            },
            {
                "name": "Drawdown (%)",
                "type": "bar",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "itemStyle": {"color": "#F23645"},
                "encode": {"x": "Trade", "y": "drawdown_pct"},
            },
        ],
    }


def build_echarts_strategy_bar_option(strat_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts strategy Net P&L & Win Rate comparison chart."""
    if strat_df is None or strat_df.empty:
        return {}

    source_df = strat_df[["Strategy", "Net P&L (₹)", "Win Rate (%)", "Trades"]].reset_index(
        drop=True
    )
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": {"left": 14, "right": 14, "top": 42, "bottom": 12},
        "xAxis": {"type": "category", "axisTick": {"show": False}},
        "yAxis": [
            {"type": "value", "name": "Net P&L", "axisLabel": {"formatter": "₹%,.0f"}},
            {"type": "value", "name": "Win Rate", "min": 0, "max": 100, "axisLabel": {"formatter": "%.0f%%"}},
        ],
        "series": [
            {
                "name": "Net P&L (₹)",
                "type": "bar",
                "barMaxWidth": 42,
                "yAxisIndex": 0,
                "encode": {"x": "Strategy", "y": "Net P&L (₹)"},
            },
            {
                "name": "Win Rate (%)",
                "type": "line",
                "smooth": 0.25,
                "yAxisIndex": 1,
                "encode": {"x": "Strategy", "y": "Win Rate (%)"},
            },
        ],
    }


def build_echarts_allocation_option(df: pd.DataFrame, name_col: str, title: str) -> dict[str, Any]:
    """Build an Apache ECharts donut chart spec for stock or sector allocation."""
    if df is None or df.empty:
        return {}

    source_df = df[[name_col, "Market Value (₹)"]].reset_index(drop=True)
    return {
        "tooltip": {"trigger": "item", "formatter": "{b}: ({d}%)"},
        "legend": {"bottom": 0, "icon": "circle", "itemWidth": 8, "itemHeight": 8},
        "dataset": {"source": source_df},
        "series": [
            {
                "name": title,
                "type": "pie",
                "radius": ["52%", "78%"],
                "center": ["50%", "42%"],
                "padAngle": 2,
                "itemStyle": {"borderRadius": 6},
                "avoidLabelOverlap": True,
                "label": {"show": False},
                "encode": {"itemName": name_col, "value": "Market Value (₹)"},
            }
        ],
    }


def build_echarts_daily_pnl_option(daily_df: pd.DataFrame) -> dict[str, Any]:
    """Build a Zerodha Console-style daily Net P&L bar chart with green/red splits."""
    if daily_df is None or daily_df.empty:
        return {}

    source = daily_df[["Date", "Net P&L (₹)", "Trades", "Win Rate (%)"]].copy()
    source["Profit"] = source["Net P&L (₹)"].where(source["Net P&L (₹)"] >= 0, None)
    source["Loss"] = source["Net P&L (₹)"].where(source["Net P&L (₹)"] < 0, None)
    source = source.reset_index(drop=True)

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source},
        "grid": {"left": 14, "right": 14, "top": 38, "bottom": 14},
        "xAxis": {"type": "category", "axisTick": {"show": False}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "₹%,.0f"}},
        "series": [
            {
                "name": "Profit",
                "type": "bar",
                "stack": "pnl",
                "barMaxWidth": 34,
                "itemStyle": {"color": "#089981"},
                "encode": {"x": "Date", "y": "Profit", "tooltip": ["Net P&L (₹)", "Trades", "Win Rate (%)"]},
            },
            {
                "name": "Loss",
                "type": "bar",
                "stack": "pnl",
                "barMaxWidth": 34,
                "itemStyle": {"color": "#F23645"},
                "encode": {"x": "Date", "y": "Loss", "tooltip": ["Net P&L (₹)", "Trades", "Win Rate (%)"]},
            },
        ],
    }


def build_candlestick_figure(
    df: pd.DataFrame,
    symbol: str,
    interval: str = "15m",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_volume: bool = True,
    open_position: dict[str, Any] | None = None,
) -> go.Figure:
    """Build a Plotly candlestick figure with Indian market rangebreaks (kept for compatibility)."""
    rows = 2 if show_volume else 1
    row_heights = [0.76, 0.24] if show_volume else [1.0]

    fig = make_subplots(
        rows=rows,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=row_heights,
    )

    if df is None or df.empty:
        fig.update_layout(
            title=f"{symbol} — No chart data available",
            height=480,
            xaxis_rangeslider_visible=False,
        )
        return fig

    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["Open"],
            high=df["High"],
            low=df["Low"],
            close=df["Close"],
            name=symbol,
            increasing_line_color="#089981",
            decreasing_line_color="#F23645",
        ),
        row=1,
        col=1,
    )

    if show_ema20 and len(df) >= 2:
        ema20 = df["Close"].ewm(span=20, adjust=False).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=ema20,
                mode="lines",
                name="EMA 20",
                line=dict(color="#2962FF", width=1.6),
            ),
            row=1,
            col=1,
        )

    if show_ema50 and len(df) >= 2:
        ema50 = df["Close"].ewm(span=50, adjust=False).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=ema50,
                mode="lines",
                name="EMA 50",
                line=dict(color="#F59E0B", width=1.6),
            ),
            row=1,
            col=1,
        )

    if open_position is not None:
        avg_entry = open_position.get("avg_entry_price")
        sl = open_position.get("stop_loss")
        tgt = open_position.get("target_price")
        if avg_entry is not None:
            fig.add_hline(
                y=float(avg_entry),
                line_dash="dot",
                line_color="#38BDF8",
                annotation_text=f"Entry ₹{float(avg_entry):,.2f}",
                row=1,
                col=1,
            )
        if sl is not None:
            fig.add_hline(
                y=float(sl),
                line_dash="dash",
                line_color="#F23645",
                annotation_text=f"SL ₹{float(sl):,.2f}",
                row=1,
                col=1,
            )
        if tgt is not None:
            fig.add_hline(
                y=float(tgt),
                line_dash="dash",
                line_color="#089981",
                annotation_text=f"Target ₹{float(tgt):,.2f}",
                row=1,
                col=1,
            )

    if show_volume and "Volume" in df.columns:
        vol_colors = [
            "#089981" if c >= o else "#F23645"
            for o, c in zip(df["Open"], df["Close"])
        ]
        fig.add_trace(
            go.Bar(
                x=df.index,
                y=df["Volume"],
                name="Volume",
                marker_color=vol_colors,
                opacity=0.65,
            ),
            row=2,
            col=1,
        )

    rangebreaks: list[dict[str, Any]] = [dict(bounds=["sat", "mon"])]
    if interval not in ("1d", "1wk"):
        rangebreaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))

    fig.update_xaxes(rangebreaks=rangebreaks)
    fig.update_layout(
        title=f"{symbol} ({interval})",
        height=520 if show_volume else 460,
        xaxis_rangeslider_visible=False,
        margin=dict(l=16, r=16, t=44, b=16),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    return fig


def is_indian_market_open(now_dt: datetime | None = None) -> tuple[bool, str]:
    """Return (is_open, formatted_ist_time) for NSE/BSE cash market hours (09:15–15:30 IST)."""
    dt = (now_dt.astimezone(IST) if now_dt and now_dt.tzinfo else (now_dt.replace(tzinfo=IST) if now_dt else datetime.now(IST)))
    time_label = dt.strftime("%H:%M IST")
    if dt.weekday() >= 5:
        return False, time_label
    minutes = dt.hour * 60 + dt.minute
    is_open = (9 * 60 + 15) <= minutes <= (15 * 60 + 30)
    return is_open, time_label


def fetch_stock_fundamentals(symbol: str) -> dict[str, Any]:
    """Fetch available quote metadata from NSE's free public endpoints."""
    norm = normalize_indian_symbol(symbol)
    if not norm:
        return {"symbol": "", "error": "Empty symbol"}
    try:
        if not norm.endswith(".NS"):
            raise ValueError("NSE public metadata is available for NSE equities only.")
        payload = _nse_get_json(
            "/api/quote-equity",
            {"symbol": norm[:-3], "section": "trade_info"},
        )
        price_info = payload.get("priceInfo") or {}
        info = payload.get("info") or {}
        industry = payload.get("industryInfo") or {}
        security = payload.get("securityInfo") or {}
        market_book = payload.get("marketDeptOrderBook") or {}
        trade_info = market_book.get("tradeInfo") or {}
        last_price = _as_float(price_info.get("lastPrice"))
        week_range = price_info.get("weekHighLow") or {}
        return {
            "symbol": norm,
            "company_name": info.get("companyName") or norm,
            "sector": industry.get("sector") or "Indian Equity",
            "industry": industry.get("industry") or industry.get("basicIndustry") or "—",
            "current_price": round(last_price, 2) if last_price is not None else None,
            "market_cap": _as_float(trade_info.get("marketCap")),
            "pe_ratio": None,
            "pb_ratio": None,
            "roe_pct": None,
            "dividend_yield_pct": None,
            "fifty_two_week_high": (
                round(_as_float(week_range["max"]), 2)
                if _as_float(week_range.get("max")) is not None
                else None
            ),
            "fifty_two_week_low": (
                round(_as_float(week_range["min"]), 2)
                if _as_float(week_range.get("min")) is not None
                else None
            ),
            "beta": None,
            "face_value": security.get("faceValue"),
            "error": "",
        }
    except Exception as exc:
        return {"symbol": norm, "company_name": norm, "error": str(exc)}


def build_echarts_sip_option(sip_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts SIP wealth projection chart using dataset.source."""
    if sip_df is None or sip_df.empty:
        return {}
    source = sip_df[["Year", "Invested (₹)", "Projected Value (₹)", "Est. Gain (₹)"]].reset_index(
        drop=True
    )
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source},
        "grid": {"left": 14, "right": 14, "top": 40, "bottom": 16},
        "xAxis": {"type": "category", "boundaryGap": False, "axisTick": {"show": False}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "₹%,.0f"}},
        "series": [
            {
                "name": "Invested (₹)",
                "type": "line",
                "smooth": 0.25,
                "showSymbol": False,
                "lineStyle": {"width": 2, "type": "dashed"},
                "encode": {"x": "Year", "y": "Invested (₹)"},
            },
            {
                "name": "Projected Value (₹)",
                "type": "line",
                "smooth": 0.3,
                "showSymbol": True,
                "areaStyle": {"opacity": 0.18},
                "lineStyle": {"width": 2.5},
                "encode": {"x": "Year", "y": "Projected Value (₹)", "tooltip": ["Invested (₹)", "Projected Value (₹)", "Est. Gain (₹)"]},
            },
        ],
    }
