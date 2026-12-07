"""Orchestrating market data service with TTL caching, DB cache hooks, and indicators."""

from __future__ import annotations

import logging
import math
import threading
import time as time_mod
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable, Optional, Protocol, Sequence, runtime_checkable

import pandas as pd

from app.core.config import Settings, get_settings
from app.market_data.catalog import (
    INDIAN_INDICES,
    get_sector,
    normalize_symbol,
    resolve_exchange,
)
from app.market_data.providers import (
    AngelOneSmartAPIProvider,
    INTRADAY_TIMEFRAMES,
    MarketDataProvider,
    MarketDataUnavailableError,
    TwelveDataProvider,
    UpstoxProvider,
    YFinanceProvider,
    get_indian_market_status,
    validate_timeframe,
)
from app.schemas.common import Exchange, FreshnessTier
from app.schemas.market import (
    CandleBar,
    CandleSeriesResponse,
    IndicatorPoint,
    MarketIndexSnapshot,
    MarketOverviewResponse,
    MarketStatusInfo,
    ProviderHealthItem,
    QuoteSnapshot,
)

logger = logging.getLogger(__name__)


@runtime_checkable
class BarCacheStore(Protocol):
    """Pluggable persistence hook for PostgreSQL/SQLite ``market_bars_cache``."""

    def get_bars(
        self,
        symbol: str,
        exchange: Exchange,
        timeframe: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]: ...

    def save_bars(
        self,
        symbol: str,
        exchange: Exchange,
        timeframe: str,
        bars: Sequence[CandleBar],
        source: str,
        freshness_tier: FreshnessTier,
    ) -> None: ...


SaveBarsCallback = Callable[
    [str, Exchange, str, Sequence[CandleBar], str, FreshnessTier], None
]
LoadBarsCallback = Callable[
    [str, Exchange, str, Optional[date], Optional[date], Optional[int]],
    list[CandleBar],
]


@dataclass(slots=True)
class _CacheEntry:
    value: object
    expires_at: float


def _coerce_exchange(exchange: Exchange | str) -> Exchange:
    if isinstance(exchange, Exchange):
        return exchange
    return Exchange(str(exchange).strip().upper())


def _coerce_date(value: Optional[date | datetime]) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def _opt_indicator_decimal(value: Any, places: str) -> Optional[Decimal]:
    if value is None or pd.isna(value):
        return None
    num = float(value)
    if not math.isfinite(num):
        return None
    return Decimal(str(num)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def compute_indicators(bars: Sequence[CandleBar]) -> list[IndicatorPoint]:
    """Compute EMA20/50/100/200, SMA20/50/200, Bollinger Bands, Wilder RSI14, and MACD."""
    if not bars:
        return []

    close = pd.Series([float(bar.close) for bar in bars], dtype="float64")
    ema20 = close.ewm(span=20, adjust=False, min_periods=20).mean()
    ema50 = close.ewm(span=50, adjust=False, min_periods=50).mean()
    ema100 = close.ewm(span=100, adjust=False, min_periods=100).mean()
    ema200 = close.ewm(span=200, adjust=False, min_periods=200).mean()

    sma20 = close.rolling(window=20, min_periods=20).mean()
    sma50 = close.rolling(window=50, min_periods=50).mean()
    sma200 = close.rolling(window=200, min_periods=200).mean()
    std20 = close.rolling(window=20, min_periods=20).std(ddof=0)
    bb_upper = sma20 + (2.0 * std20)
    bb_lower = sma20 - (2.0 * std20)

    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()

    rsi14 = pd.Series(float("nan"), index=close.index, dtype="float64")
    valid_rsi = avg_gain.notna() & avg_loss.notna()
    both_zero = valid_rsi & (avg_gain == 0.0) & (avg_loss == 0.0)
    zero_loss = valid_rsi & (avg_loss == 0.0) & (avg_gain > 0.0)
    normal_rsi = valid_rsi & (avg_loss > 0.0)
    rsi14.loc[both_zero] = 50.0
    rsi14.loc[zero_loss] = 100.0
    rs = avg_gain.loc[normal_rsi] / avg_loss.loc[normal_rsi]
    rsi14.loc[normal_rsi] = 100.0 - (100.0 / (1.0 + rs))

    ema12 = close.ewm(span=12, adjust=False, min_periods=12).mean()
    ema26 = close.ewm(span=26, adjust=False, min_periods=26).mean()
    macd_line = ema12 - ema26
    macd_signal = macd_line.ewm(span=9, adjust=False, min_periods=9).mean()
    macd_hist = macd_line - macd_signal

    points: list[IndicatorPoint] = []
    for idx, bar in enumerate(bars):
        points.append(
            IndicatorPoint(
                ts=bar.ts,
                ema20=_opt_indicator_decimal(ema20.iloc[idx], "0.01"),
                ema50=_opt_indicator_decimal(ema50.iloc[idx], "0.01"),
                ema100=_opt_indicator_decimal(ema100.iloc[idx], "0.01"),
                ema200=_opt_indicator_decimal(ema200.iloc[idx], "0.01"),
                sma20=_opt_indicator_decimal(sma20.iloc[idx], "0.01"),
                sma50=_opt_indicator_decimal(sma50.iloc[idx], "0.01"),
                sma200=_opt_indicator_decimal(sma200.iloc[idx], "0.01"),
                rsi14=_opt_indicator_decimal(rsi14.iloc[idx], "0.01"),
                macd=_opt_indicator_decimal(macd_line.iloc[idx], "0.0001"),
                macd_signal=_opt_indicator_decimal(macd_signal.iloc[idx], "0.0001"),
                macd_hist=_opt_indicator_decimal(macd_hist.iloc[idx], "0.0001"),
                bb_upper=_opt_indicator_decimal(bb_upper.iloc[idx], "0.01"),
                bb_middle=_opt_indicator_decimal(sma20.iloc[idx], "0.01"),
                bb_lower=_opt_indicator_decimal(bb_lower.iloc[idx], "0.01"),
            )
        )
    return points


class MarketDataService:
    """Coordinated multi-provider NSE/BSE market data engine with TTL + DB cache fallback."""

    def __init__(
        self,
        *,
        settings: Optional[Settings] = None,
        providers: Optional[Sequence[MarketDataProvider]] = None,
        bar_cache_store: Optional[BarCacheStore] = None,
        save_bars_hook: Optional[SaveBarsCallback] = None,
        load_bars_hook: Optional[LoadBarsCallback] = None,
        quote_ttl_seconds: float = 15.0,
        intraday_ttl_seconds: float = 60.0,
        daily_ttl_seconds: float = 900.0,
        max_cache_entries: int = 512,
    ) -> None:
        self._settings = settings or get_settings()
        if providers is not None:
            self._providers: list[MarketDataProvider] = list(providers)
        else:
            self._providers = [
                AngelOneSmartAPIProvider(
                    api_key=self._settings.angel_api_key,
                    client_code=self._settings.angel_client_code,
                    pin=self._settings.angel_pin,
                    totp_secret=self._settings.angel_totp_secret,
                ),
                UpstoxProvider(access_token=self._settings.upstox_access_token),
                TwelveDataProvider(api_key=self._settings.twelvedata_api_key),
                YFinanceProvider(),
            ]

        self._bar_cache_store = bar_cache_store
        self._save_bars_hook = save_bars_hook
        self._load_bars_hook = load_bars_hook
        self._quote_ttl_seconds = max(0.0, quote_ttl_seconds)
        self._intraday_ttl_seconds = max(0.0, intraday_ttl_seconds)
        self._daily_ttl_seconds = max(0.0, daily_ttl_seconds)
        self._max_cache_entries = max(16, max_cache_entries)

        self._cache_lock = threading.RLock()
        self._quote_cache: OrderedDict[tuple[str, str], _CacheEntry] = OrderedDict()
        self._candle_cache: OrderedDict[tuple[object, ...], _CacheEntry] = OrderedDict()
        self._overview_cache: Optional[_CacheEntry] = None

    def clear_cache(self) -> None:
        """Clear in-memory quote and candle TTL caches."""
        with self._cache_lock:
            self._quote_cache.clear()
            self._candle_cache.clear()
            self._overview_cache = None

    def _configured_providers(self) -> list[MarketDataProvider]:
        return [provider for provider in self._providers if provider.is_configured()]

    def get_provider_statuses(self) -> list[ProviderHealthItem]:
        """Return configured vs unconfigured status for all registered providers."""
        return [
            ProviderHealthItem(
                provider_id=provider.provider_id,
                label=provider.label,
                tier=provider.freshness_tier,
                configured=provider.is_configured(),
                cost_label=provider.cost_label,
                notes=provider.status_notes(),
            )
            for provider in self._providers
        ]

    def get_available_provider_ids(self) -> list[str]:
        """Return ordered provider IDs that are currently configured."""
        return [provider.provider_id for provider in self._configured_providers()]

    def get_active_quote_provider_name(self) -> str:
        """Return highest-priority configured provider ID."""
        configured = self._configured_providers()
        if configured:
            return configured[0].provider_id
        return self._providers[0].provider_id if self._providers else "NONE"

    def _put_cache(
        self,
        store: OrderedDict[Any, _CacheEntry],
        key: Any,
        value: object,
        ttl_seconds: float,
    ) -> None:
        with self._cache_lock:
            store[key] = _CacheEntry(
                value=value,
                expires_at=time_mod.monotonic() + ttl_seconds,
            )
            store.move_to_end(key)
            while len(store) > self._max_cache_entries:
                store.popitem(last=False)

    def _get_cache(
        self,
        store: OrderedDict[Any, _CacheEntry],
        key: Any,
        *,
        allow_stale: bool = False,
    ) -> Optional[object]:
        now = time_mod.monotonic()
        with self._cache_lock:
            entry = store.get(key)
            if entry is None:
                return None
            if allow_stale or now <= entry.expires_at:
                store.move_to_end(key)
                return entry.value
            return None

    def _persist_bars_to_db(
        self,
        clean_symbol: str,
        effective_exchange: Exchange,
        timeframe: str,
        bars: Sequence[CandleBar],
        source: str,
        freshness_tier: FreshnessTier,
    ) -> None:
        if not bars:
            return
        if self._bar_cache_store is not None:
            try:
                self._bar_cache_store.save_bars(
                    clean_symbol,
                    effective_exchange,
                    timeframe,
                    bars,
                    source,
                    freshness_tier,
                )
            except Exception as exc:
                logger.warning(
                    "Failed writing %s %s bars to bar_cache_store: %s",
                    clean_symbol,
                    timeframe,
                    exc,
                )
        if self._save_bars_hook is not None:
            try:
                self._save_bars_hook(
                    clean_symbol,
                    effective_exchange,
                    timeframe,
                    bars,
                    source,
                    freshness_tier,
                )
            except Exception as exc:
                logger.warning(
                    "Failed writing %s %s bars via save_bars_hook: %s",
                    clean_symbol,
                    timeframe,
                    exc,
                )

    def _load_bars_from_db(
        self,
        clean_symbol: str,
        effective_exchange: Exchange,
        timeframe: str,
        start_date: Optional[date],
        end_date: Optional[date],
        limit: Optional[int],
    ) -> list[CandleBar]:
        if self._bar_cache_store is not None:
            try:
                bars = self._bar_cache_store.get_bars(
                    clean_symbol,
                    effective_exchange,
                    timeframe,
                    start_date,
                    end_date,
                    limit,
                )
                if bars:
                    return list(bars)
            except Exception as exc:
                logger.warning(
                    "Failed reading %s %s bars from bar_cache_store: %s",
                    clean_symbol,
                    timeframe,
                    exc,
                )
        if self._load_bars_hook is not None:
            try:
                bars = self._load_bars_hook(
                    clean_symbol,
                    effective_exchange,
                    timeframe,
                    start_date,
                    end_date,
                    limit,
                )
                if bars:
                    return list(bars)
            except Exception as exc:
                logger.warning(
                    "Failed reading %s %s bars via load_bars_hook: %s",
                    clean_symbol,
                    timeframe,
                    exc,
                )
        return []

    @staticmethod
    def _resolve_provider_candles_freshness(
        provider: MarketDataProvider,
        timeframe: str,
        end_date: Optional[date],
    ) -> FreshnessTier:
        resolver = getattr(provider, "resolve_candles_freshness", None)
        if callable(resolver):
            return resolver(timeframe, end_date)
        return provider.freshness_tier

    def get_quote(
        self,
        symbol: str,
        exchange: Exchange | str = Exchange.NSE,
    ) -> QuoteSnapshot:
        """Fetch latest quote in strict provider priority order with 15s TTL + cache fallback."""
        exch_arg = _coerce_exchange(exchange)
        clean_symbol, _, company_name = normalize_symbol(symbol, exch_arg)
        effective_exchange = resolve_exchange(symbol, exch_arg)
        cache_key = (clean_symbol, effective_exchange.value)

        fresh_cached = self._get_cache(self._quote_cache, cache_key, allow_stale=False)
        if isinstance(fresh_cached, QuoteSnapshot):
            return fresh_cached.model_copy(update={"cached": True})

        errors: list[str] = []
        for provider in self._configured_providers():
            try:
                quote = provider.get_quote(clean_symbol, effective_exchange)
                self._put_cache(
                    self._quote_cache,
                    cache_key,
                    quote,
                    self._quote_ttl_seconds,
                )
                return quote
            except MarketDataUnavailableError as exc:
                errors.append(f"{provider.provider_id}: {exc}")
            except Exception as exc:
                logger.warning(
                    "Unexpected quote error from %s for %s: %s",
                    provider.provider_id,
                    clean_symbol,
                    exc,
                )
                errors.append(f"{provider.provider_id}: {exc}")

        stale_cached = self._get_cache(self._quote_cache, cache_key, allow_stale=True)
        if isinstance(stale_cached, QuoteSnapshot):
            return stale_cached.model_copy(update={"source": "CACHE", "cached": True})

        cached_bars = self._load_bars_from_db(
            clean_symbol, effective_exchange, "1d", None, None, 2
        )
        fallback_tier = FreshnessTier.EOD_HISTORICAL
        if not cached_bars:
            cached_bars = self._load_bars_from_db(
                clean_symbol, effective_exchange, "15m", None, None, 2
            )
            fallback_tier = FreshnessTier.DELAYED
        if cached_bars:
            last_bar = cached_bars[-1]
            prev_close = cached_bars[-2].close if len(cached_bars) >= 2 else last_bar.open
            change = (last_bar.close - prev_close).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            change_pct = (
                ((change / prev_close) * Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if prev_close > Decimal("0")
                else Decimal("0.00")
            )
            return QuoteSnapshot(
                symbol=clean_symbol,
                exchange=effective_exchange,
                company_name=company_name,
                sector=get_sector(clean_symbol),
                last_price=last_bar.close,
                prev_close=prev_close,
                change=change,
                change_pct=change_pct,
                day_open=last_bar.open,
                day_high=last_bar.high,
                day_low=last_bar.low,
                volume=last_bar.volume,
                source="CACHE",
                freshness_tier=fallback_tier,
                quote_ts=last_bar.ts,
                cached=True,
            )

        detail = "; ".join(errors) if errors else "No providers configured."
        raise MarketDataUnavailableError(
            f"Unable to fetch quote for {clean_symbol} ({effective_exchange.value}): {detail}",
            symbol=clean_symbol,
        )

    def _fetch_bars_with_fallback(
        self,
        clean_symbol: str,
        effective_exchange: Exchange,
        tf: str,
        start_d: Optional[date],
        end_d: Optional[date],
        effective_limit: Optional[int],
    ) -> tuple[list[CandleBar], str, FreshnessTier]:
        ttl = (
            self._intraday_ttl_seconds
            if tf in INTRADAY_TIMEFRAMES
            else self._daily_ttl_seconds
        )
        cache_key = (
            clean_symbol,
            effective_exchange.value,
            tf,
            start_d.isoformat() if start_d else None,
            end_d.isoformat() if end_d else None,
            effective_limit,
        )

        fresh = self._get_cache(self._candle_cache, cache_key, allow_stale=False)
        if isinstance(fresh, tuple) and len(fresh) == 3:
            bars, source, tier = fresh
            return list(bars), str(source), tier

        errors: list[str] = []
        for provider in self._configured_providers():
            try:
                bars = provider.get_candles(
                    clean_symbol,
                    effective_exchange,
                    timeframe=tf,
                    start_date=start_d,
                    end_date=end_d,
                    limit=effective_limit,
                )
                if not bars:
                    raise MarketDataUnavailableError(
                        "Empty bars returned.",
                        symbol=clean_symbol,
                        provider=provider.provider_id,
                    )
                tier = self._resolve_provider_candles_freshness(provider, tf, end_d)
                self._put_cache(self._candle_cache, cache_key, (bars, provider.provider_id, tier), ttl)
                self._persist_bars_to_db(
                    clean_symbol,
                    effective_exchange,
                    tf,
                    bars,
                    provider.provider_id,
                    tier,
                )
                return bars, provider.provider_id, tier
            except MarketDataUnavailableError as exc:
                errors.append(f"{provider.provider_id}: {exc}")
            except Exception as exc:
                logger.warning(
                    "Unexpected candle error from %s for %s (%s): %s",
                    provider.provider_id,
                    clean_symbol,
                    tf,
                    exc,
                )
                errors.append(f"{provider.provider_id}: {exc}")

        db_bars = self._load_bars_from_db(
            clean_symbol, effective_exchange, tf, start_d, end_d, effective_limit
        )
        if db_bars:
            if effective_limit is not None and effective_limit > 0 and len(db_bars) > effective_limit:
                db_bars = db_bars[-effective_limit:]
            db_tier = (
                FreshnessTier.DELAYED
                if tf in INTRADAY_TIMEFRAMES
                else FreshnessTier.EOD_HISTORICAL
            )
            return db_bars, "CACHE", db_tier

        stale = self._get_cache(self._candle_cache, cache_key, allow_stale=True)
        if isinstance(stale, tuple) and len(stale) == 3:
            bars, _, _ = stale
            stale_tier = (
                FreshnessTier.DELAYED
                if tf in INTRADAY_TIMEFRAMES
                else FreshnessTier.EOD_HISTORICAL
            )
            return list(bars), "CACHE", stale_tier

        detail = "; ".join(errors) if errors else "No providers configured."
        raise MarketDataUnavailableError(
            f"Unable to fetch {tf} candles for {clean_symbol} ({effective_exchange.value}): {detail}",
            symbol=clean_symbol,
        )

    @staticmethod
    def _prepare_candle_query(
        symbol: str,
        exchange: Exchange | str,
        timeframe: str,
        start_date: Optional[date | datetime],
        end_date: Optional[date | datetime],
        limit: Optional[int],
    ) -> tuple[str, Exchange, str, Optional[date], Optional[date], Optional[int]]:
        exch_arg = _coerce_exchange(exchange)
        clean_symbol, _, _ = normalize_symbol(symbol, exch_arg)
        effective_exchange = resolve_exchange(symbol, exch_arg)
        tf = validate_timeframe(timeframe)
        start_d = _coerce_date(start_date)
        end_d = _coerce_date(end_date)
        if start_d is not None and end_d is not None and start_d > end_d:
            raise ValueError("start_date must be less than or equal to end_date.")
        if limit is not None and limit <= 0:
            raise ValueError("bars/limit must be greater than zero.")
        return clean_symbol, effective_exchange, tf, start_d, end_d, limit

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange | str = Exchange.NSE,
        timeframe: str = "1d",
        bars: int = 120,
        start_date: Optional[date | datetime] = None,
        end_date: Optional[date | datetime] = None,
        limit: Optional[int] = None,
    ) -> CandleSeriesResponse:
        """Fetch OHLCV candles plus EMA20, EMA50, RSI14, and MACD(12,26,9) indicators."""
        effective_limit = limit if limit is not None else bars
        clean_symbol, effective_exchange, tf, start_d, end_d, valid_limit = (
            self._prepare_candle_query(
                symbol, exchange, timeframe, start_date, end_date, effective_limit
            )
        )
        candle_bars, source, tier = self._fetch_bars_with_fallback(
            clean_symbol,
            effective_exchange,
            tf,
            start_d,
            end_d,
            valid_limit,
        )
        indicators = compute_indicators(candle_bars)
        mkt_status = get_indian_market_status()
        last_ts = candle_bars[-1].ts if candle_bars else datetime.now(timezone.utc)
        return CandleSeriesResponse(
            symbol=clean_symbol,
            exchange=effective_exchange,
            timeframe=tf,
            source=source,
            freshness_tier=tier,
            market_status=str(mkt_status["status"]),
            last_updated=last_ts,
            bars=candle_bars,
            indicators=indicators,
        )

    def get_market_status(self, exchange: Exchange = Exchange.NSE) -> MarketStatusInfo:
        """Return current IST market session status."""
        st = get_indian_market_status()
        return MarketStatusInfo(
            exchange=exchange,
            status=str(st["status"]),
            is_open=bool(st["is_open"]),
            reason=str(st["reason"]),
            ist_time=st["ist_time"],
            session_window=str(st["session_window"]),
        )

    def get_quotes_batch(
        self,
        items: Sequence[tuple[str, Exchange | str]],
    ) -> dict[tuple[str, str], QuoteSnapshot]:
        """Fetch quotes for multiple symbols using cache + batching + concurrent fallback."""
        results: dict[tuple[str, str], QuoteSnapshot] = {}
        missing: list[tuple[str, Exchange]] = []
        seen_keys: set[tuple[str, str]] = set()

        for raw_sym, raw_exch in items:
            try:
                exch_arg = _coerce_exchange(raw_exch)
                clean_sym, _, _ = normalize_symbol(raw_sym, exch_arg)
                eff_exch = resolve_exchange(raw_sym, exch_arg)
            except ValueError:
                continue
            key = (clean_sym, eff_exch.value)
            if key in seen_keys:
                continue
            seen_keys.add(key)

            cached = self._get_cache(self._quote_cache, key, allow_stale=False)
            if isinstance(cached, QuoteSnapshot):
                results[key] = cached.model_copy(update={"cached": True})
            else:
                missing.append((clean_sym, eff_exch))

        if not missing:
            return results

        # Try provider-level batch download when YFinance is the active primary provider
        configured = self._configured_providers()
        if configured and isinstance(configured[0], YFinanceProvider) and len(missing) > 1:
            try:
                batch_quotes = configured[0].get_quotes_batch(missing)
                for key, quote in batch_quotes.items():
                    self._put_cache(self._quote_cache, key, quote, self._quote_ttl_seconds)
                    results[key] = quote
                missing = [(sym, exch) for sym, exch in missing if (sym, exch.value) not in results]
            except Exception:
                pass

        if missing:
            max_workers = min(6, len(missing))
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futures = {
                    pool.submit(self.get_quote, sym, exch): (sym, exch.value)
                    for sym, exch in missing
                }
                for fut in as_completed(futures):
                    key = futures[fut]
                    try:
                        results[key] = fut.result()
                    except Exception as exc:
                        logger.debug("Batch quote skipped %s: %s", key, exc)

        return results

    def get_market_overview(self) -> MarketOverviewResponse:
        """Return Indian benchmark indices and top liquid movers with honest availability."""
        now_mono = time_mod.monotonic()
        with self._cache_lock:
            if (
                self._overview_cache is not None
                and now_mono <= self._overview_cache.expires_at
                and isinstance(self._overview_cache.value, MarketOverviewResponse)
            ):
                return self._overview_cache.value

        status_info = self.get_market_status(Exchange.NSE)
        mover_symbols: tuple[str, ...] = (
            "RELIANCE",
            "HDFCBANK",
            "ICICIBANK",
            "INFY",
            "TCS",
            "SBIN",
            "TATAMOTORS",
            "ITC",
            "BHARTIARTL",
            "LT",
            "BAJFINANCE",
            "SUNPHARMA",
        )
        batch_targets: list[tuple[str, Exchange]] = [
            (idx.symbol, idx.exchange) for idx in INDIAN_INDICES
        ] + [(sym, Exchange.NSE) for sym in mover_symbols]

        quotes_map = self.get_quotes_batch(batch_targets)

        indices: list[MarketIndexSnapshot] = []
        for idx in INDIAN_INDICES:
            q = quotes_map.get((idx.symbol, idx.exchange.value))
            if q is not None:
                indices.append(
                    MarketIndexSnapshot(
                        symbol=idx.symbol,
                        name=idx.name,
                        exchange=idx.exchange,
                        last_price=q.last_price,
                        prev_close=q.prev_close,
                        change=q.change,
                        change_pct=q.change_pct,
                        source=q.source,
                        freshness_tier=q.freshness_tier,
                        quote_ts=q.quote_ts,
                        available=True,
                    )
                )
            else:
                indices.append(
                    MarketIndexSnapshot(
                        symbol=idx.symbol,
                        name=idx.name,
                        exchange=idx.exchange,
                        available=False,
                        error="Quote unavailable from free provider right now.",
                    )
                )

        movers: list[QuoteSnapshot] = [
            quotes_map[(sym, Exchange.NSE.value)]
            for sym in mover_symbols
            if (sym, Exchange.NSE.value) in quotes_map
        ]

        resp = MarketOverviewResponse(
            market_status=status_info,
            indices=indices,
            movers=movers,
            generated_at=datetime.now(timezone.utc),
        )
        with self._cache_lock:
            self._overview_cache = _CacheEntry(
                value=resp,
                expires_at=now_mono + max(15.0, self._quote_ttl_seconds),
            )
        return resp

    def get_historical_bars(
        self,
        symbol: str,
        exchange: Exchange | str = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date | datetime] = None,
        end_date: Optional[date | datetime] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        """Fetch validated historical OHLCV bars for backtesting, scanning, and order replay."""
        clean_symbol, effective_exchange, tf, start_d, end_d, valid_limit = (
            self._prepare_candle_query(
                symbol, exchange, timeframe, start_date, end_date, limit
            )
        )
        candle_bars, _, _ = self._fetch_bars_with_fallback(
            clean_symbol,
            effective_exchange,
            tf,
            start_d,
            end_d,
            valid_limit,
        )
        return candle_bars
