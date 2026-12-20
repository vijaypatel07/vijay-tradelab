"""Positional strategy (weeks-months): weekly trend, RS, daily entry, weekly trail."""

from __future__ import annotations

from datetime import datetime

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


def positional_screen(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> bool:
    """Cheap necessary-condition gate used by the backtester.

    Returns ``True`` for every bar where :func:`evaluate_positional` can return
    BUY. Deliberately a superset (plan, results and missing regime are not
    checked here); the full evaluator is still called for passing bars.
    """
    d, w = prep.d, prep.w
    s = config.positional
    if pos < 0 or pos >= len(d.close):
        return False
    as_of = d.dates[pos].date()
    wpos = prep.weekly_pos_for(as_of)
    if wpos is None or wpos >= len(w.close):
        return False
    weekly_close = float(w.close[wpos])
    weekly_fast = float(w.ema_fast[wpos])
    weekly_slow = float(w.ema_slow[wpos])
    slope_idx = wpos - int(s.weekly_slope_lookback_weeks)
    weekly_slow_prev = (
        float(w.ema_slow[slope_idx])
        if 0 <= slope_idx < len(w.ema_slow)
        else float("nan")
    )
    if not (
        finite(weekly_close)
        and finite(weekly_fast)
        and finite(weekly_slow)
        and finite(weekly_slow_prev)
        and weekly_close > weekly_slow
        and weekly_slow > weekly_slow_prev
        and weekly_fast > weekly_slow
    ):
        return False
    if context.regime is not None and not context.regime.allow_new_buy:
        return False
    close = float(d.close[pos])
    high_52 = float(d.high_lookback[pos])
    proximity_limit = 1.0 - float(s.high_proximity_pct) / 100.0
    if not (finite(close) and finite(high_52) and close >= high_52 * proximity_limit):
        return False
    threshold = 100.0 - float(s.rs_top_pct)
    universe_rank_ok = (
        context.universe_status == "member"
        and context.positional_rs_pct is not None
        and finite(context.positional_rs_pct)
    )
    if universe_rank_ok:
        if not (float(context.positional_rs_pct) >= threshold):  # type: ignore[arg-type]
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
    # Setup A qualified: proximity + reversal close above previous day's high.
    prev_high = float(d.high[pos - 1]) if pos >= 1 else float("nan")
    if not (finite(prev_high) and close > prev_high):
        return False
    pb = int(s.pullback_lookback)
    if pos - pb + 1 < 0:
        return False
    atr = float(d.atr[pos])
    ema_fast = float(d.ema_fast[pos])
    ema_slow = float(d.ema_slow[pos])
    if not (finite(atr) and atr > 0 and finite(ema_fast) and finite(ema_slow)):
        return False
    low_value = float(np.min(d.low[pos - pb + 1 : pos + 1]))
    distance = min(abs(low_value - ema_fast), abs(low_value - ema_slow))
    return distance <= float(s.pullback_atr_band) * atr


def positional_candidate_mask(
    prep: PreparedSymbol,
    config: SignalConfig,
    *,
    regime_allow: np.ndarray,
    universe_rank_ok: np.ndarray,
    rs_pct: np.ndarray,
    fallback_excess: np.ndarray,
) -> np.ndarray:
    """Vectorized superset of :func:`evaluate_positional` BUY bars (backtest only)."""
    d, w = prep.d, prep.w
    s = config.positional
    n = len(d.close)
    if n == 0:
        return np.zeros(0, dtype=bool)
    wpos = prep.weekly_positions()
    wpos_ok = wpos >= 0
    idx = np.where(wpos_ok, wpos, 0)
    slope = int(s.weekly_slope_lookback_weeks)
    slope_idx = np.where(wpos >= slope, wpos - slope, 0)
    with np.errstate(invalid="ignore"):
        w_close = np.where(wpos_ok, w.close[idx], np.nan)
        w_fast = np.where(wpos_ok, w.ema_fast[idx], np.nan)
        w_slow = np.where(wpos_ok, w.ema_slow[idx], np.nan)
        w_slow_prev = np.where(wpos >= slope, w.ema_slow[slope_idx], np.nan)
    weekly_ok = (
        np.isfinite(w_close)
        & np.isfinite(w_fast)
        & np.isfinite(w_slow)
        & np.isfinite(w_slow_prev)
        & (w_close > w_slow)
        & (w_slow > w_slow_prev)
        & (w_fast > w_slow)
    )
    close = d.close
    high_52 = d.high_lookback
    prox_limit = 1.0 - float(s.high_proximity_pct) / 100.0
    high_ok = np.isfinite(close) & np.isfinite(high_52) & (close >= high_52 * prox_limit)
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
    trigger = np.isfinite(prev_high) & (close > prev_high)
    pb = int(s.pullback_lookback)
    low_min = pd.Series(d.low).rolling(pb, min_periods=pb).min().to_numpy(dtype=float)
    atr = d.atr
    ema_fast = d.ema_fast
    ema_slow = d.ema_slow
    distance = np.minimum(np.abs(low_min - ema_fast), np.abs(low_min - ema_slow))
    prox = (
        np.isfinite(low_min)
        & np.isfinite(atr)
        & (atr > 0)
        & np.isfinite(ema_fast)
        & np.isfinite(ema_slow)
        & (distance <= float(s.pullback_atr_band) * atr)
    )
    setup_a = prox & trigger
    return (
        weekly_ok
        & high_ok
        & strength
        & np.asarray(regime_allow, dtype=bool)
        & (setup_a | setup_b)
    )


def evaluate_positional(
    prep: PreparedSymbol,
    pos: int,
    context: EvaluationContext,
    config: SignalConfig,
) -> CoreSignal:
    d, w = prep.d, prep.w
    s = config.positional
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

    def wval(arr: np.ndarray, idx: int | None) -> float:
        return float(arr[idx]) if idx is not None and 0 <= idx < len(arr) else float("nan")

    weekly_close = wval(w.close, wpos)
    weekly_fast = wval(w.ema_fast, wpos)
    weekly_slow = wval(w.ema_slow, wpos)
    slope_ref_idx = wpos - int(s.weekly_slope_lookback_weeks) if wpos is not None else None
    weekly_slow_prev = wval(w.ema_slow, slope_ref_idx) if slope_ref_idx is not None and slope_ref_idx >= 0 else float("nan")
    weekly_atr = wval(w.atr, wpos)
    weekly_stop_low = wval(w.stop_low, wpos)
    weekly_date = w.dates[wpos].date() if wpos is not None else None

    ema_fast = float(d.ema_fast[pos])
    ema_slow = float(d.ema_slow[pos])
    atr_daily = float(d.atr[pos])
    rsi = float(d.rsi[pos])
    adx = float(d.adx[pos])
    high_52 = float(d.high_lookback[pos])
    vol_avg = float(d.vol_avg_prior[pos])
    prev_high = float(d.high[pos - 1]) if pos >= 1 else float("nan")

    essential_daily = (ema_fast, ema_slow, atr_daily, rsi, adx, high_52, vol_avg)
    essential_weekly = (weekly_close, weekly_fast, weekly_slow, weekly_slow_prev, weekly_atr, weekly_stop_low)
    if (
        any(not finite(x) for x in essential_daily)
        or any(not finite(x) for x in essential_weekly)
        or wpos is None
        or wpos < int(s.stop_low_weeks) - 1
    ):
        flags.append("insufficient_history")

    # --- Weekly trend ------------------------------------------------------
    trend_items = [
        make_item(
            "trend_weekly_above_slow",
            "trend",
            f"Weekly close > {s.weekly_slow_ema_length}-week EMA",
            finite(weekly_close) and finite(weekly_slow) and weekly_close > weekly_slow,
            f"Weekly close {fnum(weekly_close)} vs {s.weekly_slow_ema_length}w EMA {fnum(weekly_slow)}"
            + (f" ({weekly_date.isoformat()})" if weekly_date else ""),
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
        make_item(
            "trend_weekly_slow_rising",
            "trend",
            f"{s.weekly_slow_ema_length}-week EMA rising vs {s.weekly_slope_lookback_weeks} weeks ago",
            finite(weekly_slow) and finite(weekly_slow_prev) and weekly_slow > weekly_slow_prev,
            f"EMA{s.weekly_slow_ema_length} {fnum(weekly_slow)} vs {s.weekly_slope_lookback_weeks}w ago {fnum(weekly_slow_prev)}",
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
        make_item(
            "trend_weekly_fast_above_slow",
            "trend",
            f"{s.weekly_fast_ema_length}-week EMA > {s.weekly_slow_ema_length}-week EMA",
            finite(weekly_fast) and finite(weekly_slow) and weekly_fast > weekly_slow,
            f"EMA{s.weekly_fast_ema_length} {fnum(weekly_fast)} vs EMA{s.weekly_slow_ema_length} {fnum(weekly_slow)}",
            mandatory=True,
            weight=cf.trend_weight_each,
        ),
    ]
    broken_trend = bool(
        finite(weekly_close) and finite(weekly_slow) and finite(weekly_fast)
        and weekly_close < weekly_slow and weekly_fast < weekly_slow
    )

    # --- Strength ----------------------------------------------------------
    rs_threshold = 100.0 - float(s.rs_top_pct)
    universe_rank_ok = (
        context.universe_status == "member"
        and context.positional_rs_pct is not None
        and finite(context.positional_rs_pct)
    )
    if universe_rank_ok:
        rs_passed = float(context.positional_rs_pct) >= rs_threshold  # type: ignore[arg-type]
        rs_detail = (
            f"6-12 month excess-return percentile {fnum(context.positional_rs_pct, 1)} "
            f"vs >= {fnum(rs_threshold, 1)} (Nifty 500)."
        )
    else:
        flags.append("universe_fallback")
        excess = context.fallback_excess_6m
        rs_passed = finite(excess) and float(excess) > 0.0  # type: ignore[arg-type]
        rs_detail = (
            f"Universe rank unavailable; 6-month excess return vs Nifty {float(excess) * 100:+.2f}% vs > 0%."
            if finite(excess)
            else "Universe rank and Nifty-relative fallback return unavailable."
        )
    rs_item = make_item(
        "strength_rs",
        "strength",
        f"6-12 month relative strength in top {s.rs_top_pct:g}%",
        rs_passed,
        rs_detail,
        mandatory=True,
        weight=cf.strength_weight_each,
    )
    proximity_limit = 1.0 - float(s.high_proximity_pct) / 100.0
    high_ok = finite(high_52) and finite(close) and close >= high_52 * proximity_limit
    high_detail = (
        f"Close {fnum(close)} vs 52-week high {fnum(high_52)} "
        f"({(close / high_52 - 1.0) * 100:+.1f}%; within {s.high_proximity_pct:g}%)"
        if finite(high_52) and finite(close) and high_52 > 0
        else "52-week high unavailable"
    )
    high_item = make_item(
        "strength_52w_high",
        "strength",
        f"Within {s.high_proximity_pct:g}% of 52-week high",
        high_ok,
        high_detail,
        mandatory=True,
        weight=cf.strength_weight_each,
    )

    # --- Daily entry variants ---------------------------------------------
    prox_ok, prox_dist, prox_detail, _ = proximity_test(
        prep, pos, s.pullback_lookback, s.pullback_atr_band, config
    )
    reversal_ok = finite(prev_high) and close > prev_high
    setup_a = [
        make_item(
            "setup_a_proximity",
            "setup",
            f"Pullback low within {s.pullback_atr_band:g} ATR of EMA{s.fast_ema_length}/EMA{s.slow_ema_length}",
            prox_ok,
            prox_detail,
        ),
        make_item(
            "setup_a_reversal",
            "setup",
            "Reversal close above previous day's high",
            reversal_ok,
            f"Close {fnum(close)} vs prior high {fnum(prev_high)}",
        ),
    ]
    breakout_level = float(d.breakout_high[pos])
    breakout_ok = finite(breakout_level) and close > breakout_level
    v_ratio = volume_ratio(prep, pos)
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

    # --- Positional trade plan (weekly stop/ATR) --------------------------
    stop_raw: float | None = None
    resistance: float | None = None
    plan_res = None
    if qualified:
        if finite(weekly_stop_low) and finite(weekly_atr) and weekly_atr > 0:
            stop_raw = weekly_stop_low - s.stop_atr_buffer * weekly_atr
        resistance = nearest_resistance(prep, pos, close, config)
        plan_res = trade_plan(
            mode="positional",
            entry_ref=close,
            stop_raw=stop_raw,
            atr=weekly_atr,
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
    rs_strong = universe_rank_ok and float(context.positional_rs_pct) >= rs_strong_threshold  # type: ignore[arg-type]
    if chosen == "B":
        setup_quality = finite(v_ratio) and v_ratio >= s.volume_strong_factor
        setup_quality_detail = (
            f"Volume ratio {fnum(v_ratio)} vs >= {s.volume_strong_factor:g}× (strong expansion)."
        )
    else:
        setup_quality = (
            finite(prox_dist)
            and finite(atr_daily)
            and prox_dist <= float(s.pullback_atr_strong_band) * atr_daily
        )
        setup_quality_detail = (
            f"Proximity {fnum(prox_dist)} vs <= {s.pullback_atr_strong_band:g} ATR ({fnum(float(s.pullback_atr_strong_band) * atr_daily)})."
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
            f"Relative strength in top {s.rs_strong_top_pct:g}%",
            rs_strong,
            f"Percentile {fnum(context.positional_rs_pct, 1)} vs >= {fnum(rs_strong_threshold, 1)}"
            if universe_rank_ok
            else "Universe rank unavailable (fallback).",
            mandatory=False,
            weight=cf.quality_weight_each,
        ),
        make_item(
            "quality_setup",
            "quality",
            "Strong entry quality",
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
        rs_item,
        high_item,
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
        strength_checks=[rs_item, high_item],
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
            f"Positional BUY — Setup {chosen} confirmed with a valid plan "
            f"(rule confidence {confidence}%)."
        )
    elif status == "AVOID":
        summary = (
            "Positional AVOID — primary trend is broken: weekly close is below the "
            f"{s.weekly_slow_ema_length}-week EMA and the {s.weekly_fast_ema_length}-week EMA "
            f"is below the {s.weekly_slow_ema_length}-week EMA."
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
            failed_other = [i for i in (*trend_items, rs_item, high_item) if not i.passed]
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
        summary = short_summary("Positional WAIT", reasons[:2], limit=340)

    data_timestamp = datetime.combine(as_of, prep.calendar.market_close, tzinfo=IST).isoformat()
    plan_out = plan_res.plan if (status == "BUY" and plan_res is not None) else None
    return CoreSignal(
        symbol=prep.symbol,
        exchange=context.exchange,
        mode="positional",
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
        atr_value=weekly_atr if finite(weekly_atr) else None,
        avg_volume=vol_avg if finite(vol_avg) else None,
        entry_qualified=qualified,
    )
