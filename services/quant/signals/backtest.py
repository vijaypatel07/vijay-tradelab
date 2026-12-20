"""Event-driven, look-ahead-free Swing/Positional backtester and CLI.

Run from ``services/quant``:
    python -m signals.backtest --mode swing --universe nifty500 --start 2016
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import logging
import math
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np
import pandas as pd

from .calendar import ExchangeCalendar, load_exchange_calendar
from .config import (
    PACKAGE_ROOT,
    SignalConfig,
    load_config,
    resolve_cache_path,
    resolve_reports_dir,
    resolve_universe_path,
)
from .costs import apply_slippage, order_charges
from .data import (
    BarCache,
    CachedMarketData,
    DataUnavailableError,
    EarningsCalendar,
    UnknownEarningsCalendar,
    YFinanceEarningsCalendar,
    YFinanceProvider,
    clean_symbol,
    normalize_daily_frame,
    slice_dates,
)
from .engine import evaluate_position
from .indicators import sma
from .logging import configure_logging, get_logger, log_event
from .models import (
    CoreSignal,
    EarningsInfo,
    EvaluationContext,
    RegimeState,
    TradePlan,
)
from .prepared import PreparedSymbol, prepare_symbol
from .regime import evaluate_regime
from .reporting import (
    BASE_CAVEATS,
    SURVIVORSHIP_WARNING,
    compute_metrics,
    render_markdown,
    save_report,
    split_metrics,
)
from .strategies.positional import positional_candidate_mask, positional_screen
from .strategies.swing import swing_candidate_mask, swing_screen
from .trade_plan import trade_plan
from .universe import (
    UniverseCrossSection,
    UniverseError,
    build_universe_cross_section,
    load_universe_csv,
)

logger = get_logger("backtest")


class _WaitProxy:
    """Minimal stand-in for a non-BUY signal when the fast screen rejects a bar."""

    __slots__ = ("status",)

    def __init__(self) -> None:
        self.status = "WAIT"


_WAIT_PROXY = _WaitProxy()


def evaluate_for_backtest(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> CoreSignal:
    """Fast-screen then run the exact strategy evaluator.

    The screens are tested to be supersets of the BUY condition, so skipping the
    full checklist on obviously failing bars cannot change backtest trades while
    avoiding most of the per-bar allocation cost.
    """
    if prep.mode == "swing":
        allowed = swing_screen(prep, pos, context, config)
    else:
        allowed = positional_screen(prep, pos, context, config)
    if not allowed:
        return _WAIT_PROXY  # type: ignore[return-value]
    return evaluate_position(prep, pos, context, config)


# ---------------------------------------------------------------------------
# Trade records
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ExitLeg:
    date: date
    price: float
    quantity: int
    reason: str
    charges: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "price": round(self.price, 4),
            "quantity": int(self.quantity),
            "reason": self.reason,
            "charges": round(self.charges, 2),
        }


@dataclass(frozen=True)
class TradeRecord:
    symbol: str
    mode: str
    setup: str | None
    signal_date: date
    entry_date: date
    exit_date: date
    entry_price: float
    initial_stop: float
    target_1: float
    target_2: float
    quantity: int
    exits: tuple[ExitLeg, ...]
    gross_pnl: float
    charges: float
    net_pnl: float
    r_multiple: float
    holding_days: int
    in_sample: bool
    flags: tuple[str, ...]
    confidence: int
    final_exit_reason: str
    entry_trigger: float | None
    entry_reference_open: float
    risk_amount: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "mode": self.mode,
            "setup": self.setup,
            "signal_date": self.signal_date.isoformat(),
            "entry_date": self.entry_date.isoformat(),
            "exit_date": self.exit_date.isoformat(),
            "entry_price": round(self.entry_price, 4),
            "initial_stop": round(self.initial_stop, 4),
            "target_1": round(self.target_1, 4),
            "target_2": round(self.target_2, 4),
            "quantity": int(self.quantity),
            "exits": [leg.to_dict() for leg in self.exits],
            "gross_pnl": round(self.gross_pnl, 2),
            "charges": round(self.charges, 2),
            "net_pnl": round(self.net_pnl, 2),
            "r_multiple": round(self.r_multiple, 4),
            "holding_days": int(self.holding_days),
            "in_sample": bool(self.in_sample),
            "flags": list(self.flags),
            "confidence": int(self.confidence),
            "final_exit_reason": self.final_exit_reason,
            "entry_trigger": self.entry_trigger,
            "entry_reference_open": round(self.entry_reference_open, 4),
            "risk_amount": round(self.risk_amount, 2),
        }


@dataclass
class _OpenPosition:
    signal: CoreSignal
    entry_pos: int
    entry_date: date
    entry_price: float
    initial_stop: float
    stop: float
    target_1: float
    target_2: float
    quantity: int
    remaining: int
    book_qty: int
    entry_trigger: float | None
    entry_reference_open: float
    entry_charges: Decimal
    legs: list[ExitLeg] = field(default_factory=list)
    t1_hit: bool = False
    stop_moved: bool = False
    trail_checked_w: int | None = None
    pending_trail_exit: str | None = None

    @property
    def initial_risk_amount(self) -> float:
        return (self.entry_price - self.initial_stop) * self.quantity


# ---------------------------------------------------------------------------
# Per-symbol execution state machine
# ---------------------------------------------------------------------------
def _exit_leg(
    *,
    exit_date: date,
    reference_price: float,
    quantity: int,
    reason: str,
    costs,
) -> ExitLeg:
    fill = apply_slippage(reference_price, "SELL", costs.slippage_bps)
    charges = order_charges(fill * quantity, "SELL", costs).total
    return ExitLeg(
        date=exit_date,
        price=float(fill),
        quantity=int(quantity),
        reason=reason,
        charges=float(charges),
    )


def _finalize_trade(
    pos_state: _OpenPosition,
    *,
    exit_date: date,
    exit_pos: int,
    mode: str,
    split_date: date,
    costs,
) -> TradeRecord:
    proceeds = sum(leg.price * leg.quantity for leg in pos_state.legs)
    entry_cost = pos_state.entry_price * pos_state.quantity
    gross_pnl = proceeds - entry_cost
    charges = float(pos_state.entry_charges) + sum(leg.charges for leg in pos_state.legs)
    net_pnl = gross_pnl - charges
    risk_amount = pos_state.initial_risk_amount
    r_multiple = (net_pnl / risk_amount) if risk_amount > 0 else 0.0
    return TradeRecord(
        symbol=pos_state.signal.symbol,
        mode=mode,
        setup=pos_state.signal.setup,
        signal_date=pos_state.signal.as_of_session,
        entry_date=pos_state.entry_date,
        exit_date=exit_date,
        entry_price=pos_state.entry_price,
        initial_stop=pos_state.initial_stop,
        target_1=pos_state.target_1,
        target_2=pos_state.target_2,
        quantity=pos_state.quantity,
        exits=tuple(pos_state.legs),
        gross_pnl=float(gross_pnl),
        charges=float(charges),
        net_pnl=float(net_pnl),
        r_multiple=float(r_multiple),
        holding_days=int(exit_pos - pos_state.entry_pos + 1),
        in_sample=bool(pos_state.signal.as_of_session <= split_date),
        flags=tuple(pos_state.signal.flags),
        confidence=int(pos_state.signal.confidence),
        final_exit_reason=pos_state.legs[-1].reason if pos_state.legs else "UNKNOWN",
        entry_trigger=pos_state.entry_trigger,
        entry_reference_open=pos_state.entry_reference_open,
        risk_amount=float(risk_amount),
    )


def _weekly_trail_reason(
    pos_state: _OpenPosition,
    prep: PreparedSymbol,
    current_pos: int,
    config: SignalConfig,
) -> str | None:
    """Evaluate the completed weekly close trail once per new completed week."""
    d, w = prep.d, prep.w
    current_date = d.dates[current_pos].date()
    wpos_now = prep.weekly_pos_for(current_date)
    if wpos_now is None:
        return None
    if pos_state.trail_checked_w is not None and wpos_now <= pos_state.trail_checked_w:
        return None
    pos_state.trail_checked_w = wpos_now
    avail = w.available_from[wpos_now]
    if avail is None or avail <= pos_state.entry_date:
        return None
    wc = float(w.close[wpos_now])
    ema_trail = float(w.ema_trail[wpos_now])
    atr_w = float(w.atr[wpos_now])
    if not (math.isfinite(wc) and math.isfinite(ema_trail) and math.isfinite(atr_w)):
        return None
    # Highest daily high from entry through the completed week's last session.
    end_idx = int(
        np.searchsorted(d.dates.values, pd.Timestamp(avail).to_datetime64(), side="right")
    ) - 1
    if end_idx < pos_state.entry_pos:
        return None
    high_since = float(np.max(d.high[pos_state.entry_pos : end_idx + 1]))
    chandelier = high_since - float(config.positional.chandelier_atr_mult) * atr_w
    below_ema = wc < ema_trail
    below_chandelier = wc < chandelier
    if below_ema and below_chandelier:
        return "TRAIL_EMA+CHANDELIER"
    if below_ema:
        return "TRAIL_EMA"
    if below_chandelier:
        return "TRAIL_CHANDELIER"
    return None


def simulate_symbol(
    prep: PreparedSymbol,
    config: SignalConfig,
    *,
    start: date,
    end: date,
    split_date: date,
    context_for_pos: Callable[[PreparedSymbol, int], EvaluationContext],
    signal_fn: Callable[[PreparedSymbol, int, EvaluationContext, SignalConfig], CoreSignal] | None = None,
    candidate_mask: np.ndarray | None = None,
) -> tuple[list[TradeRecord], dict[str, int]]:
    """Simulate one symbol under the shared execution/gap policy.

    The signal function is evaluated at each completed close when flat; a BUY
    enters at the next session's open (never on the signal bar). Tests inject a
    fabricated signal function and context; production passes the real strategy.
    """
    sig_fn = signal_fn or evaluate_for_backtest
    d = prep.d
    mode = prep.mode
    costs = config.backtest.costs
    s_cfg = config.swing if mode == "swing" else config.positional
    dates = [ts.date() for ts in d.dates]
    positions = [i for i, day in enumerate(dates) if start <= day <= end]
    trades: list[TradeRecord] = []
    skipped: Counter[str] = Counter()
    if not positions:
        return trades, dict(skipped)
    last_pos = positions[-1]

    open_pos: _OpenPosition | None = None
    pending: tuple[CoreSignal, int] | None = None

    def add_leg(state: _OpenPosition, pos_idx: int, ref: float, qty: int, reason: str) -> None:
        state.legs.append(
            _exit_leg(
                exit_date=dates[pos_idx],
                reference_price=ref,
                quantity=qty,
                reason=reason,
                costs=costs,
            )
        )
        state.remaining -= qty

    for pos in positions:
        day = dates[pos]
        raw_open = float(d.open[pos])
        high = float(d.high[pos])
        low = float(d.low[pos])
        close = float(d.close[pos])
        had_position_at_start = open_pos is not None
        entered_this_bar = False

        # ---- Pending entry from the prior close ---------------------------
        if pending is not None and open_pos is None:
            signal, signal_pos = pending
            pending = None
            signal_date = signal.as_of_session
            if prep.calendar.sessions_distance(signal_date, day) != 1:
                skipped["no_next_session_bar"] += 1
            elif signal.trigger_level is None or not math.isfinite(signal.trigger_level):
                skipped["missing_trigger"] += 1
            elif raw_open < signal.trigger_level:
                skipped["gap_below_trigger"] += 1
            else:
                fill_ref = apply_slippage(raw_open, "BUY", costs.slippage_bps)
                plan_res = trade_plan(
                    mode=mode,
                    entry_ref=float(fill_ref),
                    stop_raw=signal.stop_raw,
                    atr=signal.atr_value,
                    avg_volume=signal.avg_volume,
                    resistance=signal.resistance,
                    capital=config.general.capital_inr,
                    config=config,
                    setup=signal.setup,
                )
                if plan_res.plan is None:
                    skipped[f"plan_invalid_at_open:{plan_res.reason}"] += 1
                else:
                    plan = plan_res.plan
                    entry_price = float(plan.entry)
                    initial_stop = float(plan.stop_loss)
                    if entry_price - initial_stop <= 0:
                        skipped["plan_invalid_at_open:RISK_NON_POSITIVE"] += 1
                    else:
                        qty = int(plan.quantity)
                        entry_charges = order_charges(
                            Decimal(str(entry_price)) * qty, "BUY", costs
                        ).total
                        book_fraction = float(s_cfg.book_fraction)
                        book_qty = int(math.floor(qty * book_fraction))
                        if book_qty < 1:
                            book_qty = min(qty, 1)
                        book_qty = min(book_qty, qty)
                        open_pos = _OpenPosition(
                            signal=signal,
                            entry_pos=pos,
                            entry_date=day,
                            entry_price=entry_price,
                            initial_stop=initial_stop,
                            stop=initial_stop,
                            target_1=float(plan.target_1),
                            target_2=float(plan.target_2),
                            quantity=qty,
                            remaining=qty,
                            book_qty=book_qty,
                            entry_trigger=signal.trigger_level,
                            entry_reference_open=raw_open,
                            entry_charges=entry_charges,
                            trail_checked_w=prep.weekly_pos_for(day),
                        )
                        entered_this_bar = True

        # ---- Manage an open position on this bar --------------------------
        if open_pos is not None:
            st = open_pos
            exited_at_open = False
            if st.pending_trail_exit:
                reason = st.pending_trail_exit
                st.pending_trail_exit = None
                add_leg(st, pos, raw_open, st.remaining, reason)
                exited_at_open = True

            if not exited_at_open:
                # Pessimistic ordering: any stop touch wins over targets in the same bar.
                if raw_open <= st.stop:
                    add_leg(st, pos, raw_open, st.remaining, "STOP_GAP")
                elif low <= st.stop:
                    add_leg(st, pos, st.stop, st.remaining, "STOP")

            if not exited_at_open and st.remaining > 0:
                if not st.t1_hit and high >= st.target_1:
                    t1_ref = raw_open if raw_open > st.target_1 else st.target_1
                    qty = min(st.book_qty, st.remaining)
                    add_leg(st, pos, t1_ref, qty, "T1")
                    st.t1_hit = True
                    if mode == "swing" and st.remaining > 0:
                        st.stop = st.entry_price  # move stop to breakeven after T1
                        st.stop_moved = True
                if st.remaining > 0 and high >= st.target_2:
                    t2_ref = raw_open if raw_open > st.target_2 else st.target_2
                    add_leg(st, pos, t2_ref, st.remaining, "T2")

                if st.remaining > 0 and mode == "swing":
                    holding_day = pos - st.entry_pos + 1  # entry session = day 1
                    if holding_day >= int(s_cfg.time_stop_days):
                        add_leg(st, pos, close, st.remaining, "TIME_STOP")

                if st.remaining > 0 and mode == "positional":
                    trail_reason = _weekly_trail_reason(st, prep, pos, config)
                    if trail_reason:
                        st.pending_trail_exit = trail_reason
                        skipped["trail_exit_scheduled"] += 1

            if st.remaining <= 0:
                trades.append(
                    _finalize_trade(
                        st,
                        exit_date=day,
                        exit_pos=pos,
                        mode=mode,
                        split_date=split_date,
                        costs=costs,
                    )
                )
                open_pos = None

        # ---- Generate a new signal at the close ---------------------------
        can_signal = (not had_position_at_start) and (not entered_this_bar) and open_pos is None
        if candidate_mask is not None and not bool(candidate_mask[pos]):
            can_signal = False
        if can_signal:
            ctx = context_for_pos(prep, pos)
            sig = sig_fn(prep, pos, ctx, config)
            if sig.status == "BUY":
                if sig.plan is None:
                    skipped["buy_without_plan"] += 1
                elif pos == last_pos:
                    skipped["signal_on_last_bar"] += 1
                else:
                    pending = (sig, pos)

    # ---- Force-close any still-open position at the window's last close ---
    if open_pos is not None:
        st = open_pos
        final_pos = last_pos
        final_close = float(d.close[final_pos])
        if st.remaining > 0:
            add_leg(st, final_pos, final_close, st.remaining, "END_OF_DATA")
        trades.append(
            _finalize_trade(
                st,
                exit_date=dates[final_pos],
                exit_pos=final_pos,
                mode=mode,
                split_date=split_date,
                costs=costs,
            )
        )
        open_pos = None

    return trades, dict(skipped)


# ---------------------------------------------------------------------------
# Cross-section / regime helpers
# ---------------------------------------------------------------------------
def _benchmark_dates(nifty_daily: pd.DataFrame, start: date, end: date) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(nifty_daily.index)
    return idx[(idx >= pd.Timestamp(start)) & (idx <= pd.Timestamp(end))]


def compute_split_date(
    nifty_daily: pd.DataFrame,
    start: date,
    end: date,
    split_fraction: float,
) -> date:
    dates = _benchmark_dates(nifty_daily, start, end)
    if len(dates) == 0:
        raise ValueError("No benchmark sessions in the requested date range.")
    if len(dates) == 1:
        return dates[0].date()
    is_count = int(math.floor(len(dates) * float(split_fraction)))
    is_count = max(1, min(len(dates) - 1, is_count))
    return dates[is_count - 1].date()


@dataclass
class BacktestResult:
    mode: str
    trades: list[TradeRecord]
    metrics: dict[str, dict[str, Any]]
    split_date: date
    start: date
    end: date
    skipped: dict[str, int]
    symbols_tested: int
    symbols_skipped: int
    results_calendar_known: int
    results_calendar_provider: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "split_date": self.split_date.isoformat(),
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "metrics": self.metrics,
            "skipped": self.skipped,
            "symbols_tested": self.symbols_tested,
            "symbols_skipped": self.symbols_skipped,
            "results_calendar_known": self.results_calendar_known,
            "results_calendar_provider": self.results_calendar_provider,
            "trade_count": len(self.trades),
        }


def run_backtest(
    mode: str,
    frames: Mapping[str, pd.DataFrame],
    nifty_daily: pd.DataFrame,
    universe_symbols: Sequence[str],
    config: SignalConfig,
    *,
    start: date,
    end: date,
    calendar: ExchangeCalendar,
    earnings_calendar: EarningsCalendar | None = None,
    signal_fn: Callable[[PreparedSymbol, int, EvaluationContext, SignalConfig], CoreSignal] | None = None,
    split_fraction: float | None = None,
) -> BacktestResult:
    """Run a trade-level backtest over supplied in-memory history (no network)."""
    if mode not in {"swing", "positional"}:
        raise ValueError(f"Unknown mode: {mode!r}")
    nifty = normalize_daily_frame(nifty_daily)
    nifty = slice_dates(nifty, None, end)
    bench_dates = _benchmark_dates(nifty, start, end)
    if len(bench_dates) == 0:
        raise ValueError("No benchmark sessions in the requested range.")
    frac = float(split_fraction if split_fraction is not None else config.backtest.split_fraction)
    split_date = compute_split_date(nifty, start, end, frac)

    symbols = [str(s).upper() for s in universe_symbols]
    cs = build_universe_cross_section(frames, nifty["close"], symbols, config)
    nifty_close = nifty["close"].astype(float)
    nifty_sma = sma(nifty_close, config.regime.nifty_ma_length)
    regime_cache: dict[pd.Timestamp, RegimeState] = {}

    def regime_for(ts: pd.Timestamp) -> RegimeState:
        state = regime_cache.get(ts)
        if state is None:
            breadth, coverage, breadth_ok, _ = cs.breadth_for(ts)
            state = evaluate_regime(
                nifty_close,
                ts,
                config,
                breadth_pct=breadth,
                breadth_coverage_pct=coverage,
                breadth_available=breadth_ok,
                nifty_sma_series=nifty_sma,
            )
            regime_cache[ts] = state
        return state

    if earnings_calendar is None:
        if config.data.results_calendar == "yfinance":
            earnings_calendar = YFinanceEarningsCalendar()
        else:
            earnings_calendar = UnknownEarningsCalendar()
    earnings_cache: dict[str, EarningsInfo] = {}

    all_trades: list[TradeRecord] = []
    skip_total: Counter[str] = Counter()
    tested = 0
    skipped_symbols = 0
    known_earnings = 0
    symbols_with_known = 0
    use_mask = signal_fn is None
    mask_fn = swing_candidate_mask if mode == "swing" else positional_candidate_mask
    cs_dates = cs.dates
    n_cs = len(cs_dates)
    # Vectorized allow_new_buy (exactly evaluate_regime's gate; RegimeState objects
    # are built lazily only for candidate bars that need a full context).
    nifty_sma_aligned = nifty_sma.reindex(cs_dates).to_numpy(dtype=float)
    nifty_close_aligned = nifty_close.reindex(cs_dates).to_numpy(dtype=float)
    breadth_aligned = cs.breadth_pct.reindex(cs_dates).to_numpy(dtype=float)
    coverage_aligned = cs.breadth_coverage_pct.reindex(cs_dates).to_numpy(dtype=float)
    breadth_ok_aligned = (
        np.isfinite(breadth_aligned)
        & np.isfinite(coverage_aligned)
        & (coverage_aligned >= float(config.regime.min_universe_coverage_pct))
    )
    nifty_above_aligned = (
        np.isfinite(nifty_close_aligned)
        & np.isfinite(nifty_sma_aligned)
        & (nifty_close_aligned > nifty_sma_aligned)
    )
    regime_allow_by_row = nifty_above_aligned & (
        (~breadth_ok_aligned) | (breadth_aligned >= float(config.regime.min_breadth_pct))
    )

    for symbol in symbols:
        frame = frames.get(symbol)
        if frame is None or frame.empty:
            skipped_symbols += 1
            continue
        try:
            prep = prepare_symbol(symbol, frame, mode, config, calendar)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Skipping %s: %s", symbol, exc)
            skipped_symbols += 1
            continue
        earnings_info = earnings_cache.get(symbol)
        if earnings_info is None:
            earnings_info = earnings_calendar.get_earnings_info(symbol, f"{symbol}.NS")
            earnings_cache[symbol] = earnings_info
            if earnings_info.known:
                symbols_with_known += 1

        def context_for_pos(prep_arg: PreparedSymbol, pos: int, _symbol: str = symbol, _earnings: EarningsInfo = earnings_info) -> EvaluationContext:
            ts = pd.Timestamp(prep_arg.d.dates[pos])
            metrics = cs.metrics_for(_symbol, ts)
            return EvaluationContext(
                as_of=ts.date(),
                exchange="NSE",
                regime=regime_for(ts),
                universe_status=metrics.membership,
                universe_has_rank=metrics.has_rank,
                swing_rs_pct=metrics.swing_rs_pct,
                positional_rs_pct=metrics.positional_rs_pct,
                fallback_excess_6m=metrics.fallback_excess_6m,
                earnings=_earnings,
                flags=tuple(cs.flags),
                holiday_calendar_partial=calendar.is_partial_for(ts.date()),
                data_source="YFINANCE",
            )

        mask: np.ndarray | None = None
        if use_mask and n_cs > 0:
            n_bars = len(prep.d.dates)
            row_idx = cs_dates.get_indexer(prep.d.dates)
            valid = row_idx >= 0
            ridx = np.where(valid, row_idx, 0)
            in_universe = symbol in cs.symbols

            def _cs_values(frame_or_series: Any, fill: float) -> np.ndarray:
                if in_universe and hasattr(frame_or_series, "columns") and symbol in frame_or_series.columns:
                    arr = frame_or_series[symbol].to_numpy(dtype=float, copy=True)
                    arr = np.where(np.isfinite(arr), arr, fill)
                    return arr
                return np.full(n_cs, fill, dtype=float)

            ranked = cs.rank_raw_6m if mode == "swing" else cs.rank_pos
            rs_cs = _cs_values(ranked, np.nan)
            excess_cs = _cs_values(cs.excess_6m, np.nan)
            rank_ok_cs = in_universe & np.isfinite(rs_cs)

            def _to_bars(arr_cs: np.ndarray, fill: float) -> np.ndarray:
                out = np.full(n_bars, fill, dtype=float if arr_cs.dtype.kind == "f" else arr_cs.dtype)
                if valid.any():
                    out[valid] = arr_cs[ridx[valid]]
                return out

            regime_bar = _to_bars(regime_allow_by_row, True).astype(bool)
            rank_ok_bar = _to_bars(rank_ok_cs, False).astype(bool)
            rs_bar = _to_bars(rs_cs, np.nan).astype(float)
            excess_bar = _to_bars(excess_cs, np.nan).astype(float)
            mask = mask_fn(
                prep,
                config,
                regime_allow=regime_bar,
                universe_rank_ok=rank_ok_bar,
                rs_pct=rs_bar,
                fallback_excess=excess_bar,
            )

        trades, skipped = simulate_symbol(
            prep,
            config,
            start=start,
            end=end,
            split_date=split_date,
            context_for_pos=context_for_pos,
            signal_fn=signal_fn,
            candidate_mask=mask,
        )
        all_trades.extend(trades)
        skip_total.update(skipped)
        tested += 1

    metrics = split_metrics(all_trades, split_date, start_date=start, end_date=end)
    known_earnings = symbols_with_known
    provider_name = type(earnings_calendar).__name__
    return BacktestResult(
        mode=mode,
        trades=all_trades,
        metrics=metrics,
        split_date=split_date,
        start=start,
        end=end,
        skipped=dict(skip_total),
        symbols_tested=tested,
        symbols_skipped=skipped_symbols,
        results_calendar_known=known_earnings,
        results_calendar_provider=provider_name,
    )


# ---------------------------------------------------------------------------
# Sensitivity grid (in-sample only, one axis at a time)
# ---------------------------------------------------------------------------
def sensitivity_variants(config: SignalConfig, mode: str) -> list[tuple[str, Any, SignalConfig]]:
    """Return (axis, value, variant_config) for non-default values on each axis."""
    sens = config.backtest.sensitivity
    out: list[tuple[str, Any, SignalConfig]] = []
    if mode == "swing":
        default_fast = config.swing.fast_ema_length
        for value in sens.swing_fast_ema:
            if int(value) != default_fast:
                out.append(("fast_ema", int(value), config.replace_section("swing", fast_ema_length=int(value))))
        default_slow = config.swing.slow_ema_length
        for value in sens.swing_slow_ema:
            if int(value) != default_slow:
                err = config.replace_section("swing", slow_ema_length=int(value))
                if err.swing.fast_ema_length < err.swing.slow_ema_length:
                    out.append(("slow_ema", int(value), err))
        default_stop = config.swing.stop_atr_buffer
        for value in sens.swing_stop_atr_buffer:
            if float(value) != float(default_stop):
                out.append(("stop_atr_buffer", float(value), config.replace_section("swing", stop_atr_buffer=float(value))))
        default_risk = config.swing.max_risk_atr
        for value in sens.swing_max_risk_atr:
            if float(value) != float(default_risk):
                out.append(("max_risk_atr", float(value), config.replace_section("swing", max_risk_atr=float(value))))
    else:
        default_fast = config.positional.weekly_fast_ema_length
        for value in sens.positional_weekly_fast_ema:
            if int(value) != default_fast and int(value) < config.positional.weekly_slow_ema_length:
                out.append(("weekly_fast_ema", int(value), config.replace_section("positional", weekly_fast_ema_length=int(value))))
        default_slow = config.positional.weekly_slow_ema_length
        for value in sens.positional_weekly_slow_ema:
            if int(value) != default_slow and config.positional.weekly_fast_ema_length < int(value):
                out.append(("weekly_slow_ema", int(value), config.replace_section("positional", weekly_slow_ema_length=int(value))))
        default_stop = config.positional.stop_atr_buffer
        for value in sens.positional_stop_atr_buffer:
            if float(value) != float(default_stop):
                out.append(("stop_atr_buffer", float(value), config.replace_section("positional", stop_atr_buffer=float(value))))
        default_risk = config.positional.max_risk_atr
        for value in sens.positional_max_risk_atr:
            if float(value) != float(default_risk):
                out.append(("max_risk_atr", float(value), config.replace_section("positional", max_risk_atr=float(value))))
    return out


def _row_from_metrics(axis: str, value: Any, is_default: bool, m: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "axis": axis,
        "value": value,
        "is_default": bool(is_default),
        "trade_count": m.get("trade_count", 0),
        "win_rate_pct": m.get("win_rate_pct", 0.0),
        "avg_r": m.get("avg_r", 0.0),
        "profit_factor": m.get("profit_factor"),
        "max_drawdown_r": m.get("max_drawdown_r", 0.0),
        "total_r": m.get("total_r", 0.0),
        "net_pnl": m.get("total_net_pnl", 0.0),
    }


def run_sensitivity_grid(
    mode: str,
    frames: Mapping[str, pd.DataFrame],
    nifty_daily: pd.DataFrame,
    universe_symbols: Sequence[str],
    config: SignalConfig,
    *,
    start: date,
    split_date: date,
    calendar: ExchangeCalendar,
    earnings_calendar: EarningsCalendar | None = None,
    signal_fn: Callable[[PreparedSymbol, int, EvaluationContext, SignalConfig], CoreSignal] | None = None,
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    """Run default + one-axis variants on data truncated at the split date (IS only)."""
    variants: list[tuple[str, Any, SignalConfig]] = [("default", None, config)]
    variants.extend(sensitivity_variants(config, mode))
    rows: list[dict[str, Any]] = []
    for idx, (axis, value, cfg) in enumerate(variants):
        if progress:
            progress(f"sensitivity {idx + 1}/{len(variants)}: {axis}={value if value is not None else 'default'}")
        # Data is truncated at the split date: no OOS bar is even passed in.
        truncated_frames = {s: slice_dates(f, None, split_date) for s, f in frames.items()}
        truncated_nifty = slice_dates(normalize_daily_frame(nifty_daily), None, split_date)
        # Temporarily disable the sensitivity block to avoid recursion.
        cfg = dataclasses.replace(
            cfg, backtest=dataclasses.replace(cfg.backtest, sensitivity=dataclasses.replace(cfg.backtest.sensitivity, enabled=False))
        )
        res = run_backtest(
            mode,
            truncated_frames,
            truncated_nifty,
            universe_symbols,
            cfg,
            start=start,
            end=split_date,
            calendar=calendar,
            earnings_calendar=earnings_calendar,
            signal_fn=signal_fn,
            split_fraction=config.backtest.split_fraction,
        )
        rows.append(_row_from_metrics(axis, value, axis == "default", res.metrics["all"]))
    return rows


# ---------------------------------------------------------------------------
# Data acquisition for CLI
# ---------------------------------------------------------------------------
@dataclass
class LoadedHistory:
    frames: dict[str, pd.DataFrame]
    nifty: pd.DataFrame
    requested: list[str]
    loaded: list[str]
    failed: dict[str, str]
    universe_path: Path
    errors: dict[str, str]
    fetched_from: date
    fetched_to: date


def _parse_date_arg(value: str) -> date:
    raw = str(value).strip()
    if len(raw) == 4 and raw.isdigit():
        return date(int(raw), 1, 1)
    return date.fromisoformat(raw)


def load_historical_data(
    config: SignalConfig,
    universe_arg: str | None,
    *,
    start: date,
    end: date,
    offline: bool = False,
    refresh: bool = False,
    max_symbols: int | None = None,
    calendar: ExchangeCalendar | None = None,
    progress: Callable[[int, int, int], None] | None = None,
) -> LoadedHistory:
    """Load Nifty 500 + benchmark history via yfinance/cache (network only here)."""
    cal = calendar or load_exchange_calendar(config, "NSE")
    universe_path = resolve_universe_path(config, universe_arg)
    universe_df = load_universe_csv(universe_path)  # raises UniverseError -> CLI error
    symbols = universe_df["symbol"].tolist()
    if max_symbols is not None and max_symbols > 0:
        symbols = symbols[: int(max_symbols)]
    effective_end = end
    today_last = cal.last_completed_session()
    if effective_end > today_last:
        effective_end = today_last
    warmup_days = int(math.ceil(float(config.general.warmup_years) * 365.25)) + 7
    fetch_start = start - timedelta(days=warmup_days)

    cache = BarCache(resolve_cache_path(config))
    provider = YFinanceProvider()
    cached = CachedMarketData(provider, cache)
    tickers = [f"{s}.NS" for s in symbols] + ["^NSEI"]
    try:
        frames_all, errors = cached.ensure_universe(
            tickers,
            fetch_start,
            effective_end,
            offline=offline,
            refresh=refresh,
            chunk_size=int(config.backtest.fetch_chunk_size),
            pause_seconds=float(config.backtest.request_pause_seconds),
            fetcher=provider,
            progress=progress,
        )
    finally:
        cache.close()

    nifty_raw = frames_all.get("^NSEI")
    if nifty_raw is None or nifty_raw.empty:
        raise DataUnavailableError("Benchmark ^NSEI history is unavailable.")
    nifty = slice_dates(normalize_daily_frame(nifty_raw), None, effective_end)
    frames: dict[str, pd.DataFrame] = {}
    loaded: list[str] = []
    failed: dict[str, str] = {}
    for symbol in symbols:
        ticker = f"{symbol}.NS"
        raw = frames_all.get(ticker)
        if raw is None or raw.empty:
            failed[symbol] = errors.get(ticker, "no data returned")
            continue
        frame = slice_dates(normalize_daily_frame(raw), None, effective_end)
        if not frame.empty:
            # Drop Yahoo holiday placeholder bars (flat/zero volume on non-sessions).
            keep_sessions = np.fromiter(
                (cal.is_trading_day(ts.date()) for ts in frame.index),
                dtype=bool,
                count=len(frame),
            )
            frame = frame.loc[keep_sessions]
        if frame.empty:
            failed[symbol] = "no rows in range"
            continue
        frames[symbol] = frame
        loaded.append(symbol)
    return LoadedHistory(
        frames=frames,
        nifty=nifty,
        requested=symbols,
        loaded=loaded,
        failed=failed,
        universe_path=universe_path,
        errors=errors,
        fetched_from=fetch_start,
        fetched_to=effective_end,
    )


# ---------------------------------------------------------------------------
# Report payload
# ---------------------------------------------------------------------------
def config_fingerprint(config: SignalConfig) -> str:
    payload = repr(config).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def build_report_payload(
    result: BacktestResult,
    config: SignalConfig,
    history: LoadedHistory,
    *,
    sensitivity_rows: Sequence[Mapping[str, Any]],
    sensitivity_enabled: bool,
    generated_at: datetime,
    elapsed_seconds: float,
    max_symbols: int | None,
) -> dict[str, Any]:
    requested = len(history.requested)
    loaded = len(history.loaded)
    known_pct = round(100.0 * result.results_calendar_known / loaded, 2) if loaded else 0.0
    failed_items = list(history.failed.items())[:15]
    listed_after_start = sum(
        1 for f in history.frames.values() if not f.empty and f.index.min().date() > result.start
    )
    short_history_total = sum(1 for f in history.frames.values() if not f.empty and len(f) < 252)
    data_coverage: dict[str, Any] = {
        "warmup_fetch_start": history.fetched_from.isoformat(),
        "fetch_end": history.fetched_to.isoformat(),
        "symbols_loaded": loaded,
        "symbols_failed_or_empty": len(history.failed),
        "failed_examples": {k: str(v)[:160] for k, v in failed_items},
        "symbols_listed_after_start": listed_after_start,
        "symbols_with_lt_252_sessions_total": short_history_total,
        "first_session": min((f.index.min().date().isoformat() for f in history.frames.values() if not f.empty), default=None),
        "last_session": min(result.end.isoformat(), history.fetched_to.isoformat()),
        "benchmark_first": history.nifty.index.min().date().isoformat() if not history.nifty.empty else None,
        "benchmark_last": history.nifty.index.max().date().isoformat() if not history.nifty.empty else None,
        "symbols_tested": result.symbols_tested,
        "symbols_skipped": result.symbols_skipped,
    }
    caveats = list(BASE_CAVEATS)
    if result.results_calendar_known < loaded:
        caveats.append(
            f"Results calendar coverage is {result.results_calendar_known}/{loaded} symbols "
            f"({result.results_calendar_provider}); the results blackout may not be enforced for "
            "symbols flagged results_calendar_unknown."
        )
    if max_symbols is not None:
        caveats.append(f"DEVELOPMENT CAP: only the first {max_symbols} universe symbols were tested; results are not a full-universe study.")
    warnings = [SURVIVORSHIP_WARNING]
    payload: dict[str, Any] = {
        "mode": result.mode,
        "generated_at": generated_at.isoformat(),
        "config_hash": config_fingerprint(config),
        "start": result.start.isoformat(),
        "end": result.end.isoformat(),
        "split_date": result.split_date.isoformat(),
        "split_fraction": float(config.backtest.split_fraction),
        "universe": {
            "name": "nifty500" if history.universe_path.name == "nifty500.csv" else str(history.universe_path),
            "path": str(history.universe_path),
            "requested": requested,
            "loaded": loaded,
            "dev_cap": max_symbols,
            "survivorship_bias": True,
        },
        "data_coverage": data_coverage,
        "skipped": dict(result.skipped),
        "results_calendar": {
            "provider": result.results_calendar_provider,
            "symbols_known": result.results_calendar_known,
            "coverage_pct": known_pct,
        },
        "metrics": result.metrics,
        "sensitivity": {
            "enabled": bool(sensitivity_enabled),
            "rows": [dict(r) for r in sensitivity_rows],
        },
        "warnings": warnings,
        "caveats": caveats,
        "metadata": {
            "elapsed_seconds": round(elapsed_seconds, 2),
            "python": sys.version.split()[0],
            "pandas": pd.__version__,
            "sample_size_all": result.metrics["all"]["sample_size"],
            "sample_size_in_sample": result.metrics["in_sample"]["sample_size"],
            "sample_size_out_of_sample": result.metrics["out_of_sample"]["sample_size"],
            "equity_curve": "cumulative net R ordered by exit date",
            "trade_unit": "one signal-level trade per symbol, one position at a time",
        },
        "disclaimer": "Personal use, not investment advice.",
    }
    return payload


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m signals.backtest",
        description="Deterministic Swing/Positional backtest (Yahoo adjusted daily data).",
    )
    parser.add_argument("--mode", required=True, choices=["swing", "positional"])
    parser.add_argument("--universe", default=None, help="'nifty500' (config CSV) or a CSV path")
    parser.add_argument("--start", default=None, help="YYYY or YYYY-MM-DD (default from config)")
    parser.add_argument("--end", default=None, help="YYYY or YYYY-MM-DD (default: last completed session)")
    parser.add_argument("--offline", action="store_true", help="Use cached data only; never hit the network")
    parser.add_argument("--refresh", action="store_true", help="Refetch history instead of using cache coverage")
    parser.add_argument("--config", default=None, help="Path to config.toml")
    parser.add_argument("--out-dir", default=None, help="Report output directory (default: signals/reports)")
    parser.add_argument("--no-sensitivity", action="store_true", help="Skip the in-sample sensitivity grid")
    parser.add_argument("--max-symbols", type=int, default=None, help="Development cap; recorded as a caveat in the report")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config = load_config(args.config)
    configure_logging(config.general.log_level)
    calendar = load_exchange_calendar(config, "NSE")
    start = _parse_date_arg(args.start or config.backtest.default_start)
    raw_end = args.end or config.backtest.default_end
    end = _parse_date_arg(raw_end) if raw_end else calendar.last_completed_session()
    if end > calendar.last_completed_session():
        end = calendar.last_completed_session()
    if end < start:
        print(f"ERROR: end {end} is before start {start}.", file=sys.stderr)
        return 2

    universe_arg = args.universe or config.backtest.universe_default
    try:
        history = load_historical_data(
            config,
            universe_arg,
            start=start,
            end=end,
            offline=args.offline,
            refresh=args.refresh,
            max_symbols=args.max_symbols,
            calendar=calendar,
            progress=lambda done, total, loaded: print(f"[fetch] {done}/{total} tickers checked, {loaded} ready", flush=True),
        )
    except (UniverseError, DataUnavailableError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    bench_dates = _benchmark_dates(history.nifty, start, history.fetched_to)
    if len(bench_dates) < 2:
        print("ERROR: not enough benchmark sessions to split the sample.", file=sys.stderr)
        return 2
    split_date = compute_split_date(history.nifty, start, history.fetched_to, config.backtest.split_fraction)
    # Effective run end is the last loaded completed session.
    run_end = min(history.fetched_to, history.nifty.index.max().date())
    # Recompute split if run_end differs from the original end guess.
    split_date = compute_split_date(history.nifty, start, run_end, config.backtest.split_fraction)

    print("", flush=True)
    print(SURVIVORSHIP_WARNING, flush=True)
    print("", flush=True)
    print(
        f"Universe: {len(history.requested)} requested, {len(history.loaded)} loaded, "
        f"{len(history.failed)} failed/empty. Warmup fetch {history.fetched_from} → {history.fetched_to}.",
        flush=True,
    )
    listed_after_start = sum(
        1 for f in history.frames.values() if not f.empty and f.index.min().date() > start
    )
    short_history_total = sum(1 for f in history.frames.values() if not f.empty and len(f) < 252)
    print(
        f"History coverage: {listed_after_start} symbols listed after {start}; "
        f"{short_history_total} symbols have <252 sessions in the loaded range.",
        flush=True,
    )
    print(
        f"Mode: {args.mode.upper()} | Period {start} → {run_end} | Split date {split_date} "
        f"(first {config.backtest.split_fraction:.0%} in-sample by signal date).",
        flush=True,
    )

    started = time.perf_counter()
    result = run_backtest(
        args.mode,
        history.frames,
        history.nifty,
        history.requested,
        config,
        start=start,
        end=run_end,
        calendar=calendar,
    )
    elapsed_run = time.perf_counter() - started

    sensitivity_rows: list[dict[str, Any]] = []
    sensitivity_enabled = bool(config.backtest.sensitivity.enabled and not args.no_sensitivity)
    if sensitivity_enabled:
        def _sens_progress(label: str) -> None:
            print(f"[sensitivity] {label}", flush=True)

        sensitivity_rows = run_sensitivity_grid(
            args.mode,
            history.frames,
            history.nifty,
            history.requested,
            config,
            start=start,
            split_date=split_date,
            calendar=calendar,
            signal_fn=None,
            progress=_sens_progress,
        )

    generated_at = datetime.now().astimezone()
    payload = build_report_payload(
        result,
        config,
        history,
        sensitivity_rows=sensitivity_rows,
        sensitivity_enabled=sensitivity_enabled,
        generated_at=generated_at,
        elapsed_seconds=time.perf_counter() - started,
        max_symbols=args.max_symbols,
    )
    out_dir = Path(args.out_dir) if args.out_dir else resolve_reports_dir(config)
    json_path, md_path = save_report(payload, out_dir, mode=args.mode, generated_at=generated_at)
    print("", flush=True)
    print(render_markdown(payload), flush=True)
    print(f"Report JSON: {json_path}", flush=True)
    print(f"Report Markdown: {md_path}", flush=True)
    log_event(
        logger,
        "backtest complete",
        mode=args.mode,
        trade_count=result.metrics["all"]["sample_size"],
        in_sample=result.metrics["in_sample"]["sample_size"],
        out_of_sample=result.metrics["out_of_sample"]["sample_size"],
        elapsed_seconds=round(time.perf_counter() - started, 2),
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
