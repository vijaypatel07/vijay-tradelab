"""Swing strategy (2-15 sessions): trend, strength, pullback/breakout, plan."""

from __future__ import annotations

import math
from datetime import datetime, time

import numpy as np
import pandas as pd

from ..calendar import IST
from ..confidence import compute_confidence
from ..config import SignalConfig
from ..models import CoreSignal, EvaluationContext
from ..prepared import PreparedSymbol
from ..trade_plan import trade_plan
from ._common import (
    assess_results,
    build_data_checks,
    dedupe_flags,
    downgrade_regime_fallback,
    finite,
    fnum,
    make_item,
    nearest_resistance,
    numeric_volume_ratio,
    proximity_test,
    short_summary,
    universe_flags,
    volume_ratio,
)


def swing_screen(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> bool:
    """Cheap necessary-condition gate used by the backtester.

    Returns ``True`` for every bar where :func:`evaluate_swing` can return BUY.
    It is deliberately a superset (it does not check plans or known results, and
    treats a missing regime as potentially allowed); the full evaluator is still
    called for any bar that passes.
    """
    d, w = prep.d, prep.w
    s = config.swing
    if pos < 0 or pos >= len(d.close):
        return False
    as_of = d.dates[pos].date()
    wpos = prep.weekly_pos_for(as_of)
    if wpos is None or wpos >= len(w.close):
        return False
    weekly_close = float(w.close[wpos])
    weekly_ema = float(w.ema_slow[wpos])
    if not (finite(weekly_close) and finite(weekly_ema) and weekly_close > weekly_ema):
        return False
    close = float(d.close[pos])
    ema_fast = float(d.ema_fast[pos])
    ema_slow = float(d.ema_slow[pos])
    adx = float(d.adx[pos])
    if not (
        finite(close)
        and finite(ema_slow)
        and close > ema_slow
        and finite(ema_fast)
        and ema_fast > ema_slow
        and finite(adx)
        and adx > s.adx_min
    ):
        return False
    if context.regime is not None and not context.regime.allow_new_buy:
        return False
    threshold = 100.0 - float(s.rs_top_pct)
    universe_rank_ok = (
        context.universe_status == "member"
        and context.swing_rs_pct is not None
        and finite(context.swing_rs_pct)
    )
    if universe_rank_ok:
        if not (float(context.swing_rs_pct) >= threshold):  # type: ignore[arg-type]
            return False
    else:
        excess = context.fallback_excess_6m
        if not (finite(excess) and float(excess) > 0.0):  # type: ignore[arg-type]
            return False
    v_ratio = volume_ratio(prep, pos)
    breakout_level = float(d.breakout_high[pos])
    if (
        finite(breakout_level)
        and close > breakout_level
        and finite(v_ratio)
        and v_ratio >= s.breakout_volume_factor
    ):
        return True  # Setup B qualified
    # Setup A qualified: proximity, RSI dip, RSI turn, volume contraction, trigger.
    prev_high = float(d.high[pos - 1]) if pos >= 1 else float("nan")
    if not (finite(prev_high) and close > prev_high):
        return False
    if not (finite(v_ratio) and v_ratio < s.pullback_volume_factor):
        return False
    rsi = float(d.rsi[pos])
    prev_rsi = float(d.rsi[pos - 1]) if pos >= 1 else float("nan")
    if not (finite(rsi) and finite(prev_rsi) and rsi > prev_rsi):
        return False
    rsi_lb = int(s.rsi_dip_lookback)
    if pos - rsi_lb + 1 < 0:
        return False
    min_rsi = float(np.min(d.rsi[pos - rsi_lb + 1 : pos + 1]))
    if not (finite(min_rsi) and min_rsi <= s.rsi_dip_level):
        return False
    atr = float(d.atr[pos])
    pb = int(s.pullback_lookback)
    if pos - pb + 1 < 0 or not (finite(atr) and atr > 0):
        return False
    low_value = float(np.min(d.low[pos - pb + 1 : pos + 1]))
    distance = min(abs(low_value - ema_fast), abs(low_value - ema_slow))
    return distance <= float(s.pullback_atr_band) * atr


def swing_candidate_mask(
    prep: PreparedSymbol,
    config: SignalConfig,
    *,
    regime_allow: np.ndarray,
    universe_rank_ok: np.ndarray,
    rs_pct: np.ndarray,
    fallback_excess: np.ndarray,
) -> np.ndarray:
    """Vectorized superset of :func:`evaluate_swing` BUY bars (backtest only)."""
    d, w = prep.d, prep.w
    s = config.swing
    n = len(d.close)
    if n == 0:
        return np.zeros(0, dtype=bool)
    wpos = prep.weekly_positions()
    wpos_ok = wpos >= 0
    idx = np.where(wpos_ok, wpos, 0)
    with np.errstate(invalid="ignore"):
        w_close = np.where(wpos_ok, w.close[idx], np.nan)
        w_ema = np.where(wpos_ok, w.ema_slow[idx], np.nan)
    weekly_ok = np.isfinite(w_close) & np.isfinite(w_ema) & (w_close > w_ema)
    close = d.close
    ema_fast = d.ema_fast
    ema_slow = d.ema_slow
    adx = d.adx
    atr = d.atr
    trend = (
        np.isfinite(close)
        & np.isfinite(ema_slow)
        & (close > ema_slow)
        & np.isfinite(ema_fast)
        & (ema_fast > ema_slow)
        & np.isfinite(adx)
        & (adx > s.adx_min)
    )
    threshold = 100.0 - float(s.rs_top_pct)
    rank_ok = np.asarray(universe_rank_ok, dtype=bool)
    rs = np.asarray(rs_pct, dtype=float)
    excess = np.asarray(fallback_excess, dtype=float)
    strength = np.where(
        rank_ok,
        np.isfinite(rs) & (rs >= threshold),
        np.isfinite(excess) & (excess > 0.0),
    )
    v_ratio = numeric_volume_ratio(prep)
    breakout = d.breakout_high
    setup_b = (
        np.isfinite(breakout)
        & (close > breakout)
        & np.isfinite(v_ratio)
        & (v_ratio >= s.breakout_volume_factor)
    )
    prev_high = np.r_[np.nan, d.high[:-1]]
    trigger_a = np.isfinite(prev_high) & (close > prev_high)
    rsi = d.rsi
    prev_rsi = np.r_[np.nan, rsi[:-1]]
    rsi_turn = np.isfinite(rsi) & np.isfinite(prev_rsi) & (rsi > prev_rsi)
    rsi_lb = int(s.rsi_dip_lookback)
    rsi_min = pd.Series(rsi).rolling(rsi_lb, min_periods=rsi_lb).min().to_numpy(dtype=float)
    rsi_dip = np.isfinite(rsi_min) & (rsi_min <= s.rsi_dip_level)
    pullback_vol = np.isfinite(v_ratio) & (v_ratio < s.pullback_volume_factor)
    pb = int(s.pullback_lookback)
    low_min = pd.Series(d.low).rolling(pb, min_periods=pb).min().to_numpy(dtype=float)
    distance = np.minimum(np.abs(low_min - ema_fast), np.abs(low_min - ema_slow))
    prox = (
        np.isfinite(low_min)
        & np.isfinite(atr)
        & (atr > 0)
        & np.isfinite(ema_fast)
        & np.isfinite(ema_slow)
        & (distance <= float(s.pullback_atr_band) * atr)
    )
    setup_a = prox & rsi_dip & rsi_turn & pullback_vol & trigger_a
    return (
        weekly_ok
        & trend
        & strength
        & np.asarray(regime_allow, dtype=bool)
        & (setup_a | setup_b)
    )


def evaluate_swing(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> CoreSignal:
    d, w = prep.d, prep.w
    s = config.swing
    cf = config.confidence
    if pos < 0 or pos >= len(d.close):
        raise IndexError(f"Position {pos} out of range for {prep.symbol}.")

    as_of = d.dates[pos].date()
    close = float(d.close[pos])
    high = float(d.high[pos])
    low = float(d.low[pos])
    volume = float(d.volume[pos])
    flags: list[str] = list(context.all_flags()) + universe_flags(context)
    if prep.calendar.is_partial_for(as_of):
        flags.append("holiday_calendar_partial")
    if not context.earnings.known:
        flags.append("results_calendar_unknown")

    wpos = prep.weekly_pos_for(as_of)
    if wpos is None:
        flags.append("weekly_data_insufficient")

    def wval(arr: np.ndarray) -> float:
        return float(arr[wpos]) if wpos is not None and wpos < len(arr) else float("nan")

    weekly_close = wval(w.close)
    weekly_ema_slow = wval(w.ema_slow)
    weekly_date = w.dates[wpos].date() if wpos is not None else None

    ema_fast = float(d.ema_fast[pos])
    ema_slow = float(d.ema_slow[pos])
    atr = float(d.atr[pos])
    rsi = float(d.rsi[pos])
    adx = float(d.adx[pos])
    prev_rsi = float(d.rsi[pos - 1]) if pos >= 1 else float("nan")
    prev_high = float(d.high[pos - 1]) if pos >= 1 else float("nan")
    high_52 = float(d.high_lookback[pos])
    vol_avg = float(d.vol_avg_prior[pos])

    essential = (ema_fast, ema_slow, atr, rsi, adx, high_52, vol_avg)
    if any(not finite(x) for x in essential) or wpos is None or not finite(weekly_close) or not finite(weekly_ema_slow):
        flags.append("insufficient_history")

    # --- Trend ------------------------------------------------------------
    trend_items = [
        make_item(
            "trend_weekly_above_slow",
            "trend",
            f"Weekly close > {s.weekly_ema_length}-week EMA",
            finite(weekly_close) and finite(weekly_ema_slow) and weekly_close > weekly_ema_slow,
            f"Weekly close {fnum(weekly_close)} vs {s.weekly_ema_length}w EMA {fnum(weekly_ema_slow)}"
            + (f" ({weekly_date.isoformat()})" if weekly_date else ""),
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
        make_item(
            "trend_close_above_slow",
            "trend",
            f"Close > EMA{s.slow_ema_length}",
            finite(close) and finite(ema_slow) and close > ema_slow,
            f"Close {fnum(close)} vs EMA{s.slow_ema_length} {fnum(ema_slow)}",
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
        make_item(
            "trend_fast_above_slow",
            "trend",
            f"EMA{s.fast_ema_length} > EMA{s.slow_ema_length}",
            finite(ema_fast) and finite(ema_slow) and ema_fast > ema_slow,
            f"EMA{s.fast_ema_length} {fnum(ema_fast)} vs EMA{s.slow_ema_length} {fnum(ema_slow)}",
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
        make_item(
            "trend_adx",
            "trend",
            f"ADX{s.adx_period} > {s.adx_min:g}",
            finite(adx) and adx > s.adx_min,
            f"ADX{s.adx_period} {fnum(adx)} vs > {s.adx_min:g}",
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
    ]
    broken_trend = bool(
        finite(weekly_close) and finite(weekly_ema_slow) and finite(ema_slow)
        and weekly_close < weekly_ema_slow and close < ema_slow
    )

    # --- Strength ---------------------------------------------------------
    threshold = 100.0 - float(s.rs_top_pct)
    universe_rank_ok = (
        context.universe_status == "member"
        and context.swing_rs_pct is not None
        and finite(context.swing_rs_pct)
    )
    if universe_rank_ok:
        strength_passed = float(context.swing_rs_pct) >= threshold  # type: ignore[arg-type]
        strength_detail = (
            f"6-month return percentile {fnum(context.swing_rs_pct, 1)} vs >= {fnum(threshold, 1)} (Nifty 500)."
        )
    else:
        flags.append("universe_fallback")
        excess = context.fallback_excess_6m
        strength_passed = finite(excess) and float(excess) > 0.0  # type: ignore[arg-type]
        strength_detail = (
            f"Universe rank unavailable; 6-month excess return vs Nifty {float(excess) * 100:+.2f}% vs > 0%."
            if finite(excess)
            else "Universe rank and Nifty-relative fallback return unavailable."
        )
    strength_item = make_item(
        "strength_6m",
        "strength",
        f"6-month return in top {s.rs_top_pct:g}% of universe",
        strength_passed,
        strength_detail,
        mandatory=True,
        weight=cf.strength_weight_each,
    )

    # --- Setup A: pullback -------------------------------------------------
    prox_ok, prox_dist, prox_detail, _ = proximity_test(
        prep, pos, s.pullback_lookback, s.pullback_atr_band, config
    )
    if pos - s.rsi_dip_lookback + 1 >= 0:
        min_rsi = float(np.min(d.rsi[pos - s.rsi_dip_lookback + 1 : pos + 1]))
    else:
        min_rsi = float("nan")
    rsi_dip_ok = finite(min_rsi) and min_rsi <= s.rsi_dip_level
    rsi_turn_ok = finite(rsi) and finite(prev_rsi) and rsi > prev_rsi
    v_ratio = volume_ratio(prep, pos)
    pullback_volume_ok = finite(v_ratio) and v_ratio < s.pullback_volume_factor
    trigger_a_ok = finite(prev_high) and close > prev_high

    setup_a = [
        make_item(
            "setup_a_proximity",
            "setup",
            f"Recent low within {s.pullback_atr_band:g} ATR of EMA{s.fast_ema_length}/EMA{s.slow_ema_length}",
            prox_ok,
            prox_detail,
        ),
        make_item(
            "setup_a_rsi_dip",
            "setup",
            f"RSI{s.rsi_period} dipped <= {s.rsi_dip_level:g}",
            rsi_dip_ok,
            f"Lowest RSI{s.rsi_period} over last {s.rsi_dip_lookback} sessions {fnum(min_rsi)} vs <= {s.rsi_dip_level:g}",
        ),
        make_item(
            "setup_a_rsi_turn",
            "setup",
            f"RSI{s.rsi_period} turned up",
            rsi_turn_ok,
            f"RSI {fnum(prev_rsi)} -> {fnum(rsi)}",
        ),
        make_item(
            "setup_a_pullback_volume",
            "setup",
            "Pullback volume below 20-day average",
            pullback_volume_ok,
            f"Volume ratio {fnum(v_ratio)} vs < {s.pullback_volume_factor:g}× prior {s.volume_avg_days}-day average",
        ),
        make_item(
            "setup_a_trigger",
            "setup",
            "Entry trigger: close > previous day's high",
            trigger_a_ok,
            f"Close {fnum(close)} vs prior high {fnum(prev_high)}",
        ),
    ]

    # --- Setup B: breakout -------------------------------------------------
    breakout_level = float(d.breakout_high[pos])
    breakout_ok = finite(breakout_level) and close > breakout_level
    breakout_volume_ok = finite(v_ratio) and v_ratio >= s.breakout_volume_factor
    setup_b = [
        make_item(
            "setup_b_breakout",
            "setup",
            f"Close > prior {s.breakout_lookback}-day high",
            breakout_ok,
            f"Close {fnum(close)} vs prior {s.breakout_lookback}-day high {fnum(breakout_level)}",
        ),
        make_item(
            "setup_b_volume",
            "setup",
            f"Volume >= {s.breakout_volume_factor:g}× 20-day average",
            breakout_volume_ok,
            f"Volume ratio {fnum(v_ratio)} vs >= {s.breakout_volume_factor:g}× prior {s.volume_avg_days}-day average",
        ),
    ]

    a_passed = sum(1 for i in setup_a if i.passed)
    b_passed = sum(1 for i in setup_b if i.passed)
    a_ratio = a_passed / len(setup_a)
    b_ratio = b_passed / len(setup_b)
    a_qualified = a_passed == len(setup_a)
    b_qualified = b_passed == len(setup_b)
    if b_qualified:
        chosen, qualified = "B", True
    elif a_qualified:
        chosen, qualified = "A", True
    elif b_ratio >= a_ratio:
        chosen, qualified = "B", False
    else:
        chosen, qualified = "A", False
    chosen_items = setup_b if chosen == "B" else setup_a
    trigger_level = breakout_level if chosen == "B" else prev_high

    # --- Regime and results ------------------------------------------------
    regime = context.regime or downgrade_regime_fallback(as_of, config)
    regime_item = make_item(
        "regime_gate",
        "regime",
        "Market regime allows new BUY",
        regime.allow_new_buy,
        regime.explanation,
        mandatory=True,
        weight=cf.regime_weight,
    )
    res = assess_results(
        context,
        as_of,
        prep.calendar,
        enabled=s.results_blackout_enabled,
        blackout_days=s.results_blackout_days,
        config=config,
    )

    # --- Trade plan --------------------------------------------------------
    stop_raw: float | None = None
    resistance: float | None = None
    plan_res = None
    if qualified:
        stop_low = float(d.stop_low[pos])
        if finite(stop_low) and finite(atr):
            stop_raw = stop_low - s.stop_atr_buffer * atr
        resistance = nearest_resistance(prep, pos, close, config)
        plan_res = trade_plan(
            mode="swing",
            entry_ref=close,
            stop_raw=stop_raw,
            atr=atr,
            avg_volume=vol_avg,
            resistance=resistance,
            capital=config.general.capital_inr,
            config=config,
            setup=chosen,
        )
    plan_valid = plan_res is not None and plan_res.plan is not None
    if plan_valid and plan_res is not None and plan_res.plan is not None:
        plan_detail = "Valid trade plan constructed; levels are shown only when status is BUY."
    elif plan_res is not None:
        plan_detail = plan_res.detail
    else:
        plan_detail = "No qualified setup to build a trade plan."
    plan_item = make_item(
        "plan_valid",
        "plan",
        "Valid trade plan",
        plan_valid,
        plan_detail,
        mandatory=True,
        weight=cf.plan_weight,
    )

    # --- Optional quality and data checks ---------------------------------
    adx_strong = finite(adx) and adx > s.adx_strong_min
    rs_strong_threshold = 100.0 - float(s.rs_strong_top_pct)
    rs_strong = universe_rank_ok and float(context.swing_rs_pct) >= rs_strong_threshold  # type: ignore[arg-type]
    if chosen == "B":
        setup_quality = finite(v_ratio) and v_ratio >= s.volume_strong_factor
        setup_quality_detail = (
            f"Volume ratio {fnum(v_ratio)} vs >= {s.volume_strong_factor:g}× (strong expansion)."
        )
    else:
        setup_quality = finite(v_ratio) and v_ratio <= s.pullback_volume_strong_factor
        setup_quality_detail = (
            f"Pullback volume ratio {fnum(v_ratio)} vs <= {s.pullback_volume_strong_factor:g}× "
            f"(strong contraction; proximity {fnum(prox_dist)})."
        )
    quality_checks = [
        make_item(
            "quality_adx_strong",
            "quality",
            f"ADX > {s.adx_strong_min:g} (strong trend)",
            adx_strong,
            f"ADX {fnum(adx)} vs > {s.adx_strong_min:g}",
            mandatory=False,
            weight=cf.quality_weight_each,
        ),
        make_item(
            "quality_rs_tier",
            "quality",
            f"6-month return in top {s.rs_strong_top_pct:g}%",
            rs_strong,
            f"Percentile {fnum(context.swing_rs_pct, 1)} vs >= {fnum(rs_strong_threshold, 1)}"
            if universe_rank_ok
            else "Universe rank unavailable (fallback).",
            mandatory=False,
            weight=cf.quality_weight_each,
        ),
        make_item(
            "quality_setup_volume",
            "quality",
            "Strong volume/contraction quality",
            setup_quality,
            setup_quality_detail,
            mandatory=False,
            weight=cf.quality_weight_each,
        ),
        make_item(
            "quality_breadth_strong",
            "quality",
            f"Breadth >= {config.regime.breadth_strong_pct:g}%",
            bool(regime.breadth_available)
            and regime.breadth_pct is not None
            and regime.breadth_pct >= config.regime.breadth_strong_pct,
            f"Breadth {fnum(regime.breadth_pct, 1)}% vs >= {config.regime.breadth_strong_pct:g}%",
            mandatory=False,
            weight=cf.quality_weight_each,
        ),
    ]
    flags_tuple = dedupe_flags(flags)
    data_checks = build_data_checks(
        context, regime, flags_tuple, universe_rank_ok=universe_rank_ok, config=config
    )

    mandatory_items = [
        *trend_items,
        strength_item,
        *chosen_items,
        regime_item,
        *([res.item] if res.item is not None else []),
        plan_item,
    ]
    checklist = tuple([*mandatory_items, *quality_checks, *data_checks])
    all_mandatory_pass = all(item.passed for item in checklist if item.mandatory)

    if broken_trend:
        status = "AVOID"
    elif all_mandatory_pass:
        status = "BUY"
    else:
        status = "WAIT"

    confidence = compute_confidence(
        trend_checks=trend_items,
        strength_checks=[strength_item],
        setup_variants={"A": setup_a, "B": setup_b},
        chosen_setup=chosen,
        regime_passed=regime.allow_new_buy,
        plan_valid=plan_valid,
        results_enabled=s.results_blackout_enabled,
        results_score=(res.score if res.known else 0.0),
        quality_checks=quality_checks,
        data_checks=data_checks,
        config=config,
    )

    if status == "BUY":
        summary = (
            f"Swing BUY — Setup {chosen} confirmed with a valid plan "
            f"(rule confidence {confidence}%)."
        )
    elif status == "AVOID":
        summary = (
            "Swing AVOID — primary trend is broken: weekly close is below the "
            f"{s.weekly_ema_length}-week EMA and daily close is below EMA{s.slow_ema_length}."
        )
    else:
        reasons: list[str] = []
        if not regime.allow_new_buy:
            reasons.append(f"market regime veto ({regime.explanation})")
        if res.enabled and res.known and res.blocked:
            reasons.append(res.detail)
        if qualified and plan_res is not None and plan_res.plan is None:
            reasons.append(f"trade plan rejected: {plan_res.detail}")
        if not qualified:
            failed_setup = [i for i in chosen_items if not i.passed]
            failed_other = [i for i in (*trend_items, strength_item) if not i.passed]
            if failed_other:
                reasons.append(
                    "trend/strength: "
                    + "; ".join(f"{i.label} failed ({i.detail})" for i in failed_other[:2])
                )
            if failed_setup:
                reasons.append(
                    f"Setup {chosen}: "
                    + "; ".join(f"{i.label} failed ({i.detail})" for i in failed_setup[:2])
                )
        if not reasons:
            reasons.append("not all mandatory conditions are met")
        summary = short_summary("Swing WAIT", reasons[:2], limit=340)

    data_timestamp = datetime.combine(as_of, prep.calendar.market_close, tzinfo=IST).isoformat()
    plan_out = plan_res.plan if (status == "BUY" and plan_res is not None) else None
    return CoreSignal(
        symbol=prep.symbol,
        exchange=context.exchange,
        mode="swing",
        status=status,
        confidence=confidence,
        summary=summary,
        checklist=checklist,
        regime=regime,
        plan=plan_out,
        setup=chosen,
        flags=flags_tuple,
        as_of_session=as_of,
        data_timestamp=data_timestamp,
        weekly_completed_through=weekly_date,
        last_close=close,
        trigger_level=trigger_level if finite(trigger_level) else None,
        stop_raw=stop_raw,
        resistance=resistance,
        atr_value=atr if finite(atr) else None,
        avg_volume=vol_avg if finite(vol_avg) else None,
        entry_qualified=qualified,
    )
