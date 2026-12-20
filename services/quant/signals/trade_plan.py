"""Shared trade-plan construction, tick rounding and quantity validation."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Optional

from .config import SignalConfig
from .models import TradePlan

# Machine-readable invalid reasons (returned when a plan is None).
RISK_NON_POSITIVE = "RISK_NON_POSITIVE"
RISK_TOO_WIDE = "RISK_TOO_WIDE"
RESISTANCE_BELOW_T1 = "RESISTANCE_BELOW_T1"
QUANTITY_LT_1 = "QUANTITY_LT_1"
INVALID_INPUTS = "INVALID_INPUTS"
TARGET_INVALID = "TARGET_INVALID"


@dataclass(frozen=True)
class TradePlanResult:
    plan: Optional[TradePlan]
    reason: Optional[str]
    detail: str


def _finite(value: float | None) -> bool:
    return value is not None and isinstance(value, (int, float)) and math.isfinite(float(value))


def _dec(value: float | int | str) -> Decimal:
    return Decimal(str(value))


def _tick_decimals(tick: Decimal) -> int:
    exp = tick.as_tuple().exponent
    return max(2, -exp if isinstance(exp, int) else 2)


def round_to_tick(value: Decimal, tick: Decimal) -> Decimal:
    ticks = (value / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    places = _tick_decimals(tick)
    return (ticks * tick).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def floor_to_tick(value: Decimal, tick: Decimal) -> Decimal:
    ticks = (value / tick).to_integral_value(rounding=ROUND_FLOOR)
    places = _tick_decimals(tick)
    return (ticks * tick).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _mode_targets(mode: str, config: SignalConfig) -> tuple[float, float, float]:
    if mode == "swing":
        s = config.swing
        return float(s.t1_r), float(s.t2_r), float(s.max_risk_atr)
    if mode == "positional":
        p = config.positional
        return float(p.t1_r), float(p.t2_r), float(p.max_risk_atr)
    raise ValueError(f"Unknown mode: {mode}")


def trade_plan(
    *,
    mode: str,
    entry_ref: float | None,
    stop_raw: float | None,
    atr: float | None,
    avg_volume: float | None,
    resistance: float | None,
    capital: float | None,
    config: SignalConfig,
    setup: str | None = None,
) -> TradePlanResult:
    """Build a tick-rounded, risk-validated plan.

    Returns ``TradePlanResult(plan=None, reason=..., detail=...)`` when any of
    the spec's invalid conditions hold: risk <= 0, risk too wide, resistance <
    T1, quantity < 1, or missing/invalid inputs.
    """
    if not (
        _finite(entry_ref)
        and _finite(stop_raw)
        and _finite(atr)
        and _finite(avg_volume)
        and _finite(capital)
    ):
        return TradePlanResult(None, INVALID_INPUTS, "Missing or non-finite plan input.")
    entry_r = float(entry_ref)  # type: ignore[arg-type]
    stop_r = float(stop_raw)  # type: ignore[arg-type]
    atr_r = float(atr)  # type: ignore[arg-type]
    adv_r = float(avg_volume)  # type: ignore[arg-type]
    cap_r = float(capital)  # type: ignore[arg-type]
    if entry_r <= 0 or stop_r <= 0 or atr_r <= 0 or adv_r < 0 or cap_r <= 0:
        return TradePlanResult(None, INVALID_INPUTS, "Plan inputs must be positive (ADV may be zero).")
    if resistance is not None and not _finite(resistance):
        return TradePlanResult(None, INVALID_INPUTS, "Resistance must be finite or None.")
    if resistance is not None and float(resistance) <= 0:
        return TradePlanResult(None, INVALID_INPUTS, "Resistance must be positive.")

    tick = _dec(config.general.tick_size)
    entry = round_to_tick(_dec(entry_r), tick)
    stop = round_to_tick(_dec(stop_r), tick)
    atr_d = _dec(atr_r)
    risk = entry - stop
    if risk <= 0:
        return TradePlanResult(
            None,
            RISK_NON_POSITIVE,
            f"Stop {stop} is not below entry {entry} after tick rounding (R={risk}).",
        )

    t1_r, t2_r, max_risk_atr = _mode_targets(mode, config)
    max_risk = atr_d * _dec(max_risk_atr)
    if risk > max_risk:
        return TradePlanResult(
            None,
            RISK_TOO_WIDE,
            f"Risk/share {risk} exceeds {max_risk_atr:g}×ATR ({max_risk:.2f}).",
        )

    target_1 = round_to_tick(entry + _dec(t1_r) * risk, tick)
    current_price = entry  # alias for readability
    if target_1 <= current_price:
        return TradePlanResult(
            None,
            TARGET_INVALID,
            f"T1 {target_1} is not above entry {entry} after rounding.",
        )
    target_2_uncapped = round_to_tick(entry + _dec(t2_r) * risk, tick)

    resistance_dec: Decimal | None = None
    if resistance is not None:
        resistance_dec = _dec(float(resistance)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        resistance_cap = floor_to_tick(_dec(float(resistance)), tick)
        if resistance_cap < target_1:
            return TradePlanResult(
                None,
                RESISTANCE_BELOW_T1,
                f"Nearest resistance {resistance_cap} is below T1 {target_1}.",
            )
        target_2 = min(target_2_uncapped, resistance_cap)
    else:
        target_2 = target_2_uncapped
    if target_2 < target_1:
        return TradePlanResult(
            None,
            TARGET_INVALID,
            f"T2 {target_2} is below T1 {target_1}.",
        )

    tp = config.trade_plan
    capital_d = _dec(cap_r)
    risk_budget = capital_d * _dec(tp.risk_pct) / Decimal("100")
    position_cap = capital_d * _dec(tp.max_position_pct) / Decimal("100")
    adv_cap = _dec(adv_r) * _dec(tp.adv_pct) / Decimal("100")

    q_risk = int((risk_budget / risk).to_integral_value(rounding=ROUND_FLOOR))
    q_pos = int((position_cap / entry).to_integral_value(rounding=ROUND_FLOOR))
    q_adv = int(adv_cap.to_integral_value(rounding=ROUND_FLOOR))
    cap_pairs = [("risk", q_risk), ("position", q_pos), ("adv", q_adv)]
    binding, quantity = min(cap_pairs, key=lambda pair: (pair[1], pair[0]))
    if quantity < 1:
        return TradePlanResult(
            None,
            QUANTITY_LT_1,
            f"Quantity < 1 (risk cap {q_risk}, position cap {q_pos}, ADV cap {q_adv}).",
        )

    risk_amount = (risk * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    position_value = (entry * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    rr1 = ((target_1 - entry) / risk).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    rr2 = ((target_2 - entry) / risk).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    plan = TradePlan(
        mode=mode,  # type: ignore[arg-type]
        setup=setup,
        entry=entry,
        stop_loss=stop,
        target_1=target_1,
        target_2=target_2,
        quantity=quantity,
        risk_per_share=risk.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        risk_amount=risk_amount,
        position_value=position_value,
        reward_risk_t1=rr1,
        reward_risk_t2=rr2,
        capital=capital_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        tick_size=tick,
        resistance=resistance_dec,
        atr=atr_d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        binding_cap=binding,
    )
    return TradePlanResult(plan, None, "Valid plan.")
