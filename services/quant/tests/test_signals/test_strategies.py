from __future__ import annotations

import ast
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from signals.config import load_config
from signals.models import EARNINGS_KNOWN, EARNINGS_NONE, EarningsInfo
from signals.trade_plan import RESISTANCE_BELOW_T1, TradePlanResult
from signals_test_helpers import (
    base_uptrend,
    clean_calendar,
    evaluate_frame,
    make_context,
    make_regime,
    positional_breakout_frame,
    positional_pullback_frame,
    swing_breakout_frame,
    swing_pullback_frame,
)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _assert_valid_plan(plan, mode: str, cfg) -> None:
    assert plan is not None
    max_atr = cfg.swing.max_risk_atr if mode == "swing" else cfg.positional.max_risk_atr
    assert plan.entry > 0
    assert plan.stop_loss < plan.entry
    assert plan.entry < plan.target_1 <= plan.target_2
    assert plan.quantity >= 1
    assert plan.risk_per_share == plan.entry - plan.stop_loss
    assert plan.risk_per_share <= Decimal(str(max_atr)) * plan.atr + Decimal("0.01")
    if plan.resistance is not None:
        assert plan.target_1 <= plan.resistance
        assert plan.target_2 <= plan.resistance
    tick = Decimal(str(cfg.general.tick_size))
    for price in (plan.entry, plan.stop_loss, plan.target_1, plan.target_2):
        assert price % tick == 0
    assert plan.risk_amount == (plan.risk_per_share * plan.quantity).quantize(Decimal("0.01"))


def test_swing_breakout_buy_with_valid_plan(cfg) -> None:
    sig, _ = evaluate_frame(swing_breakout_frame(seed=3), "swing", cfg)
    assert sig.status == "BUY"
    assert sig.setup == "B"
    assert sig.confidence == 94
    _assert_valid_plan(sig.plan, "swing", cfg)
    assert sig.plan.entry == Decimal("198.60")
    assert sig.plan.stop_loss == Decimal("194.05")
    assert sig.plan.target_1 == Decimal("205.45")
    assert sig.plan.target_2 == Decimal("212.25")
    assert sig.plan.setup == "B"
    assert "results_calendar_unknown" in sig.flags
    passed = {i.key for i in sig.reasons_passed}
    assert {"setup_b_breakout", "setup_b_volume", "regime_gate", "plan_valid"} <= passed
    assert all(i.passed for i in sig.checklist if i.mandatory)
    assert [i.key for i in sig.reasons_failed] == ["data_results_known"]


def test_swing_pullback_buy_with_valid_plan(cfg) -> None:
    sig, _ = evaluate_frame(swing_pullback_frame(seed=1), "swing", cfg)
    assert sig.status == "BUY"
    assert sig.setup == "A"
    assert sig.confidence == 94
    _assert_valid_plan(sig.plan, "swing", cfg)
    keys = {i.key for i in sig.reasons_passed}
    assert {"setup_a_proximity", "setup_a_rsi_dip", "setup_a_rsi_turn",
            "setup_a_pullback_volume", "setup_a_trigger"} <= keys


def test_positional_breakout_buy_with_valid_plan(cfg) -> None:
    sig, _ = evaluate_frame(positional_breakout_frame(seed=1), "positional", cfg)
    assert sig.status == "BUY"
    assert sig.setup == "B"
    assert sig.confidence == 96
    _assert_valid_plan(sig.plan, "positional", cfg)
    assert sig.plan.target_1 == Decimal("244.05")
    assert sig.plan.target_2 == Decimal("261.75")


def test_positional_pullback_buy_with_valid_plan(cfg) -> None:
    sig, _ = evaluate_frame(positional_pullback_frame(seed=1), "positional", cfg)
    assert sig.status == "BUY"
    assert sig.setup == "A"
    assert sig.confidence == 93
    _assert_valid_plan(sig.plan, "positional", cfg)
    keys = {i.key for i in sig.reasons_passed}
    assert {"setup_a_proximity", "setup_a_reversal", "trend_weekly_above_slow"} <= keys


def test_regime_veto_gives_wait_without_plan(cfg) -> None:
    frame = swing_breakout_frame(seed=3)
    regime = replace(make_regime(frame, cfg), allow_new_buy=False, explanation="Test veto.")
    sig, _ = evaluate_frame(frame, "swing", cfg, context_overrides={"regime": regime})
    assert sig.status == "WAIT"
    assert sig.plan is None
    failed = {i.key for i in sig.reasons_failed}
    assert "regime_gate" in failed
    assert "market regime veto" in sig.summary
    # The mathematical plan can be valid, but CoreSignal hides it unless BUY.
    plan_item = next(i for i in sig.checklist if i.key == "plan_valid")
    assert plan_item.passed is True
    assert "198.50" not in plan_item.detail


def test_broken_trend_is_avoid(cfg) -> None:
    down = base_uptrend(seed=2, n=420, drift=-0.002, noise=0.004)
    for mode in ("swing", "positional"):
        sig, _ = evaluate_frame(down, mode, cfg)
        assert sig.status == "AVOID"
        assert sig.plan is None
        assert "AVOID" in sig.summary
        assert "primary trend is broken" in sig.summary


def test_swing_setup_without_trigger_waits(cfg) -> None:
    frame = swing_pullback_frame(seed=1)
    prev_high = float(frame["high"].iloc[-2])
    # Last bar fails to close above the prior day's high; keep it above EMA50.
    c = prev_high * 0.995
    frame.iloc[-1, frame.columns.get_loc("close")] = c
    frame.iloc[-1, frame.columns.get_loc("high")] = prev_high * 0.997
    frame.iloc[-1, frame.columns.get_loc("low")] = c * 0.998
    sig, _ = evaluate_frame(frame, "swing", cfg)
    assert sig.status == "WAIT"
    assert sig.setup == "A"
    assert sig.plan is None
    failed = {i.key for i in sig.reasons_failed}
    assert "setup_a_trigger" in failed
    assert "Setup A" in sig.summary


def test_invalid_plan_downgrades_buy_to_wait(cfg, monkeypatch) -> None:
    monkeypatch.setattr(
        "signals.strategies.swing.trade_plan",
        lambda **kwargs: TradePlanResult(None, RESISTANCE_BELOW_T1, "Nearest resistance is below T1."),
    )
    sig, _ = evaluate_frame(swing_breakout_frame(seed=3), "swing", cfg)
    assert sig.status == "WAIT"
    assert sig.plan is None
    plan_item = next(i for i in sig.checklist if i.key == "plan_valid")
    assert plan_item.passed is False
    assert "trade plan rejected" in sig.summary


def test_known_result_within_blackout_blocks_swing(cfg) -> None:
    frame = swing_breakout_frame(seed=3)
    as_of = frame.index[-1].date()
    event = (pd.Timestamp(as_of) + pd.tseries.offsets.BDay(2)).date()
    earnings = EarningsInfo(status=EARNINGS_KNOWN, dates=(event,), source="test")
    sig, _ = evaluate_frame(frame, "swing", cfg, context_overrides={"earnings": earnings})
    assert sig.status == "WAIT"
    assert sig.plan is None
    failed = {i.key for i in sig.reasons_failed}
    assert "results_blackout" in failed
    assert "results_calendar_unknown" not in sig.flags


def test_known_no_result_earnings_is_clear(cfg) -> None:
    earnings = EarningsInfo(status=EARNINGS_NONE, dates=(), source="test")
    sig, _ = evaluate_frame(swing_breakout_frame(seed=3), "swing", cfg,
                            context_overrides={"earnings": earnings})
    assert sig.status == "BUY"
    assert "results_calendar_unknown" not in sig.flags


def test_universe_fallback_passes_with_flags_and_can_fail(cfg) -> None:
    frame = swing_breakout_frame(seed=3)
    ctx = make_context(frame, cfg, universe_status="outside", has_rank=False, fallback_excess_6m=0.15)
    sig, _ = evaluate_frame(frame, "swing", cfg, context=ctx)
    assert sig.status == "BUY"
    assert "outside_universe" in sig.flags and "universe_fallback" in sig.flags
    data_item = next(i for i in sig.checklist if i.key == "data_universe_known")
    assert data_item.passed is False
    assert sig.confidence < 94

    weak = make_context(frame, cfg, universe_status="outside", has_rank=False, fallback_excess_6m=-0.05)
    sig_weak, _ = evaluate_frame(frame, "swing", cfg, context=weak)
    assert sig_weak.status == "WAIT"
    assert next(i for i in sig_weak.checklist if i.key == "strength_6m").passed is False


def test_breadth_missing_falls_back_to_nifty_only_with_flag(cfg) -> None:
    frame = swing_breakout_frame(seed=3)
    regime = make_regime(frame, cfg, breadth_pct=None, breadth_coverage_pct=None, breadth_available=False)
    sig, _ = evaluate_frame(frame, "swing", cfg, context_overrides={"regime": regime})
    assert regime.allow_new_buy is True
    assert sig.status == "BUY"
    assert "breadth_unavailable" in sig.flags
    assert next(i for i in sig.checklist if i.key == "data_breadth_known").passed is False


def test_insufficient_history_never_buys(cfg) -> None:
    frame = base_uptrend(seed=5, n=70)
    sig, _ = evaluate_frame(frame, "swing", cfg)
    assert sig.status != "BUY"
    assert sig.plan is None
    assert "insufficient_history" in sig.flags


def test_confidence_bounded_and_deterministic(cfg) -> None:
    frame = positional_breakout_frame(seed=1)
    first, _ = evaluate_frame(frame, "positional", cfg)
    second, _ = evaluate_frame(frame, "positional", cfg)
    assert first.confidence == second.confidence == 96
    assert 0 <= first.confidence <= 100
    assert first.confidence_note.startswith("Rule confidence")
    assert first.disclaimer == "Personal use, not investment advice"


def test_known_results_calendar_raises_confidence(cfg) -> None:
    # With the calendar known and clear, the results weight and data check pass,
    # so rule confidence rises relative to the flagged-unknown case.
    frame = swing_breakout_frame(seed=3)
    unknown, _ = evaluate_frame(frame, "swing", cfg)
    known, _ = evaluate_frame(
        frame,
        "swing",
        cfg,
        context_overrides={"earnings": EarningsInfo(status=EARNINGS_NONE, dates=(), source="test")},
    )
    assert unknown.confidence == 94
    assert known.status == "BUY"
    assert known.confidence > unknown.confidence
    assert next(i for i in known.checklist if i.key == "data_results_known").passed is True


def test_signals_package_never_imports_app_or_context() -> None:
    package_dir = Path(__file__).resolve().parents[2] / "signals"
    forbidden = {"app", "context", "fastapi", "streamlit", "pydantic"}
    offenders: list[tuple[str, str]] = []
    for path in package_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for name in names:
                root = name.split(".")[0]
                if root in forbidden:
                    offenders.append((str(path.relative_to(package_dir)), name))
    assert offenders == []
