"""Market data access: adjusted daily OHLCV, SQLite cache, weekly resampling,
and a best-effort earnings calendar.

The provider interface is swappable; tests inject in-memory fakes and never
touch the network.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import threading
import time as time_mod
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional, Protocol, runtime_checkable

import numpy as np
import pandas as pd

from .calendar import IST, ExchangeCalendar
from .models import (
    EARNINGS_KNOWN,
    EARNINGS_NONE,
    EARNINGS_UNKNOWN,
    EarningsInfo,
)

try:  # pragma: no cover - optional at import time, present in requirements
    import yfinance as yf
except Exception:  # noqa: BLE001
    yf = None  # type: ignore[assignment]

logger = logging.getLogger("signals.data")

REQUIRED_COLUMNS = ("open", "high", "low", "close", "volume")
_OHLC_COLUMNS = ("open", "high", "low", "close")


class DataUnavailableError(RuntimeError):
    """Raised when no usable market history can be obtained."""

    def __init__(self, message: str, *, ticker: str | None = None) -> None:
        super().__init__(message)
        self.ticker = ticker


# ---------------------------------------------------------------------------
# Ticker / frame helpers
# ---------------------------------------------------------------------------
def to_yahoo_ticker(symbol: str, exchange: str = "NSE") -> str:
    raw = str(symbol).strip().upper()
    if not raw:
        raise ValueError("Symbol cannot be blank.")
    if raw.startswith("^") or raw.endswith(".NS") or raw.endswith(".BO"):
        return raw
    return f"{raw}.BO" if str(exchange).upper() == "BSE" else f"{raw}.NS"


def clean_symbol(symbol: str) -> str:
    raw = str(symbol).strip().upper()
    for suffix in (".NS", ".BO"):
        if raw.endswith(suffix):
            return raw[: -len(suffix)]
    return raw


def empty_daily_frame() -> pd.DataFrame:
    idx = pd.DatetimeIndex([], name="date")
    return pd.DataFrame(columns=list(REQUIRED_COLUMNS), index=idx, dtype=float)


def normalize_daily_frame(
    raw: pd.DataFrame | None,
    *,
    timezone: str = "Asia/Kolkata",
) -> pd.DataFrame:
    """Coerce a Yahoo-shaped frame into sorted, adjusted OHLCV columns.

    Rows with missing/non-positive OHLC are dropped; a missing volume becomes 0.
    No prices are invented or forward-filled.
    """
    if raw is None or len(raw) == 0:
        return empty_daily_frame()
    frame = raw.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        # Flatten simple (ticker, field) or (field, ticker) frames.
        flat = []
        for col in frame.columns:
            parts = [str(p) for p in col if str(p) and not str(p).startswith("Unnamed")]
            lowered = [p.lower().replace(" ", "_") for p in parts]
            chosen = next((c for c in lowered if c in REQUIRED_COLUMNS or c == "adj_close"), lowered[-1] if lowered else "")
            flat.append(chosen)
        frame.columns = flat
    renamed: dict[Any, str] = {}
    for col in frame.columns:
        key = str(col).strip().lower().replace(" ", "_")
        if key in REQUIRED_COLUMNS or key == "adj_close":
            renamed[col] = key
    frame = frame.rename(columns=renamed)
    if "close" not in frame.columns:
        return empty_daily_frame()
    if "adj_close" in frame.columns and "close" not in frame.columns:
        frame["close"] = frame["adj_close"]
    for col in REQUIRED_COLUMNS:
        if col not in frame.columns:
            frame[col] = np.nan if col != "volume" else 0.0
    frame = frame[list(REQUIRED_COLUMNS)].apply(pd.to_numeric, errors="coerce")

    index = pd.to_datetime(frame.index, errors="coerce")
    if getattr(index, "tz", None) is not None:
        index = index.tz_convert(timezone).tz_localize(None)
    index = index.normalize()
    frame.index = pd.DatetimeIndex(index, name="date")
    frame = frame[~frame.index.isna()]
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    frame = frame.replace([np.inf, -np.inf], np.nan)
    frame = frame.dropna(subset=list(_OHLC_COLUMNS))
    frame = frame[(frame[list(_OHLC_COLUMNS)] > 0).all(axis=1)]
    frame["volume"] = frame["volume"].fillna(0.0).clip(lower=0.0)
    frame.index.name = "date"
    return frame.astype(float)


def slice_dates(frame: pd.DataFrame, start: date | None, end: date | None) -> pd.DataFrame:
    if frame.empty:
        return frame
    mask = pd.Series(True, index=frame.index)
    if start is not None:
        mask &= frame.index >= pd.Timestamp(start)
    if end is not None:
        mask &= frame.index <= pd.Timestamp(end)
    return frame.loc[mask]


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------
@runtime_checkable
class MarketDataProvider(Protocol):
    def get_daily(self, ticker: str, start: date, end: date) -> pd.DataFrame: ...


class YFinanceProvider:
    """Adjusted daily OHLCV via yfinance (auto_adjust=True)."""

    provider_id = "YFINANCE"

    def __init__(
        self,
        *,
        timeout: float = 20.0,
        retries: int = 3,
        download_fn: Callable[..., pd.DataFrame] | None = None,
        ticker_factory: Callable[[str], Any] | None = None,
        sleep_fn: Callable[[float], None] = time_mod.sleep,
    ) -> None:
        self._timeout = timeout
        self._retries = max(1, retries)
        self._download_fn = download_fn
        self._ticker_factory = ticker_factory
        self._sleep = sleep_fn

    def _yf_download(self, **kwargs: Any) -> pd.DataFrame:
        if self._download_fn is not None:
            return self._download_fn(**kwargs)
        if yf is None:
            raise DataUnavailableError("yfinance is not installed.")
        return yf.download(**kwargs)

    def _yf_ticker(self, ticker: str) -> Any:
        if self._ticker_factory is not None:
            return self._ticker_factory(ticker)
        if yf is None:
            raise DataUnavailableError("yfinance is not installed.")
        return yf.Ticker(ticker)

    def fetch_one(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        last_exc: Exception | None = None
        for attempt in range(self._retries):
            try:
                ticker_obj = self._yf_ticker(ticker)
                raw = ticker_obj.history(
                    start=start.isoformat(),
                    end=(end + timedelta(days=1)).isoformat(),
                    interval="1d",
                    auto_adjust=True,
                    actions=False,
                    timeout=self._timeout,
                )
                frame = normalize_daily_frame(raw)
                if frame.empty:
                    raise DataUnavailableError(
                        f"No adjusted daily history returned for {ticker}.", ticker=ticker
                    )
                return frame
            except DataUnavailableError as exc:
                last_exc = exc
            except Exception as exc:  # noqa: BLE001 - network/parsing failures
                last_exc = exc
            if attempt + 1 < self._retries:
                self._sleep(1.0 * (attempt + 1))
        raise DataUnavailableError(
            f"Failed to fetch daily history for {ticker}: {last_exc}", ticker=ticker
        )

    def get_daily(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        return self.fetch_one(ticker, start, end)

    @staticmethod
    def _extract_from_download(raw: pd.DataFrame, tickers: list[str]) -> dict[str, pd.DataFrame]:
        out: dict[str, pd.DataFrame] = {}
        if raw is None or len(raw) == 0:
            return out
        if not isinstance(raw.columns, pd.MultiIndex):
            if len(tickers) >= 1:
                frame = normalize_daily_frame(raw)
                if not frame.empty:
                    out[tickers[0]] = frame
            return out
        level0 = {str(x) for x in raw.columns.get_level_values(0)}
        level1 = {str(x) for x in raw.columns.get_level_values(1)}
        for ticker in tickers:
            try:
                if ticker in level0:
                    sub = raw[ticker]
                elif ticker in level1:
                    sub = raw.xs(ticker, axis=1, level=1)
                else:
                    continue
                frame = normalize_daily_frame(sub)
                if not frame.empty:
                    out[ticker] = frame
            except Exception:  # noqa: BLE001
                continue
        return out

    def fetch_many(
        self,
        tickers: Iterable[str],
        start: date,
        end: date,
        *,
        chunk_size: int = 25,
        pause_seconds: float = 0.5,
        progress: Callable[[int, int, int], None] | None = None,
    ) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
        """Batch-download adjusted daily history; failures are reported per ticker."""
        items = list(dict.fromkeys(tickers))
        frames: dict[str, pd.DataFrame] = {}
        errors: dict[str, str] = {}
        if not items:
            return frames, errors
        total = len(items)
        for start_idx in range(0, total, max(1, chunk_size)):
            chunk = items[start_idx : start_idx + max(1, chunk_size)]
            try:
                raw = self._yf_download(
                    tickers=chunk,
                    start=start.isoformat(),
                    end=(end + timedelta(days=1)).isoformat(),
                    interval="1d",
                    auto_adjust=True,
                    actions=False,
                    group_by="ticker",
                    threads=True,
                    progress=False,
                )
                chunk_frames = self._extract_from_download(raw, chunk)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Batch download failed for %d tickers: %s", len(chunk), exc)
                chunk_frames = {}
            for ticker in chunk:
                if ticker in chunk_frames:
                    frames[ticker] = chunk_frames[ticker]
                else:
                    try:
                        frames[ticker] = self.fetch_one(ticker, start, end)
                    except Exception as exc:  # noqa: BLE001
                        errors[ticker] = str(exc)
            if progress:
                progress(min(start_idx + len(chunk), total), total, len(frames))
            if start_idx + len(chunk) < total and pause_seconds > 0:
                self._sleep(pause_seconds)
        return frames, errors


# ---------------------------------------------------------------------------
# SQLite cache
# ---------------------------------------------------------------------------
class BarCache:
    """Small SQLite bar store with an in-memory fallback (write failures are non-fatal)."""

    def __init__(self, path: str | Path | None) -> None:
        self.path = Path(path) if path else None
        self._lock = threading.RLock()
        self._mem: dict[str, pd.DataFrame] = {}
        self._conn: sqlite3.Connection | None = None
        if self.path is not None:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(self.path), check_same_thread=False)
                conn.execute("PRAGMA journal_mode = WAL;")
                conn.execute("PRAGMA busy_timeout = 5000;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS bars (
                        ticker TEXT NOT NULL,
                        date TEXT NOT NULL,
                        open REAL NOT NULL,
                        high REAL NOT NULL,
                        low REAL NOT NULL,
                        close REAL NOT NULL,
                        volume REAL NOT NULL,
                        PRIMARY KEY (ticker, date)
                    )
                    """
                )
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
                )
                conn.commit()
                self._conn = conn
            except Exception as exc:  # noqa: BLE001
                logger.warning("SQLite cache unavailable at %s (%s); using memory cache.", self.path, exc)
                self._conn = None

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                try:
                    self._conn.close()
                finally:
                    self._conn = None

    def read(self, ticker: str) -> pd.DataFrame:
        with self._lock:
            if ticker in self._mem:
                return self._mem[ticker].copy()
            if self._conn is None:
                return empty_daily_frame()
            try:
                rows = self._conn.execute(
                    "SELECT date, open, high, low, close, volume FROM bars WHERE ticker = ? ORDER BY date",
                    (ticker,),
                ).fetchall()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Cache read failed for %s: %s", ticker, exc)
                return empty_daily_frame()
        if not rows:
            return empty_daily_frame()
        frame = pd.DataFrame(rows, columns=["date", *REQUIRED_COLUMNS])
        frame["date"] = pd.to_datetime(frame["date"])
        frame = frame.set_index("date").sort_index()
        frame.index.name = "date"
        frame = frame.astype(float)
        with self._lock:
            self._mem[ticker] = frame.copy()
        return frame

    def write(self, ticker: str, frame: pd.DataFrame) -> None:
        if frame is None or frame.empty:
            return
        clean = normalize_daily_frame(frame)
        if clean.empty:
            return
        with self._lock:
            existing = self._mem.get(ticker)
            if existing is None and self._conn is not None:
                existing = self.read(ticker)
            merged = clean if existing is None or existing.empty else pd.concat([existing, clean])
            merged = merged[~merged.index.duplicated(keep="last")].sort_index()
            self._mem[ticker] = merged.copy()
            if self._conn is not None:
                try:
                    values = [
                        (
                            ticker,
                            idx.date().isoformat(),
                            float(row.open),
                            float(row.high),
                            float(row.low),
                            float(row.close),
                            float(row.volume),
                        )
                        for idx, row in clean.iterrows()
                    ]
                    self._conn.executemany(
                        "INSERT OR REPLACE INTO bars (ticker, date, open, high, low, close, volume) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        values,
                    )
                    self._conn.commit()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Cache write failed for %s: %s", ticker, exc)

    def has(self, ticker: str) -> bool:
        return not self.read(ticker).empty

    def write_many(self, frames: Mapping[str, pd.DataFrame]) -> None:
        for ticker, frame in frames.items():
            self.write(ticker, frame)


class CachedMarketData:
    """Provider wrapper with incremental cache fills; failures degrade to cached data."""

    def __init__(self, provider: MarketDataProvider, cache: BarCache) -> None:
        self.provider = provider
        self.cache = cache

    def get_daily(
        self,
        ticker: str,
        start: date,
        end: date,
        *,
        offline: bool = False,
        refresh: bool = False,
    ) -> pd.DataFrame:
        cached = self.cache.read(ticker)
        if offline:
            if cached.empty:
                raise DataUnavailableError(f"No cached history for {ticker} (offline).", ticker=ticker)
            return slice_dates(cached, start, end)

        need_fetch = refresh or cached.empty
        frames: list[pd.DataFrame] = []
        if not need_fetch:
            first = cached.index.min().date()
            last = cached.index.max().date()
            if start < first:
                try:
                    frames.append(self.provider.get_daily(ticker, start, first - timedelta(days=1)))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Earlier history fetch failed for %s: %s", ticker, exc)
            if end > last:
                try:
                    frames.append(self.provider.get_daily(ticker, last + timedelta(days=1), end))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Tail history fetch failed for %s: %s", ticker, exc)
        else:
            frames.append(self.provider.get_daily(ticker, start, end))

        for frame in frames:
            if frame is not None and not frame.empty:
                self.cache.write(ticker, frame)
        merged = self.cache.read(ticker)
        if merged.empty:
            raise DataUnavailableError(f"No daily history available for {ticker}.", ticker=ticker)
        return slice_dates(merged, start, end)

    def ensure_universe(
        self,
        tickers: Iterable[str],
        start: date,
        end: date,
        *,
        offline: bool = False,
        refresh: bool = False,
        chunk_size: int = 25,
        pause_seconds: float = 0.5,
        fetcher: YFinanceProvider | None = None,
        progress: Callable[[int, int, int], None] | None = None,
    ) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
        """Load many tickers, fetching only what the cache does not cover."""
        items = list(dict.fromkeys(tickers))
        frames: dict[str, pd.DataFrame] = {}
        errors: dict[str, str] = {}
        missing: list[str] = []
        for ticker in items:
            cached = self.cache.read(ticker)
            if offline:
                if cached.empty:
                    errors[ticker] = "not in cache (offline)"
                else:
                    frames[ticker] = slice_dates(cached, start, end)
                continue
            covered = (
                not refresh
                and not cached.empty
                and cached.index.min().date() <= start
                and cached.index.max().date() >= end - timedelta(days=4)
            )
            if covered:
                frames[ticker] = slice_dates(cached, start, end)
            else:
                missing.append(ticker)
        if missing and not offline:
            if fetcher is None:
                raise DataUnavailableError("A YFinanceProvider-like fetcher is required for fetching.")
            fetched, fetch_errors = fetcher.fetch_many(
                missing,
                start,
                end,
                chunk_size=chunk_size,
                pause_seconds=pause_seconds,
                progress=progress,
            )
            self.cache.write_many(fetched)
            for ticker, frame in fetched.items():
                frames[ticker] = slice_dates(frame, start, end)
            errors.update(fetch_errors)
        return frames, errors


# ---------------------------------------------------------------------------
# Weekly candles
# ---------------------------------------------------------------------------
def to_weekly(daily: pd.DataFrame, calendar: ExchangeCalendar) -> pd.DataFrame:
    """Resample adjusted daily bars into weeks with a causal availability date.

    ``available_from`` is the last scheduled trading session of the week (using
    the holiday calendar). A week's bar is only eligible for a signal when
    ``as_of_session >= available_from``; a mid-week evaluation therefore never
    sees the still-forming weekly candle.
    """
    if daily is None or daily.empty:
        cols = list(REQUIRED_COLUMNS) + ["available_from", "available_ordinal"]
        return pd.DataFrame(columns=cols, index=pd.DatetimeIndex([], name="week_end"))
    frame = daily.sort_index()
    periods = frame.index.to_period("W-FRI")
    codes = periods.asi8
    n = len(frame)
    if n == 0:
        cols = list(REQUIRED_COLUMNS) + ["available_from", "available_ordinal"]
        return pd.DataFrame(columns=cols, index=pd.DatetimeIndex([], name="week_end"))
    # Rows are time-sorted, so week groups are contiguous; reduceat gives the
    # same OHLCV aggregation as groupby without the per-symbol groupby overhead.
    starts = np.r_[0, np.flatnonzero(codes[1:] != codes[:-1]) + 1]
    ends = np.r_[starts[1:], n]
    open_ = frame["open"].to_numpy(dtype=float)
    high_ = frame["high"].to_numpy(dtype=float)
    low_ = frame["low"].to_numpy(dtype=float)
    close_ = frame["close"].to_numpy(dtype=float)
    volume_ = frame["volume"].to_numpy(dtype=float)
    agg = pd.DataFrame(
        {
            "open": open_[starts],
            "high": np.maximum.reduceat(high_, starts),
            "low": np.minimum.reduceat(low_, starts),
            "close": close_[ends - 1],
            "volume": np.add.reduceat(volume_, starts),
        }
    )
    week_ends = pd.DatetimeIndex(
        periods[starts].to_timestamp(how="end").normalize(), name="week_end"
    )
    agg.index = week_ends
    available: list[date | None] = [
        calendar.last_trading_day_of_week(week_end.date()) for week_end in week_ends
    ]
    agg["available_from"] = available
    agg["available_ordinal"] = [
        int(d.toordinal()) if d is not None else -1 for d in available
    ]
    return agg


# ---------------------------------------------------------------------------
# Earnings calendar
# ---------------------------------------------------------------------------
@runtime_checkable
class EarningsCalendar(Protocol):
    def get_earnings_info(self, symbol: str, yahoo_ticker: str) -> EarningsInfo: ...


class UnknownEarningsCalendar:
    def __init__(self, source: str = "unknown") -> None:
        self.source = source

    def get_earnings_info(self, symbol: str, yahoo_ticker: str) -> EarningsInfo:
        return EarningsInfo(
            status=EARNINGS_UNKNOWN,
            dates=(),
            source=self.source,
            flags=("results_calendar_unknown",),
        )


class YFinanceEarningsCalendar:
    """Best-effort upcoming/historical earnings dates via yfinance (cached in memory)."""

    def __init__(
        self,
        *,
        ticker_factory: Callable[[str], Any] | None = None,
        cache_ttl_seconds: float = 24 * 3600.0,
        clock: Callable[[], float] = time_mod.time,
    ) -> None:
        self._ticker_factory = ticker_factory
        self._cache_ttl = max(0.0, cache_ttl_seconds)
        self._clock = clock
        self._cache: dict[str, tuple[float, EarningsInfo]] = {}

    def _ticker(self, yahoo_ticker: str) -> Any:
        if self._ticker_factory is not None:
            return self._ticker_factory(yahoo_ticker)
        if yf is None:
            raise RuntimeError("yfinance is not installed.")
        return yf.Ticker(yahoo_ticker)

    def _fetch_dates(self, ticker_obj: Any) -> list[date]:
        raw = None
        getter = getattr(ticker_obj, "get_earnings_dates", None)
        if callable(getter):
            raw = getter(limit=60)
        if raw is None or len(raw) == 0:
            return []
        idx = pd.to_datetime(raw.index, errors="coerce")
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_convert("Asia/Kolkata").tz_localize(None)
        dates = sorted({ts.date() for ts in idx if pd.notna(ts)})
        return dates

    def get_earnings_info(self, symbol: str, yahoo_ticker: str) -> EarningsInfo:
        now = self._clock()
        cached = self._cache.get(yahoo_ticker)
        if cached is not None and now - cached[0] < self._cache_ttl:
            return cached[1]
        try:
            dates = self._fetch_dates(self._ticker(yahoo_ticker))
            if not dates:
                info = EarningsInfo(
                    status=EARNINGS_UNKNOWN,
                    dates=(),
                    source="yfinance",
                    flags=("results_calendar_unknown", "results_calendar_empty"),
                )
            else:
                info = EarningsInfo(
                    status=EARNINGS_KNOWN,
                    dates=tuple(dates),
                    source="yfinance",
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Earnings calendar failed for %s: %s", yahoo_ticker, exc)
            info = EarningsInfo(
                status=EARNINGS_UNKNOWN,
                dates=(),
                source="yfinance",
                flags=("results_calendar_unknown", "results_calendar_unavailable"),
            )
        self._cache[yahoo_ticker] = (now, info)
        return info


def build_earnings_calendar(config) -> EarningsCalendar:
    if config.data.results_calendar == "yfinance":
        return YFinanceEarningsCalendar()
    return UnknownEarningsCalendar()
