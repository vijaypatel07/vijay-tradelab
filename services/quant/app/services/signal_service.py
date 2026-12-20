"""Deterministic swing/positional signal service for the live API.

The pure ``signals`` package evaluates price/volume/relative-strength rules and
the separate ``context`` package can only keep or lower the core status. This
module handles app-layer concerns: symbol/exchange resolution, adjusted-price
loading, universe snapshot/regime assembly, response caching, forward-log
persistence and structured request logging.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional

import pandas as pd

from app.core.config import Settings, get_settings
from app.db.repository import TradingRepository
from app.market_data.catalog import (
    INDIAN_INDICES,
    NSE_STOCK_CATALOG,
    get_catalog_entry,
    normalize_symbol,
    resolve_exchange,
)
from app.market_data.equity_master import get_equity_master
from app.market_data.providers import MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.schemas.common import Exchange
from app.schemas.signal import (
    BacktestHeadline,
    BacktestPeriod,
    SignedBacktestStats,
    SignalChecklistItem,
    SignalContext,
    SignalRegime,
    SignalResponse,
    SignalTradePlan,
)
from context.forward_log import build_forward_record
from context.models import ContextApplication, EuphoriaInputs
from context.service import ContextService
from signals.calendar import ExchangeCalendar, load_exchange_calendar
from signals.config import (
    ConfigError,
    SignalConfig,
    load_config,
    resolve_cache_path,
    resolve_precompute_snapshot_path,
    resolve_reports_dir,
    resolve_universe_path,
)
from signals.data import (
    BarCache,
    CachedMarketData,
    DataUnavailableError,
    EarningsCalendar,
    MarketDataProvider,
    YFinanceProvider,
    build_earnings_calendar,
)
from signals.engine import evaluate_latest
from signals.indicators import ema, wilder_atr, wilder_rsi
from signals.logging import get_logger, log_event
from signals.models import CoreSignal, EarningsInfo, EvaluationContext
from signals.prepared import PreparedSymbol, prepare_symbol
from signals.regime import evaluate_regime
from signals.universe import (
    load_snapshot,
    load_universe_csv,
    snapshot_is_fresh,
)

logger = get_logger("service")

_INDEX_SYMBOLS = frozenset(idx.symbol.upper() for idx in INDIAN_INDICES) | frozenset(
    {"NIFTY", "NIFTY50", "NIFTY 50", "BANKNIFTY", "SENSEX", "NIFTY_FIN_SERVICE"}
)
_VALID_MODES = frozenset({"swing", "positional"})
_WARMUP_PAD_DAYS = 10


class SignalServiceError(Exception):
    """Typed application error surfaced by the API layer."""

    def __init__(self, code: str, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail
        self.status_code = status_code


class IndexNotSupportedError(SignalServiceError):
    def __init__(self, symbol: str) -> None:
        super().__init__(
            "INDEX_NOT_SUPPORTED",
            f"Signals are available for individual NSE/BSE equities only; '{symbol}' is an index.",
            status_code=400,
        )


class InvalidSymbolError(SignalServiceError):
    def __init__(self, symbol: str) -> None:
        super().__init__(
            "SYMBOL_NOT_FOUND",
            f"Symbol '{symbol}' was not found on NSE/BSE.",
            status_code=400,
        )


@dataclass(frozen=True)
class SignalEvaluation:
    """Internal evaluation bundle used by the route and the forward-log CLI."""

    response: SignalResponse
    core_signal: CoreSignal
    application: ContextApplication
    context_payload: dict[str, Any]
    snapshot_date: date
    cache_hit: bool = False


@dataclass(frozen=True)
class _ResolvedSymbol:
    symbol: str
    exchange: Exchange
    ticker: str
    company_name: str
    bse_only: bool


class SignalService:
    """Live deterministic signal evaluator with injectable providers for offline tests."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        *,
        config: Optional[SignalConfig] = None,
        repo: Optional[TradingRepository] = None,
        market_service: Optional[MarketDataService] = None,
        data_provider: Optional[MarketDataProvider] = None,
        cache: Optional[BarCache] = None,
        context_service: Optional[ContextService] = None,
        earnings_calendar: Optional[EarningsCalendar] = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        calendar_for: Optional[Callable[[str], ExchangeCalendar]] = None,
        snapshot_path: Optional[Path] = None,
        reports_dir: Optional[Path] = None,
        known_nse_symbols: Optional[set[str]] = None,
        persist_forward_log: bool = True,
    ) -> None:
        self._settings = settings or get_settings()
        try:
            self._config = config or load_config()
        except ConfigError:
            raise
        self._repo = repo
        self._market_service = market_service
        self._now_fn = now_fn
        self._calendar_for = calendar_for
        self._snapshot_path = snapshot_path
        self._reports_dir = reports_dir
        self._known_nse_symbols = (
            {s.strip().upper() for s in known_nse_symbols}
            if known_nse_symbols is not None
            else None
        )
        self._symbol_set_lock = threading.RLock()
        self._cached_universe_symbols: Optional[set[str]] = None
        self._master_symbols: Optional[set[str]] = None
        self._persist_forward_log = bool(persist_forward_log and repo is not None)

        if data_provider is not None or cache is not None:
            effective_cache = cache or BarCache(None)
            effective_provider = data_provider or YFinanceProvider()
            self._market_data = CachedMarketData(effective_provider, effective_cache)
        else:
            self._market_data = CachedMarketData(
                YFinanceProvider(), BarCache(resolve_cache_path(self._config))
            )
        self._earnings = earnings_calendar or build_earnings_calendar(self._config)
        self._context = context_service or ContextService(
            self._config,
            gemini_api_key=self._settings.gemini_api_key,
            reddit_client_id=getattr(self._settings, "reddit_client_id", ""),
            reddit_client_secret=getattr(self._settings, "reddit_client_secret", ""),
            reddit_user_agent=getattr(self._settings, "reddit_user_agent", ""),
            now_fn=now_fn,
        )

        self._response_lock = threading.RLock()
        self._response_cache: dict[
            tuple[str, str, str, date], tuple[float, SignalEvaluation]
        ] = {}
        self._backtest_cache: dict[
            tuple[str, float], Optional[SignedBacktestStats]
        ] = {}

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------
    def evaluate(
        self,
        symbol: str,
        mode: str = "swing",
        exchange: Optional[Exchange | str] = None,
        *,
        refresh: bool = False,
    ) -> SignalEvaluation:
        started = time.perf_counter()
        cache_hit = False
        resolved: Optional[_ResolvedSymbol] = None
        try:
            requested_exchange = self._coerce_exchange(exchange)
            resolved = self._resolve_symbol(symbol, requested_exchange)
            if mode not in _VALID_MODES:
                raise SignalServiceError(
                    "INVALID_MODE",
                    f"Unsupported mode '{mode}'. Use 'swing' or 'positional'.",
                    status_code=422,
                )
            now = self._now_fn()
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
            calendar = self._calendar(resolved.exchange.value)
            session = calendar.last_completed_session(now)

            cache_key = (
                resolved.symbol,
                resolved.exchange.value,
                mode,
                session,
            )
            evaluation = None if refresh else self._cache_get(cache_key)
            if evaluation is not None:
                cache_hit = True
            else:
                evaluation = self._evaluate_fresh(
                    resolved,
                    mode,
                    session=session,
                    calendar=calendar,
                    now=now,
                    refresh=refresh,
                    cache_key=cache_key,
                )
                self._cache_put(cache_key, evaluation)
                if self._persist_forward_log:
                    self._persist(evaluation)
            log_event(
                logger,
                "signal request complete",
                symbol=resolved.symbol,
                exchange=resolved.exchange.value,
                mode=mode,
                status=evaluation.response.status,
                core_status=evaluation.core_signal.status,
                confidence=evaluation.response.confidence,
                flags=list(evaluation.response.flags),
                cache_hit=cache_hit,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            return evaluation
        except SignalServiceError as exc:
            log_event(
                logger,
                "signal request rejected",
                symbol=(resolved.symbol if resolved else str(symbol)),
                mode=mode,
                error_code=exc.code,
                status="ERROR",
                cache_hit=cache_hit,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            raise
        except MarketDataUnavailableError as exc:
            log_event(
                logger,
                "signal market data unavailable",
                symbol=(resolved.symbol if resolved else str(symbol)),
                mode=mode,
                status="ERROR",
                error_code="MARKET_DATA_UNAVAILABLE",
                cache_hit=cache_hit,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            raise
        except DataUnavailableError as exc:
            log_event(
                logger,
                "signal market data unavailable",
                symbol=(resolved.symbol if resolved else str(symbol)),
                mode=mode,
                status="ERROR",
                error_code="MARKET_DATA_UNAVAILABLE",
                cache_hit=cache_hit,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            raise MarketDataUnavailableError(str(exc)) from exc
        except Exception:  # noqa: BLE001
            log_event(
                logger,
                "signal request failed",
                symbol=(resolved.symbol if resolved else str(symbol)),
                mode=mode,
                status="ERROR",
                cache_hit=cache_hit,
                duration_ms=round((time.perf_counter() - started) * 1000.0, 2),
            )
            raise

    # ------------------------------------------------------------------
    # Response cache
    # ------------------------------------------------------------------
    def clear_caches(self) -> None:
        with self._response_lock:
            self._response_cache.clear()
            self._backtest_cache.clear()
        self._context.clear_cache()

    def invalidate_symbol_cache(self, symbol: str, mode: str = "swing", exchange: str = "NSE") -> None:
        """Invalidate one symbol's response cache entries."""
        upper = symbol.strip().upper()
        with self._response_lock:
            for key in list(self._response_cache.keys()):
                if key[0] == upper and key[2] == mode:
                    self._response_cache.pop(key, None)

    def _cache_get(
        self, key: tuple[str, str, str, date]
    ) -> Optional[SignalEvaluation]:
        now = time.monotonic()
        with self._response_lock:
            entry = self._response_cache.get(key)
            if entry is None:
                return None
            expires, evaluation = entry
            if now > expires:
                self._response_cache.pop(key, None)
                return None
            return replace(evaluation, cache_hit=True)

    def _cache_put(
        self, key: tuple[str, str, str, date], evaluation: SignalEvaluation
    ) -> None:
        ttl = float(self._config.context.response_cache_ttl_seconds)
        with self._response_lock:
            self._response_cache[key] = (
                time.monotonic() + ttl,
                replace(evaluation, cache_hit=False),
            )

    # ------------------------------------------------------------------
    # Symbol resolution
    # ------------------------------------------------------------------
    def _coerce_exchange(self, exchange: Optional[Exchange | str]) -> Optional[Exchange]:
        if exchange is None:
            return None
        if isinstance(exchange, Exchange):
            return exchange
        raw = str(exchange).strip().upper()
        if raw in {"NSE", "NS"}:
            return Exchange.NSE
        if raw in {"BSE", "BO"}:
            return Exchange.BSE
        raise SignalServiceError(
            "INVALID_EXCHANGE", f"Unsupported exchange '{exchange}'. Use NSE or BSE.", 422
        )

    def _is_known_nse(self, symbol: str) -> bool:
        check = symbol.strip().upper()
        if not check:
            return False
        if self._known_nse_symbols is not None:
            return check in self._known_nse_symbols
        if check in NSE_STOCK_CATALOG:
            return True
        if check in self._universe_symbols():
            return True
        with self._symbol_set_lock:
            if self._master_symbols is None:
                try:
                    self._master_symbols = {
                        e.symbol.upper() for e in get_equity_master()
                    }
                except Exception:  # noqa: BLE001 - bundled master should exist
                    self._master_symbols = set()
            return check in self._master_symbols

    def _universe_symbols(self) -> set[str]:
        with self._symbol_set_lock:
            if self._cached_universe_symbols is not None:
                return set(self._cached_universe_symbols)
            symbols: set[str] = set()
            try:
                snapshot = self._load_snapshot()
                if snapshot:
                    raw = snapshot.get("universe_symbols")
                    if isinstance(raw, list):
                        symbols.update(
                            str(s).strip().upper() for s in raw if str(s).strip()
                        )
                    for key in ("swing_rs_pct", "positional_rs_pct", "excess_6m"):
                        block = snapshot.get(key)
                        if isinstance(block, dict):
                            symbols.update(
                                str(k).strip().upper() for k in block
                            )
            except Exception:  # noqa: BLE001
                pass
            if not symbols:
                try:
                    df = load_universe_csv(resolve_universe_path(self._config))
                    symbols.update(df["symbol"].astype(str).str.upper().tolist())
                except Exception:  # noqa: BLE001 - fallback handled by flags
                    pass
            self._cached_universe_symbols = symbols
            return set(symbols)

    def _resolve_symbol(
        self, raw_symbol: str, requested_exchange: Optional[Exchange]
    ) -> _ResolvedSymbol:
        raw = str(raw_symbol or "").strip()
        if not raw:
            raise InvalidSymbolError(raw)
        try:
            clean_symbol, _yahoo, catalog_name = normalize_symbol(
                raw, requested_exchange or Exchange.NSE
            )
            hinted_exchange = resolve_exchange(raw, requested_exchange or Exchange.NSE)
        except ValueError as exc:
            raise InvalidSymbolError(raw) from exc
        upper_clean = clean_symbol.upper()
        if upper_clean.startswith("^") or upper_clean in _INDEX_SYMBOLS:
            raise IndexNotSupportedError(clean_symbol)
        if (
            not upper_clean
            or not upper_clean.replace("-", "").replace("&", "").isalnum()
        ):
            raise InvalidSymbolError(clean_symbol)

        if hinted_exchange == Exchange.BSE:
            if self._is_known_nse(upper_clean):
                # Dual-listed BSE request canonicalizes to the NSE listing.
                effective_exchange = Exchange.NSE
                bse_only = False
            else:
                effective_exchange = Exchange.BSE
                bse_only = True
        else:
            if not self._is_known_nse(upper_clean):
                raise InvalidSymbolError(clean_symbol)
            effective_exchange = Exchange.NSE
            bse_only = False

        ticker = (
            f"{upper_clean}.BO"
            if effective_exchange == Exchange.BSE
            else f"{upper_clean}.NS"
        )
        company_name = self._company_name(upper_clean, catalog_name)
        return _ResolvedSymbol(
            symbol=upper_clean,
            exchange=effective_exchange,
            ticker=ticker,
            company_name=company_name,
            bse_only=bse_only,
        )

    def _company_name(self, clean_symbol: str, catalog_name: str) -> str:
        if catalog_name and catalog_name != clean_symbol:
            return catalog_name
        entry = get_catalog_entry(clean_symbol)
        if entry is not None and entry.company_name:
            return entry.company_name
        try:
            for item in get_equity_master():
                if item.symbol.upper() == clean_symbol and item.company_name:
                    return item.company_name
        except Exception:  # noqa: BLE001
            pass
        return clean_symbol

    # ------------------------------------------------------------------
    # Fresh evaluation
    # ------------------------------------------------------------------
    def _calendar(self, exchange: str) -> ExchangeCalendar:
        if self._calendar_for is not None:
            return self._calendar_for(exchange)
        return load_exchange_calendar(self._config, exchange)

    def _evaluate_fresh(
        self,
        resolved: _ResolvedSymbol,
        mode: str,
        *,
        session: date,
        calendar: ExchangeCalendar,
        now: datetime,
        refresh: bool,
        cache_key: tuple[str, str, str, date],
    ) -> SignalEvaluation:
        warmup_days = (
            int(math.ceil(float(self._config.general.warmup_years) * 365.25))
            + _WARMUP_PAD_DAYS
        )
        fetch_start = session - timedelta(days=warmup_days)

        stock_frame = self._load_frame(
            resolved.ticker,
            fetch_start,
            session,
            refresh=refresh,
            label=resolved.symbol,
        )
        stock_frame = stock_frame[stock_frame.index <= pd.Timestamp(session)]
        if stock_frame.empty:
            raise DataUnavailableError(
                f"No completed daily bars available for {resolved.symbol}.",
                ticker=resolved.ticker,
            )
        as_of_session = pd.Timestamp(stock_frame.index[-1]).date()

        nifty_frame = self._load_frame(
            "^NSEI",
            fetch_start,
            session,
            refresh=refresh,
            label="^NSEI",
        )
        nifty_frame = nifty_frame[nifty_frame.index <= pd.Timestamp(as_of_session)]
        nifty_close = (
            nifty_frame["close"].astype(float)
            if not nifty_frame.empty
            else pd.Series(dtype=float)
        )

        prep = prepare_symbol(
            resolved.symbol, stock_frame, mode, self._config, calendar
        )
        if len(prep.d.close) == 0:
            raise DataUnavailableError(
                f"No completed daily bars available for {resolved.symbol}.",
                ticker=resolved.ticker,
            )
        # Use the prepared frame's actual completed session (holiday placeholders filtered).
        as_of_session = pd.Timestamp(prep.d.dates[-1]).date()

        context_inputs = self._build_evaluation_context(
            resolved=resolved,
            prep=prep,
            stock_frame=stock_frame,
            nifty_close=nifty_close,
            as_of_session=as_of_session,
            calendar=calendar,
        )
        core = evaluate_latest(prep, context_inputs, self._config)

        snapshot = self._context.build_snapshot(
            resolved.symbol,
            resolved.exchange.value,
            resolved.company_name,
            completed_session=as_of_session,
            refresh=refresh,
        )
        euphoria = self._euphoria_inputs(prep, as_of_session)
        application = self._context.apply(core, snapshot, euphoria=euphoria)
        context_payload = self._context.payload(
            snapshot, application, euphoria=euphoria
        )
        final_signal = application.signal

        quote = self._quote_lookup(resolved)
        company_name = self._resolve_company_name(resolved, quote)
        flags = list(final_signal.flags)
        quote_price = self._quote_price(quote)
        reference_close = float(final_signal.last_close)
        if quote_price is not None and reference_close > 0:
            diff_pct = abs(quote_price - reference_close) / reference_close * 100.0
            if diff_pct > float(self._config.context.price_mismatch_tolerance_pct):
                flags.append("price_scale_mismatch")
        flags = list(dict.fromkeys(flags))

        response = self._build_response(
            resolved=resolved,
            company_name=company_name,
            mode=mode,
            final_signal=final_signal,
            context_payload=context_payload,
            flags=flags,
            prep=prep,
            as_of_session=as_of_session,
        )
        return SignalEvaluation(
            response=response,
            core_signal=core,
            application=application,
            context_payload=context_payload,
            snapshot_date=as_of_session,
            cache_hit=False,
        )

    def _load_frame(
        self,
        ticker: str,
        start: date,
        end: date,
        *,
        refresh: bool,
        label: str,
    ) -> pd.DataFrame:
        try:
            return self._market_data.get_daily(
                ticker, start, end, refresh=refresh
            )
        except DataUnavailableError as exc:
            raise DataUnavailableError(
                f"Adjusted daily history unavailable for {label}: {exc}",
                ticker=ticker,
            ) from exc
        except Exception as exc:  # noqa: BLE001 - provider/network failures
            raise DataUnavailableError(
                f"Adjusted daily history unavailable for {label}: {exc}",
                ticker=ticker,
            ) from exc

    # ------------------------------------------------------------------
    # Context assembly for the pure engine
    # ------------------------------------------------------------------
    def _load_snapshot(self) -> Optional[dict[str, Any]]:
        path = self._snapshot_path or resolve_precompute_snapshot_path(self._config)
        try:
            file_snapshot = load_snapshot(path)
        except Exception:  # noqa: BLE001
            file_snapshot = None
        db_snapshot: Optional[dict[str, Any]] = None
        if self._repo is not None:
            try:
                getter = getattr(self._repo, "get_latest_universe_snapshot", None)
                if callable(getter):
                    candidate = getter()
                    if isinstance(candidate, dict):
                        db_snapshot = candidate
            except Exception:  # noqa: BLE001 - DB snapshot is a best-effort fallback
                db_snapshot = None
        if file_snapshot and db_snapshot:
            try:
                file_date = date.fromisoformat(str(file_snapshot.get("as_of_session") or ""))
            except ValueError:
                file_date = date.min
            try:
                db_date = date.fromisoformat(str(db_snapshot.get("as_of_session") or ""))
            except ValueError:
                db_date = date.min
            return db_snapshot if db_date > file_date else file_snapshot
        return db_snapshot or file_snapshot

    def _fallback_excess(
        self,
        stock_frame: pd.DataFrame,
        nifty_close: pd.Series,
        as_of_session: date,
    ) -> Optional[float]:
        lookback = int(self._config.swing.fallback_rs_lookback)
        stock = stock_frame["close"].astype(float).sort_index()
        if len(stock) > lookback:
            stock_now = float(stock.iloc[-1])
            stock_prev = float(stock.iloc[-1 - lookback])
            stock_ret = stock_now / stock_prev - 1.0 if stock_prev > 0 else None
        else:
            stock_ret = None
        if stock_ret is None or nifty_close is None or len(nifty_close) <= lookback:
            return None
        bench = nifty_close.astype(float).sort_index()
        bench = bench[bench.index <= pd.Timestamp(as_of_session)]
        if len(bench) <= lookback:
            return None
        bench_now = float(bench.iloc[-1])
        bench_prev = float(bench.iloc[-1 - lookback])
        if bench_prev <= 0:
            return None
        bench_ret = bench_now / bench_prev - 1.0
        return float(stock_ret - bench_ret)

    def _build_evaluation_context(
        self,
        *,
        resolved: _ResolvedSymbol,
        prep: PreparedSymbol,
        stock_frame: pd.DataFrame,
        nifty_close: pd.Series,
        as_of_session: date,
        calendar: ExchangeCalendar,
    ) -> EvaluationContext:
        cfg = self._config
        snapshot = self._load_snapshot()
        fresh = snapshot_is_fresh(snapshot, as_of_session)

        flags: list[str] = []
        universe_status = "unavailable"
        has_rank = False
        swing_rs: Optional[float] = None
        positional_rs: Optional[float] = None
        fallback_excess = self._fallback_excess(
            stock_frame, nifty_close, as_of_session
        )
        breadth_pct: Optional[float] = None
        breadth_coverage: Optional[float] = None
        breadth_available = False

        if snapshot:
            if fresh:
                symbols = snapshot.get("universe_symbols")
                if isinstance(symbols, list) and symbols:
                    in_universe = resolved.symbol in {
                        str(s).strip().upper() for s in symbols
                    }
                else:
                    known = set()
                    for key in ("swing_rs_pct", "positional_rs_pct", "excess_6m"):
                        block = snapshot.get(key)
                        if isinstance(block, dict):
                            known.update(
                                str(k).strip().upper() for k in block
                            )
                    in_universe = resolved.symbol in (
                        known or self._universe_symbols()
                    )

                swing_map = snapshot.get("swing_rs_pct") or {}
                pos_map = snapshot.get("positional_rs_pct") or {}
                excess_map = snapshot.get("excess_6m") or {}
                if isinstance(swing_map, dict) and resolved.symbol in swing_map:
                    try:
                        swing_rs = float(swing_map[resolved.symbol])
                    except (TypeError, ValueError):
                        swing_rs = None
                if isinstance(pos_map, dict) and resolved.symbol in pos_map:
                    try:
                        positional_rs = float(pos_map[resolved.symbol])
                    except (TypeError, ValueError):
                        positional_rs = None
                if isinstance(excess_map, dict) and resolved.symbol in excess_map:
                    try:
                        fallback_excess = float(excess_map[resolved.symbol])
                    except (TypeError, ValueError):
                        pass

                if resolved.bse_only:
                    universe_status = "outside"
                    has_rank = False
                    swing_rs = None
                    positional_rs = None
                elif not in_universe:
                    universe_status = "outside"
                    has_rank = False
                    swing_rs = None
                    positional_rs = None
                else:
                    relevant = (
                        swing_rs if prep.mode == "swing" else positional_rs
                    )
                    has_rank = relevant is not None and math.isfinite(relevant)
                    universe_status = "member" if has_rank else "rank_missing"

                breadth_pct_raw = snapshot.get("breadth_pct")
                coverage_raw = snapshot.get("breadth_coverage_pct")
                breadth_ok_raw = snapshot.get("breadth_available")
                if breadth_ok_raw and breadth_pct_raw is not None:
                    try:
                        breadth_pct = float(breadth_pct_raw)
                        breadth_coverage = (
                            float(coverage_raw)
                            if coverage_raw is not None
                            else None
                        )
                        min_cov = float(cfg.regime.min_universe_coverage_pct)
                        breadth_available = (
                            breadth_coverage is None
                            or breadth_coverage >= min_cov
                        )
                    except (TypeError, ValueError):
                        breadth_available = False
            else:
                universe_status = "stale"
                flags.append("precompute_stale")
        else:
            flags.append("universe_missing")

        if resolved.bse_only:
            flags.append("bse_only_data")

        extra_flags: list[str] = []
        if snapshot and fresh and isinstance(snapshot.get("flags"), list):
            extra_flags.extend(
                str(f) for f in snapshot["flags"] if f
            )
        regime = evaluate_regime(
            nifty_close,
            as_of_session,
            cfg,
            breadth_pct=breadth_pct,
            breadth_coverage_pct=breadth_coverage,
            breadth_available=breadth_available,
            extra_flags=extra_flags,
        )

        try:
            earnings = self._earnings.get_earnings_info(
                resolved.symbol, resolved.ticker
            )
        except Exception:  # noqa: BLE001 - best-effort calendar never blocks request
            earnings = EarningsInfo(
                status="UNKNOWN",
                dates=(),
                source="error",
                flags=(
                    "results_calendar_unknown",
                    "results_calendar_unavailable",
                ),
            )

        return EvaluationContext(
            as_of=as_of_session,
            exchange=resolved.exchange.value,
            regime=regime,
            universe_status=universe_status,
            universe_has_rank=has_rank,
            swing_rs_pct=swing_rs,
            positional_rs_pct=positional_rs,
            fallback_excess_6m=fallback_excess,
            earnings=earnings,
            flags=tuple(flags),
            holiday_calendar_partial=calendar.is_partial_for(as_of_session),
            bse_only=resolved.bse_only,
            data_source=str(
                getattr(self._market_data.provider, "provider_id", "YFINANCE")
                or "YFINANCE"
            ),
            reference_close=float(prep.d.close[-1]),
        )

    def _euphoria_inputs(
        self, prep: PreparedSymbol, as_of_session: date
    ) -> EuphoriaInputs:
        soc = self._config.context.social
        frame = prep.daily_frame
        close_s = frame["close"].astype(float)
        ema_s = ema(close_s, int(soc.euphoria_ema_length))
        atr_s = wilder_atr(
            frame["high"],
            frame["low"],
            close_s,
            int(soc.euphoria_atr_period),
        )
        rsi_s = wilder_rsi(close_s, int(soc.euphoria_rsi_period))

        def _last(series: pd.Series) -> Optional[float]:
            if series.empty:
                return None
            try:
                value = float(series.iloc[-1])
            except (TypeError, ValueError):
                return None
            return value if math.isfinite(value) else None

        return EuphoriaInputs(
            close=float(prep.d.close[-1])
            if len(prep.d.close)
            else float("nan"),
            ema=_last(ema_s),
            atr=_last(atr_s),
            rsi=_last(rsi_s),
            as_of=as_of_session,
        )

    # ------------------------------------------------------------------
    # Quote / price scale
    # ------------------------------------------------------------------
    def _quote_lookup(self, resolved: _ResolvedSymbol) -> Any:
        if self._market_service is None:
            return None
        try:
            return self._market_service.get_quote(
                resolved.symbol, exchange=resolved.exchange
            )
        except Exception:  # noqa: BLE001 - quote only for mismatch warning/name
            return None

    @staticmethod
    def _quote_price(quote: Any) -> Optional[float]:
        if quote is None:
            return None
        try:
            raw = getattr(quote, "last_price", None)
            if raw is None:
                return None
            value = float(raw)
        except (TypeError, ValueError):
            return None
        return value if math.isfinite(value) and value > 0 else None

    def _resolve_company_name(
        self, resolved: _ResolvedSymbol, quote: Any
    ) -> str:
        if quote is not None:
            try:
                name = str(getattr(quote, "company_name", "") or "").strip()
                if name and name.upper() != resolved.symbol:
                    return name
            except Exception:  # noqa: BLE001
                pass
        return resolved.company_name

    # ------------------------------------------------------------------
    # Backtest stats
    # ------------------------------------------------------------------
    def _backtest_stats(self, mode: str) -> Optional[SignedBacktestStats]:
        reports = self._reports_dir or resolve_reports_dir(self._config)
        path = Path(reports) / f"backtest_{mode}_latest.json"
        if not path.is_file():
            return None
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        cache_key = (str(path), mtime)
        with self._response_lock:
            if cache_key in self._backtest_cache:
                return self._backtest_cache[cache_key]
        try:
            import json

            payload = json.loads(path.read_text(encoding="utf-8"))
            stats = self._stats_from_report(payload, mode)
        except Exception:  # noqa: BLE001 - missing/broken report degrades to null
            stats = None
        with self._response_lock:
            self._backtest_cache[cache_key] = stats
        return stats

    @staticmethod
    def _headline(block: Mapping[str, Any]) -> BacktestHeadline:
        def _f(key: str, default: float = 0.0) -> float:
            value = block.get(key)
            try:
                return float(value) if value is not None else default
            except (TypeError, ValueError):
                return default

        pf_raw = block.get("profit_factor")
        try:
            pf: Optional[float] = (
                float(pf_raw) if pf_raw is not None else None
            )
        except (TypeError, ValueError):
            pf = None
        top5_raw = block.get("top5_profit_share_pct")
        try:
            top5: Optional[float] = (
                float(top5_raw) if top5_raw is not None else None
            )
        except (TypeError, ValueError):
            top5 = None
        return BacktestHeadline(
            sample_size=int(
                block.get("sample_size") or block.get("trade_count") or 0
            ),
            trade_count=int(block.get("trade_count") or 0),
            win_rate_pct=_f("win_rate_pct"),
            avg_r=_f("avg_r"),
            expectancy_r=_f("expectancy_r"),
            profit_factor=pf,
            max_drawdown_r=_f("max_drawdown_r"),
            total_r=_f("total_r"),
            total_net_pnl=_f("total_net_pnl"),
            avg_holding_days=_f("avg_holding_days"),
            top5_profit_share_pct=top5,
        )

    @classmethod
    def _stats_from_report(
        cls, payload: Mapping[str, Any], mode: str
    ) -> Optional[SignedBacktestStats]:
        metrics = payload.get("metrics")
        if not isinstance(metrics, Mapping):
            return None
        all_block = metrics.get("all")
        is_block = metrics.get("in_sample") or metrics.get("in-sample")
        oos_block = metrics.get("out_of_sample") or metrics.get(
            "out-of-sample"
        )
        if not all(
            isinstance(b, Mapping) for b in (all_block, is_block, oos_block)
        ):
            return None
        metadata = payload.get("metadata") or {}
        sample_size = int(
            (all_block or {}).get("sample_size")
            or metadata.get("sample_size_all")
            or 0
        )
        period = BacktestPeriod(
            start=str(payload.get("start") or ""),
            end=str(payload.get("end") or ""),
            split_date=str(payload.get("split_date") or ""),
            split_fraction=float(payload.get("split_fraction") or 0.0),
        )
        caveats = [str(c) for c in (payload.get("caveats") or [])]
        for warning in payload.get("warnings") or []:
            text = str(warning)
            if text and text not in caveats:
                caveats.append(text)
        return SignedBacktestStats(
            sample_size=sample_size,
            period=period,
            all=cls._headline(all_block),  # type: ignore[arg-type]
            in_sample=cls._headline(is_block),  # type: ignore[arg-type]
            out_of_sample=cls._headline(oos_block),  # type: ignore[arg-type]
            caveats=caveats,
            generated_at=str(payload.get("generated_at") or "") or None,
            config_hash=str(payload.get("config_hash") or ""),
        )

    # ------------------------------------------------------------------
    # Response / forward-log persistence
    # ------------------------------------------------------------------
    def _build_response(
        self,
        *,
        resolved: _ResolvedSymbol,
        company_name: str,
        mode: str,
        final_signal: CoreSignal,
        context_payload: dict[str, Any],
        flags: list[str],
        prep: PreparedSymbol,
        as_of_session: date,
    ) -> SignalResponse:
        passed = [
            SignalChecklistItem(**item.to_dict())
            for item in final_signal.reasons_passed
        ]
        failed = [
            SignalChecklistItem(**item.to_dict())
            for item in final_signal.reasons_failed
        ]
        plan_obj: Optional[SignalTradePlan] = None
        if final_signal.status == "BUY" and final_signal.plan is not None:
            plan_obj = SignalTradePlan(**final_signal.plan.to_dict())
        data_source = str(
            getattr(self._market_data.provider, "provider_id", "YFINANCE")
            or "YFINANCE"
        )
        regime = SignalRegime(**final_signal.regime.to_dict())
        context_model = SignalContext.model_validate(context_payload)
        return SignalResponse(
            symbol=resolved.symbol,
            exchange=resolved.exchange,
            company_name=company_name or resolved.symbol,
            mode=mode,  # type: ignore[arg-type]
            status=final_signal.status,
            confidence=int(final_signal.confidence),
            confidence_note=final_signal.confidence_note,
            summary=final_signal.summary,
            reasons_passed=passed,
            reasons_failed=failed,
            regime=regime,
            setup=final_signal.setup,
            plan=plan_obj,
            backtest_stats=self._backtest_stats(mode),
            reference_close=float(final_signal.last_close),
            price_basis=final_signal.price_basis,
            data_source=data_source,
            data_timestamp=final_signal.data_timestamp,
            weekly_completed_through=final_signal.weekly_completed_through,
            flags=flags,
            context=context_model,
            disclaimer=final_signal.disclaimer,
        )

    def _persist(self, evaluation: SignalEvaluation) -> None:
        if self._repo is None:
            return
        try:
            from signals.backtest import config_fingerprint

            record = build_forward_record(
                response=evaluation.response.model_dump(mode="json"),
                core=evaluation.core_signal,
                application=evaluation.application,
                context_payload=evaluation.context_payload,
                snapshot_date=evaluation.snapshot_date,
                config_hash=config_fingerprint(self._config),
                flags=list(evaluation.response.flags),
            )
            self._repo.upsert_signal_snapshot(record)
        except Exception as exc:  # noqa: BLE001 - write failures are non-fatal
            log_event(
                logger,
                "forward log write failed",
                symbol=evaluation.response.symbol,
                mode=evaluation.response.mode,
                error=str(exc)[:200],
            )
