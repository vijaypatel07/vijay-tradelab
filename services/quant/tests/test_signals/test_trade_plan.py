from __future__ import annotations

from decimal import Decimal

import pytest

from signals.config import load_config
from signals.trade_plan import (
    INVALID_INPUTS,
    QUANTITY_LT_1,
    RESISTANCE_BELOW_T1,
    RISK_NON_POSITIVE,
    RISK_TOO_WIDE,
    floor_to_tick,
    round_to_tick,
    trade_plan,
)


@pytest.fixture(scope="module")
def cfg():
    return load_config()


def _plan(cfg, **overrides):
    args = dict(
        mode="swing",
        entry_ref=100.0,
        stop_raw=95.0,
        atr=3.0,
        avg_volume=1_000_000,
        resistance=None,
        capital=500_000.0,
        config=cfg,
        setup="B",
    )
    args.update(overrides)
    return trade_plan(**args)


def test_swing_plan_happy_path_shapes_and_invariants(cfg) -> None:
    res = _plan(cfg, resistance=110.0)
    assert res.plan is not None and res.reason is None
    p = res.plan
    assert p.entry == Decimal("100.00")
    assert p.stop_loss == Decimal("95.00")
    assert p.target_1 == Decimal("107.50")   # 1.5R
    assert p.target_2 == Decimal("110.00")   # 3R capped at resistance
    assert p.quantity == 1000
    assert p.risk_per_share == Decimal("5.00")
    assert p.risk_amount == Decimal("5000.00")
    assert p.position_value == Decimal("100000.00")
    assert p.resistance == Decimal("110.00")
    assert p.reward_risk_t1 == pytest.approx(Decimal("1.5"))
    assert p.reward_risk_t2 == pytest.approx(Decimal("2.0"))
    assert p.entry_type == "NEXT_OPEN_REFERENCE"


def test_plan_without_resistance_uses_full_3r(cfg) -> None:
    res = _plan(cfg)
    assert res.plan is not None
    assert res.plan.target_2 == Decimal("115.00")
    assert res.plan.resistance is None


def test_positional_targets_and_resistance_cap(cfg) -> None:
    res = _plan(cfg, mode="positional", stop_raw=90.0, atr=5.0, resistance=130.0)
    assert res.plan is not None
    p = res.plan
    assert p.target_1 == Decimal("120.00")   # 2R
    assert p.target_2 == Decimal("130.00")   # 4R = 140 capped at 130
    assert p.quantity == 500


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"stop_raw": 100.0}, RISK_NON_POSITIVE),
        ({"stop_raw": 101.0}, RISK_NON_POSITIVE),
        ({"atr": 1.5}, RISK_TOO_WIDE),                       # 5 > 2.5*1.5
        ({"resistance": 107.45}, RESISTANCE_BELOW_T1),       # floor tick 107.45 < T1 107.50
        ({"avg_volume": 50.0}, QUANTITY_LT_1),               # 1% ADV = 0.5 -> 0
        ({"entry_ref": None}, INVALID_INPUTS),
        ({"atr": float("nan")}, INVALID_INPUTS),
        ({"resistance": -5.0}, INVALID_INPUTS),
    ],
)
def test_invalid_plans_return_none_with_reason(cfg, overrides, expected) -> None:
    res = _plan(cfg, **overrides)
    assert res.plan is None
    assert res.reason == expected
    assert res.detail


def test_resistance_equal_to_t1_is_allowed(cfg) -> None:
    res = _plan(cfg, resistance=107.50)
    assert res.plan is not None
    assert res.plan.target_1 == Decimal("107.50")
    assert res.plan.target_2 == Decimal("107.50")


def test_quantity_caps_and_binding_cap(cfg) -> None:
    # risk cap binds: budget 1000 / risk 8 = 125 vs position cap 20000/100 = 200
    res = _plan(cfg, stop_raw=92.0, atr=4.0, capital=100_000.0)
    assert res.plan is not None
    assert res.plan.quantity == 125
    assert res.plan.binding_cap == "risk"

    # position cap binds: entry 200, stop 196 (risk 4), budget 1000/4=250 vs 20000/200=100
    res = _plan(cfg, entry_ref=200.0, stop_raw=196.0, atr=3.0, capital=100_000.0)
    assert res.plan is not None
    assert res.plan.quantity == 100
    assert res.plan.binding_cap == "position"

    # ADV cap binds: 1% of 50,000 = 500
    res = _plan(cfg, avg_volume=50_000.0)
    assert res.plan is not None
    assert res.plan.quantity == 500
    assert res.plan.binding_cap == "adv"


def test_tick_rounding_and_floor_cap(cfg) -> None:
    tick = Decimal("0.05")
    assert round_to_tick(Decimal("100.03"), tick) == Decimal("100.05")
    assert round_to_tick(Decimal("94.94"), tick) == Decimal("94.95")
    assert floor_to_tick(Decimal("114.98"), tick) == Decimal("114.95")

    res = _plan(cfg, entry_ref=100.03, stop_raw=94.94, resistance=114.98)
    assert res.plan is not None
    p = res.plan
    assert p.entry == Decimal("100.05")
    assert p.stop_loss == Decimal("94.95")
    assert p.risk_per_share == Decimal("5.10")
    assert p.target_1 == Decimal("107.70")
    # uncapped 3R = 115.35; resistance floor ticks to 114.95
    assert p.target_2 == Decimal("114.95")
    for value in (p.entry, p.stop_loss, p.target_1, p.target_2):
        assert value % tick == 0


def test_t2_floor_cap_never_exceeds_resistance(cfg) -> None:
    res = _plan(cfg, entry_ref=100.0, stop_raw=95.0, resistance=114.98)
    assert res.plan is not None
    assert res.plan.target_2 == Decimal("114.95")
    assert res.plan.target_2 <= Decimal("114.98")


def test_tick_rounding_that_erases_risk_is_rejected(cfg) -> None:
    # entry and stop round to the same tick
    res = _plan(cfg, entry_ref=100.02, stop_raw=99.99)
    assert res.plan is None
    assert res.reason == RISK_NON_POSITIVE
