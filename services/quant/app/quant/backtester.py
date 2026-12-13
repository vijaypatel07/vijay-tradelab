"""Strict look-ahead-free sequential historical backtester and strategy registry."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any, Callable, Optional, Sequence

from app.quant.charges import apply_slippage, calculate_order_charges
from app.quant.indicators import compute_ema, compute_macd, compute_rsi, compute_sma
from app.quant.metrics import compute_performance_metrics
from app.schemas.backtest import (
    BacktestRunRequest,
    BacktestRunResult,
    BacktestTradeRecord,
    RegimeBreakdown,
)
from app.schemas.common import OrderSide
from app.schemas.market import CandleBar

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")

REGIME_ORDER = ("BULL", "BEAR", "SIDEWAYS")

UNIVERSE_CAVEAT = (
    "Survivorship-bias caveat: Backtest evaluates today's surviving NSE symbols "
    "retrospectively without delisted or suspended constituents, executes next-bar "
    "open fills with modeled slippage and Indian transaction charges, and assumes "
    "continuous market liquidity."
)


def _q2(value: Decimal) -> Decimal:
    """Round a Decimal monetary value to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    """Round a Decimal price to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class _CausalIndicators:
    """Strictly causal indicator arrays aligned to a symbol's bar slice `[:t + 1]`."""

    sma50: list[Optional[Decimal]]
    ema_fast: list[Optional[Decimal]]
    ema_slow: list[Optional[Decimal]]
    sma_fast: list[Optional[Decimal]]
    sma_slow: list[Optional[Decimal]]
    bb_upper: list[Optional[Decimal]]
    bb_lower: list[Optional[Decimal]]
    rsi: list[Optional[Decimal]]
    macd: list[Optional[Decimal]]
    macd_signal: list[Optional[Decimal]]


@dataclass
class _OpenPosition:
    """Tracks an active simulated long position during a sequential backtest."""

    symbol: str
    entry_ts: datetime
    quantity: int
    entry_price: Decimal
    buy_charges: Decimal
    stop_price: Decimal
    target_price: Decimal
    per_share_risk: Decimal
    sample_split: str
    regime_label: str


StrategyEvaluator = Callable[
    [Sequence[CandleBar], _CausalIndicators, dict[str, Any], bool],
    Optional[str],
]


def _signal_ema_cross(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY on bullish fast/slow EMA cross and EXIT on bearish cross."""
    if len(history) < 2:
        return None
    f_prev, f_curr = indicators.ema_fast[-2], indicators.ema_fast[-1]
    s_prev, s_curr = indicators.ema_slow[-2], indicators.ema_slow[-1]
    if f_prev is None or f_curr is None or s_prev is None or s_curr is None:
        return None

    if not has_position and f_prev <= s_prev and f_curr > s_curr:
        return "BUY"
    if has_position and f_prev >= s_prev and f_curr < s_curr:
        return "EXIT"
    return None


def _signal_rsi_mean_reversion(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY when RSI crosses back above oversold, EXIT above exit threshold."""
    if len(history) < 2:
        return None
    r_prev, r_curr = indicators.rsi[-2], indicators.rsi[-1]
    if r_prev is None or r_curr is None:
        return None

    try:
        oversold = Decimal(str(params.get("oversold", "30")))
        exit_threshold = Decimal(
            str(params.get("exit_threshold", params.get("overbought", "60")))
        )
    except Exception as exc:
        raise ValueError("RSI oversold/exit_threshold must be valid numeric values.") from exc
    if oversold >= exit_threshold:
        raise ValueError("RSI oversold threshold must be less than exit_threshold.")

    if not has_position and r_prev <= oversold and r_curr > oversold:
        return "BUY"
    if has_position and r_curr >= exit_threshold:
        return "EXIT"
    return None


def _signal_macd_trend(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY on MACD bullish signal cross and EXIT on bearish cross."""
    if len(history) < 2:
        return None
    m_prev, m_curr = indicators.macd[-2], indicators.macd[-1]
    s_prev, s_curr = indicators.macd_signal[-2], indicators.macd_signal[-1]
    if m_prev is None or m_curr is None or s_prev is None or s_curr is None:
        return None

    require_above_zero = bool(params.get("require_above_zero", False))
    if not has_position and m_prev <= s_prev and m_curr > s_curr:
        if not require_above_zero or m_curr > ZERO:
            return "BUY"
    if has_position and m_prev >= s_prev and m_curr < s_curr:
        return "EXIT"
    return None


def _signal_breakout_20d(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY when close breaks above prior N-bar high, EXIT below prior low."""
    lookback = int(params.get("lookback", 20))
    exit_lookback = int(params.get("exit_lookback", 10))
    if lookback < 1 or exit_lookback < 1:
        raise ValueError("Breakout lookback periods must be >= 1.")

    if not has_position and len(history) >= lookback + 1:
        # Strictly exclude bar t (`history[-1]`) from the prior N-bar high window.
        prior_high = max(bar.high for bar in history[-lookback - 1 : -1])
        if history[-1].close > prior_high:
            return "BUY"

    if has_position and len(history) >= exit_lookback + 1:
        prior_low = min(bar.low for bar in history[-exit_lookback - 1 : -1])
        if history[-1].close < prior_low:
            return "EXIT"

    return None


def _signal_sma_cross(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY on bullish fast/slow SMA cross and EXIT on bearish cross."""
    if len(history) < 2:
        return None
    f_prev, f_curr = indicators.sma_fast[-2], indicators.sma_fast[-1]
    s_prev, s_curr = indicators.sma_slow[-2], indicators.sma_slow[-1]
    if f_prev is None or f_curr is None or s_prev is None or s_curr is None:
        return None

    if not has_position and f_prev <= s_prev and f_curr > s_curr:
        return "BUY"
    if has_position and f_prev >= s_prev and f_curr < s_curr:
        return "EXIT"
    return None


def _signal_bollinger_mean_reversion(
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Generate BUY when close touches/dips below lower Bollinger Band, EXIT at upper band."""
    if len(history) < 2:
        return None
    bb_low = indicators.bb_lower[-1]
    bb_up = indicators.bb_upper[-1]
    if bb_low is None or bb_up is None:
        return None

    close_curr = history[-1].close
    if not has_position and close_curr <= bb_low:
        return "BUY"
    if has_position and close_curr >= bb_up:
        return "EXIT"
    return None


STRATEGY_REGISTRY: dict[str, StrategyEvaluator] = {
    "EMA_CROSS": _signal_ema_cross,
    "SMA_CROSS": _signal_sma_cross,
    "RSI_MEAN_REVERSION": _signal_rsi_mean_reversion,
    "MACD_TREND": _signal_macd_trend,
    "BREAKOUT_20D": _signal_breakout_20d,
    "BOLLINGER_MEAN_REVERSION": _signal_bollinger_mean_reversion,
}


def evaluate_strategy_signal(
    strategy_template: str,
    history: Sequence[CandleBar],
    indicators: _CausalIndicators,
    params: dict[str, Any],
    has_position: bool,
) -> Optional[str]:
    """Dispatch signal evaluation strictly over causal `history` (`bars[:t + 1]`)."""
    evaluator = STRATEGY_REGISTRY.get(strategy_template)
    if evaluator is None:
        raise ValueError(f"Unsupported strategy template: {strategy_template}")
    return evaluator(history, indicators, params, has_position)


def _compute_bollinger_series(
    closes: Sequence[Decimal],
    period: int = 20,
    std_mult: Decimal = Decimal("2.0"),
) -> tuple[list[Optional[Decimal]], list[Optional[Decimal]]]:
    """Compute strictly causal upper and lower Bollinger Bands over `closes`."""
    upper: list[Optional[Decimal]] = []
    lower: list[Optional[Decimal]] = []
    period_d = Decimal(period)
    for idx in range(len(closes)):
        if idx + 1 < period:
            upper.append(None)
            lower.append(None)
            continue
        window = closes[idx + 1 - period : idx + 1]
        mean = sum(window, ZERO) / period_d
        variance = sum(((c - mean) ** 2 for c in window), ZERO) / period_d
        stdev = variance.sqrt() if variance > ZERO else ZERO
        upper.append(_q4(mean + std_mult * stdev))
        lower.append(_q4(mean - std_mult * stdev))
    return upper, lower


def _precompute_symbol_indicators(
    bars: Sequence[CandleBar],
    params: dict[str, Any],
) -> _CausalIndicators:
    """Precompute causal indicator arrays once per symbol without future leakage."""
    try:
        fast_ema = int(params.get("fast_period", 20))
        slow_ema = int(params.get("slow_period", 50))
        if fast_ema < 1 or slow_ema <= fast_ema:
            raise ValueError("EMA fast_period must be >= 1 and less than slow_period.")

        sma_fast_p = int(params.get("sma_fast_period", params.get("fast_period", 20)))
        sma_slow_p = int(params.get("sma_slow_period", params.get("slow_period", 50)))
        if sma_fast_p < 1 or sma_slow_p <= sma_fast_p:
            raise ValueError("SMA fast_period must be >= 1 and less than slow_period.")

        bb_period = int(params.get("bb_period", 20))
        bb_std = Decimal(str(params.get("bb_std", "2.0")))
        if bb_period < 2 or bb_std <= ZERO:
            raise ValueError("Bollinger period must be >= 2 and std > 0.")

        rsi_period = int(params.get("rsi_period", 14))
        macd_fast = int(params.get("fast", 12))
        macd_slow = int(params.get("slow", 26))
        macd_signal_p = int(params.get("signal", 9))
        if rsi_period < 2 or macd_fast < 1 or macd_slow <= macd_fast or macd_signal_p < 1:
            raise ValueError("RSI/MACD indicator periods must be positive integers.")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Backtest indicator parameters must be valid numbers.") from exc

    closes = [bar.close for bar in bars]
    sma50 = compute_sma(closes, 50)
    ema_fast = compute_ema(closes, fast_ema)
    ema_slow = compute_ema(closes, slow_ema)
    sma_fast = compute_sma(closes, sma_fast_p)
    sma_slow = compute_sma(closes, sma_slow_p)
    bb_upper, bb_lower = _compute_bollinger_series(closes, bb_period, bb_std)
    rsi = compute_rsi(closes, rsi_period)
    macd_line, macd_sig, _ = compute_macd(closes, macd_fast, macd_slow, macd_signal_p)

    return _CausalIndicators(
        sma50=sma50,
        ema_fast=ema_fast,
        ema_slow=ema_slow,
        sma_fast=sma_fast,
        sma_slow=sma_slow,
        bb_upper=bb_upper,
        bb_lower=bb_lower,
        rsi=rsi,
        macd=macd_line,
        macd_signal=macd_sig,
    )


def _slice_causal_indicators(ind: _CausalIndicators, length: int) -> _CausalIndicators:
    """Slice indicator arrays strictly up to index `length - 1` (`[:t + 1]`)."""
    return _CausalIndicators(
        sma50=ind.sma50[:length],
        ema_fast=ind.ema_fast[:length],
        ema_slow=ind.ema_slow[:length],
        sma_fast=ind.sma_fast[:length],
        sma_slow=ind.sma_slow[:length],
        bb_upper=ind.bb_upper[:length],
        bb_lower=ind.bb_lower[:length],
        rsi=ind.rsi[:length],
        macd=ind.macd[:length],
        macd_signal=ind.macd_signal[:length],
    )


def _classify_regime(
    history: Sequence[CandleBar],
    sma50: Sequence[Optional[Decimal]],
) -> str:
    """Classify market regime at bar `t` using close vs rising/falling SMA50."""
    if len(history) < 2 or len(sma50) < 2:
        return "SIDEWAYS"
    curr_sma = sma50[-1]
    prev_sma = sma50[-2]
    if curr_sma is None or prev_sma is None:
        return "SIDEWAYS"

    curr_close = history[-1].close
    if curr_close > curr_sma and curr_sma > prev_sma:
        return "BULL"
    if curr_close < curr_sma and curr_sma < prev_sma:
        return "BEAR"
    return "SIDEWAYS"


def _normalize_symbol_bars(
    request: BacktestRunRequest,
    bars_by_symbol: dict[str, list[CandleBar]],
) -> dict[str, list[CandleBar]]:
    """Filter, sort, and deduplicate candle bars within `[start_date, end_date]`."""
    lookup = {k.strip().upper(): v for k, v in bars_by_symbol.items()}
    normalized: dict[str, list[CandleBar]] = {}

    for raw_sym in request.symbols:
        sym = raw_sym.strip().upper()
        raw_bars = lookup.get(sym) or bars_by_symbol.get(raw_sym) or []
        by_ts: dict[datetime, CandleBar] = {}
        for bar in raw_bars:
            bar_date = bar.ts.date()
            if request.start_date <= bar_date <= request.end_date:
                by_ts[bar.ts] = bar
        if by_ts:
            normalized[sym] = [by_ts[ts] for ts in sorted(by_ts.keys())]

    return normalized


def _build_regime_breakdown(trades: Sequence[BacktestTradeRecord]) -> list[RegimeBreakdown]:
    """Aggregate trade count, win rate, and net P&L across BULL, BEAR, and SIDEWAYS."""
    grouped: dict[str, list[BacktestTradeRecord]] = {reg: [] for reg in REGIME_ORDER}
    for trade in trades:
        grouped.setdefault(trade.regime_label, []).append(trade)

    breakdown: list[RegimeBreakdown] = []
    for regime in REGIME_ORDER:
        items = grouped.get(regime, [])
        count = len(items)
        if count == 0:
            breakdown.append(
                RegimeBreakdown(
                    regime=regime,
                    trades=0,
                    win_rate_pct=Decimal("0.00"),
                    net_pnl=Decimal("0.00"),
                )
            )
            continue
        wins = sum(1 for item in items if item.net_pnl > ZERO)
        win_rate = _q2((Decimal(wins) / Decimal(count)) * HUNDRED)
        net_pnl = _q2(sum((item.net_pnl for item in items), ZERO))
        breakdown.append(
            RegimeBreakdown(
                regime=regime,
                trades=count,
                win_rate_pct=win_rate,
                net_pnl=net_pnl,
            )
        )
    return breakdown


def _close_position(
    position: _OpenPosition,
    exit_ref_price: Decimal,
    exit_ts: datetime,
    exit_reason: str,
    request: BacktestRunRequest,
) -> tuple[BacktestTradeRecord, Decimal]:
    """Close an open position with SELL slippage and Indian charges; return trade & cash credit."""
    exit_fill, _ = apply_slippage(exit_ref_price, OrderSide.SELL, request.slippage_bps)
    qty_d = Decimal(position.quantity)
    exit_turnover = _q2(qty_d * exit_fill)
    sell_charges_model = calculate_order_charges(
        turnover=exit_turnover,
        side=OrderSide.SELL,
        charge_profile=request.charge_profile,
    )
    sell_charges = sell_charges_model.total
    cash_credit = _q2(exit_turnover - sell_charges)

    gross_pnl = _q2((exit_fill - position.entry_price) * qty_d)
    total_costs = _q2(position.buy_charges + sell_charges)
    net_pnl = _q2(gross_pnl - total_costs)

    total_risk = position.per_share_risk * qty_d
    r_multiple = _q2(net_pnl / total_risk) if total_risk > ZERO else Decimal("0.00")

    record = BacktestTradeRecord(
        symbol=position.symbol,
        side="BUY",
        entry_ts=position.entry_ts,
        exit_ts=exit_ts,
        quantity=qty_d,
        entry_price=position.entry_price,
        exit_price=exit_fill,
        gross_pnl=gross_pnl,
        total_costs=total_costs,
        net_pnl=net_pnl,
        r_multiple=r_multiple,
        sample_split=position.sample_split,
        regime_label=position.regime_label,
        exit_reason=exit_reason,
    )
    return record, cash_credit


def run_backtest(
    request: BacktestRunRequest,
    bars_by_symbol: dict[str, list[CandleBar]],
    data_source: str = "NSE_INDIA",
) -> BacktestRunResult:
    """Execute a strict look-ahead-free sequential backtest across NSE symbols.

    Execution guarantees:
    - Signal generation iterates `for t in range(len(timeline) - 1)` and receives
      ONLY `bars[:t + 1]`.
    - Entry/exit orders triggered at bar `t` execute strictly at `bars[t + 1].open`
      with `slippage_bps` and `calculate_order_charges`.
    - Intra-bar stop-loss vs target checks on bar `t + 1` evaluate stop-loss first
      conservatively if both thresholds lie inside `[low, high]`.
    - Splits performance into In-Sample and Out-of-Sample windows plus Regime breakdown.
    """
    if request.start_date > request.end_date:
        raise ValueError("start_date must be on or before end_date.")
    if request.strategy_template not in STRATEGY_REGISTRY:
        raise ValueError(f"Unsupported strategy_template: {request.strategy_template}")

    initial_capital = _q2(request.initial_capital)
    sym_bars = _normalize_symbol_bars(request, bars_by_symbol)
    active_symbols = [sym for sym in sym_bars if len(sym_bars[sym]) >= 2]

    timeline = sorted({bar.ts for sym in active_symbols for bar in sym_bars[sym]})
    if len(timeline) < 2:
        empty_metrics, empty_curve = compute_performance_metrics(
            trade_pnls=[],
            total_costs_list=[],
            initial_capital=initial_capital,
            equity_series=[],
            timeframe=request.timeframe,
        )
        return BacktestRunResult(
            id=str(uuid.uuid4()),
            run_name=request.run_name,
            strategy_template=request.strategy_template,
            symbols=list(request.symbols),
            timeframe=request.timeframe,
            start_date=request.start_date,
            end_date=request.end_date,
            in_sample_cutoff=None,
            initial_capital=initial_capital,
            slippage_bps=request.slippage_bps,
            charge_profile=request.charge_profile,
            metrics=empty_metrics,
            in_sample_metrics=empty_metrics,
            out_of_sample_metrics=empty_metrics,
            regime_breakdown=_build_regime_breakdown([]),
            equity_curve=empty_curve,
            trades=[],
            universe_caveat=UNIVERSE_CAVEAT,
            data_source=data_source,
            created_at=datetime.now(timezone.utc),
        )

    n_steps = len(timeline)
    split_idx = int(
        (Decimal(n_steps) * request.in_sample_ratio).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )
    if request.in_sample_ratio < ONE:
        split_idx = max(1, min(n_steps - 1, split_idx))
    else:
        split_idx = n_steps
    cutoff_ts = timeline[split_idx - 1]
    in_sample_cutoff: Optional[date] = cutoff_ts.date()

    indicators_by_sym = {
        sym: _precompute_symbol_indicators(sym_bars[sym], request.params)
        for sym in active_symbols
    }
    ts_to_idx = {
        sym: {bar.ts: idx for idx, bar in enumerate(sym_bars[sym])}
        for sym in active_symbols
    }
    last_known_idx: dict[str, int] = {sym: -1 for sym in active_symbols}
    for sym in active_symbols:
        if timeline[0] in ts_to_idx[sym]:
            last_known_idx[sym] = ts_to_idx[sym][timeline[0]]

    cash = initial_capital
    open_positions: dict[str, _OpenPosition] = {}
    pending_exits: dict[str, bool] = {}
    pending_buys: dict[str, str] = {}
    trades: list[BacktestTradeRecord] = []
    equity_series: list[tuple[datetime, Decimal]] = [(timeline[0], initial_capital)]

    def _current_equity() -> Decimal:
        open_mv = sum(
            (
                Decimal(pos.quantity) * sym_bars[sym][last_known_idx[sym]].close
                for sym, pos in open_positions.items()
                if last_known_idx[sym] >= 0
            ),
            ZERO,
        )
        return _q2(cash + open_mv)

    for t in range(len(timeline) - 1):
        ts_t = timeline[t]
        ts_next = timeline[t + 1]

        # 1. Evaluate signals strictly on history up to bar t (`bars[:k + 1]`).
        for sym in active_symbols:
            k = ts_to_idx[sym].get(ts_t)
            if k is None:
                continue
            history_t = sym_bars[sym][: k + 1]
            ind_t = _slice_causal_indicators(indicators_by_sym[sym], k + 1)
            has_pos = sym in open_positions
            signal = evaluate_strategy_signal(
                strategy_template=request.strategy_template,
                history=history_t,
                indicators=ind_t,
                params=request.params,
                has_position=has_pos,
            )
            if signal == "EXIT" and has_pos:
                pending_exits[sym] = True
                pending_buys.pop(sym, None)
            elif signal == "BUY" and not has_pos:
                pending_buys[sym] = _classify_regime(history_t, ind_t.sma50)

        # 2. Execute exits queued from bar t at bar t + 1 open before entries.
        for sym in active_symbols:
            next_idx = ts_to_idx[sym].get(ts_next)
            if next_idx is None:
                continue
            bar_next = sym_bars[sym][next_idx]
            last_known_idx[sym] = next_idx

            if pending_exits.pop(sym, False) and sym in open_positions:
                pos = open_positions.pop(sym)
                trade_rec, credit = _close_position(
                    position=pos,
                    exit_ref_price=bar_next.open,
                    exit_ts=bar_next.ts,
                    exit_reason="SIGNAL_EXIT",
                    request=request,
                )
                cash = _q2(cash + credit)
                trades.append(trade_rec)

        # 3. Execute entries queued from bar t at bar t + 1 open.
        for sym in active_symbols:
            if sym not in pending_buys or sym in open_positions:
                continue
            next_idx = ts_to_idx[sym].get(ts_next)
            if next_idx is None:
                continue
            bar_next = sym_bars[sym][next_idx]
            regime_label = pending_buys.pop(sym)

            equity_now = _current_equity()
            alloc_budget = min(
                cash,
                _q2(equity_now * request.position_size_pct / HUNDRED),
            )
            if alloc_budget <= ZERO or bar_next.open <= ZERO:
                continue

            entry_fill, _ = apply_slippage(
                bar_next.open, OrderSide.BUY, request.slippage_bps
            )
            qty = int((alloc_budget / entry_fill).to_integral_value(rounding=ROUND_FLOOR))
            while qty > 0:
                turnover = _q2(Decimal(qty) * entry_fill)
                buy_charges_model = calculate_order_charges(
                    turnover=turnover,
                    side=OrderSide.BUY,
                    charge_profile=request.charge_profile,
                )
                total_debit = _q2(turnover + buy_charges_model.total)
                if total_debit <= cash:
                    cash = _q2(cash - total_debit)
                    stop_price = _q4(
                        entry_fill * (ONE - (request.stop_loss_pct / HUNDRED))
                    )
                    target_price = _q4(
                        entry_fill * (ONE + (request.target_pct / HUNDRED))
                    )
                    per_share_risk = max(FOUR_DP, entry_fill - stop_price)
                    sample_split = (
                        "IN_SAMPLE" if bar_next.ts <= cutoff_ts else "OUT_OF_SAMPLE"
                    )
                    open_positions[sym] = _OpenPosition(
                        symbol=sym,
                        entry_ts=bar_next.ts,
                        quantity=qty,
                        entry_price=entry_fill,
                        buy_charges=buy_charges_model.total,
                        stop_price=stop_price,
                        target_price=target_price,
                        per_share_risk=per_share_risk,
                        sample_split=sample_split,
                        regime_label=regime_label,
                    )
                    break
                qty -= 1

        # 4. Conservative intra-bar Stop-Loss then Target check on bar t + 1.
        for sym in list(open_positions.keys()):
            next_idx = ts_to_idx[sym].get(ts_next)
            if next_idx is None:
                continue
            bar_next = sym_bars[sym][next_idx]
            pos = open_positions[sym]

            sl_hit = bar_next.low <= pos.stop_price
            tgt_hit = bar_next.high >= pos.target_price
            if sl_hit:
                exit_ref = (
                    bar_next.open if bar_next.open <= pos.stop_price else pos.stop_price
                )
                open_positions.pop(sym)
                trade_rec, credit = _close_position(
                    position=pos,
                    exit_ref_price=exit_ref,
                    exit_ts=bar_next.ts,
                    exit_reason="STOP_LOSS",
                    request=request,
                )
                cash = _q2(cash + credit)
                trades.append(trade_rec)
            elif tgt_hit:
                exit_ref = (
                    bar_next.open if bar_next.open >= pos.target_price else pos.target_price
                )
                open_positions.pop(sym)
                trade_rec, credit = _close_position(
                    position=pos,
                    exit_ref_price=exit_ref,
                    exit_ts=bar_next.ts,
                    exit_reason="TARGET",
                    request=request,
                )
                cash = _q2(cash + credit)
                trades.append(trade_rec)

        # 5. Force-close any remaining open positions at the final bar's close.
        if t == len(timeline) - 2 and open_positions:
            for sym in list(open_positions.keys()):
                pos = open_positions.pop(sym)
                last_bar = sym_bars[sym][last_known_idx[sym]]
                trade_rec, credit = _close_position(
                    position=pos,
                    exit_ref_price=last_bar.close,
                    exit_ts=last_bar.ts,
                    exit_reason="END_OF_BACKTEST",
                    request=request,
                )
                cash = _q2(cash + credit)
                trades.append(trade_rec)

        equity_series.append((ts_next, _current_equity()))

    overall_metrics, equity_curve = compute_performance_metrics(
        trade_pnls=[t.net_pnl for t in trades],
        total_costs_list=[t.total_costs for t in trades],
        initial_capital=initial_capital,
        equity_series=equity_series,
        timeframe=request.timeframe,
    )

    is_trades = [t for t in trades if t.sample_split == "IN_SAMPLE"]
    oos_trades = [t for t in trades if t.sample_split == "OUT_OF_SAMPLE"]

    is_equity_series = equity_series[:split_idx]
    is_metrics, _ = compute_performance_metrics(
        trade_pnls=[t.net_pnl for t in is_trades],
        total_costs_list=[t.total_costs for t in is_trades],
        initial_capital=initial_capital,
        equity_series=is_equity_series,
        timeframe=request.timeframe,
    )

    if split_idx < len(equity_series):
        oos_initial = equity_series[split_idx - 1][1]
        oos_equity_series = equity_series[split_idx - 1 :]
    else:
        oos_initial = is_metrics.final_equity
        oos_equity_series = []

    oos_metrics, _ = compute_performance_metrics(
        trade_pnls=[t.net_pnl for t in oos_trades],
        total_costs_list=[t.total_costs for t in oos_trades],
        initial_capital=oos_initial,
        equity_series=oos_equity_series,
        timeframe=request.timeframe,
    )

    return BacktestRunResult(
        id=str(uuid.uuid4()),
        run_name=request.run_name,
        strategy_template=request.strategy_template,
        symbols=list(request.symbols),
        timeframe=request.timeframe,
        start_date=request.start_date,
        end_date=request.end_date,
        in_sample_cutoff=in_sample_cutoff,
        initial_capital=initial_capital,
        slippage_bps=request.slippage_bps,
        charge_profile=request.charge_profile,
        metrics=overall_metrics,
        in_sample_metrics=is_metrics,
        out_of_sample_metrics=oos_metrics,
        regime_breakdown=_build_regime_breakdown(trades),
        equity_curve=equity_curve,
        trades=trades,
        universe_caveat=UNIVERSE_CAVEAT,
        data_source=data_source,
        created_at=datetime.now(timezone.utc),
    )
