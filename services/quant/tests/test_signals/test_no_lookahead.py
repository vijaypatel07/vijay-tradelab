from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd
import pytest

from signals.config import load_config
from signals.engine import evaluate_position
from signals.models import EARNINGS_UNKNOWN, EarningsInfo, EvaluationContext
from signals.prepared import prepare_symbol
from signals.regime import evaluate_regime
from signals.strategies._common import nearest_resistance
from signals_test_helpers import clean_calendar, positional_breakout_frame, swing_breakout_frame


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _context_at(frame: pd.DataFrame, t: pd.Timestamp, cfg, cal) -> EvaluationContext:
    nifty = pd.Series(np.linspace(10_000.0, 15_000.0, len(frame)), index=frame.index)
    regime = evaluate_regime(
        nifty,
        t,
        cfg,
        breadth_pct=62.0,
        breadth_coverage_pct=90.0,
        breadth_available=True,
        nifty_sma_series=nifty.rolling(cfg.regime.nifty_ma_length).mean(),
    )
    return EvaluationContext(
        as_of=t.date(),
        exchange="NSE",
        regime=regime,
        universe_status="member",
        universe_has_rank=True,
        swing_rs_pct=88.0,
        positional_rs_pct=88.0,
        fallback_excess_6m=0.15,
        earnings=EarningsInfo(status=EARNINGS_UNKNOWN, source="test"),
        flags=(),
    )


def _signature(sig) -> tuple:
    return (
        sig.status,
        sig.confidence,
        sig.setup,
        sig.plan.to_dict() if sig.plan is not None else None,
        tuple((i.key, i.passed, i.detail, i.mandatory, i.weight) for i in sig.checklist),
        tuple(sig.flags),
        sig.summary,
        sig.trigger_level,
        sig.stop_raw,
        sig.resistance,
        sig.atr_value,
        sig.avg_volume,
        sig.weekly_completed_through,
    )


@pytest.mark.parametrize(
    "mode, frame_factory",
    [("swing", swing_breakout_frame), ("positional", positional_breakout_frame)],
)
def test_signal_at_t_ignores_future_bars_and_truncation(cfg, mode, frame_factory) -> None:
    frame = frame_factory()
    cal = clean_calendar()
    pos = len(frame) - 2  # Thursday; Friday is a future bar in the same partial week
    t = frame.index[pos]
    ctx = _context_at(frame, t, cfg, cal)

    full_prep = prepare_symbol("TEST", frame, mode, cfg, cal)
    full_sig = evaluate_position(full_prep, pos, ctx, cfg)

    # (a) truncated data through t only
    truncated = frame.iloc[: pos + 1]
    trunc_prep = prepare_symbol("TEST", truncated, mode, cfg, cal)
    trunc_sig = evaluate_position(trunc_prep, pos, ctx, cfg)
    assert _signature(trunc_sig) == _signature(full_sig)

    # (b) wildly mutate every bar after t
    mutated = frame.copy()
    for offset in range(pos + 1, len(mutated)):
        for col in ("open", "high", "low", "close"):
            mutated.iloc[offset, mutated.columns.get_loc(col)] *= 5.0
        mutated.iloc[offset, mutated.columns.get_loc("volume")] *= 10.0
    mut_prep = prepare_symbol("TEST", mutated, mode, cfg, cal)
    mut_sig = evaluate_position(mut_prep, pos, ctx, cfg)
    assert _signature(mut_sig) == _signature(full_sig)


def test_midweek_signal_does_not_see_current_week_candle(cfg) -> None:
    frame = positional_breakout_frame()
    cal = clean_calendar()
    # A Wednesday mid-week: truncate there and compare weekly position with full data.
    pos = len(frame) - 3
    t = frame.index[pos]
    prep_full = prepare_symbol("TEST", frame, "positional", cfg, cal)
    prep_trunc = prepare_symbol("TEST", frame.iloc[: pos + 1], "positional", cfg, cal)
    assert t.weekday() <= 2  # Monday-Wednesday: current week's Friday bar cannot exist yet
    assert prep_full.weekly_pos_for(t.date()) == prep_trunc.weekly_pos_for(t.date())
    wpos = prep_full.weekly_pos_for(t.date())
    assert wpos is not None
    monday = (t - pd.Timedelta(days=t.weekday())).date()
    assert prep_full.w.available_from[wpos] < monday


def test_unconfirmed_pivot_is_not_used_as_resistance(cfg) -> None:
    frame = swing_breakout_frame(seed=3)
    cal = clean_calendar()
    pos = len(frame) - 1
    entry = float(frame["close"].iloc[pos])
    # Put a far-away high so the "at 52-week high" short-circuit is identical before/after.
    frame.iloc[pos - 30, frame.columns.get_loc("high")] = entry * 3.0
    prep_before = prepare_symbol("TEST", frame, "swing", cfg, cal)
    r_before = nearest_resistance(prep_before, pos, entry, cfg)

    mutated = frame.copy()
    right = cfg.trade_plan.pivot_right
    unconfirmed_idx = pos - (right - 1)  # still inside the right confirmation window
    mutated.iloc[unconfirmed_idx, mutated.columns.get_loc("high")] = entry * 1.5
    prep_after = prepare_symbol("TEST", mutated, "swing", cfg, cal)
    r_after = nearest_resistance(prep_after, pos, entry, cfg)
    assert r_after == r_before
    # Sanity: a pivot this close to t is never in the confirmed scan range.
    end = pos - right
    assert unconfirmed_idx > end
