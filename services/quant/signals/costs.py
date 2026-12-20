"""Indian equity delivery cost and slippage model (all rates in config)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from .config import CostConfig

BPS_DIVISOR = Decimal("10000")
TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")


def _d(value: float | int | str | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class ChargeBreakdown:
    turnover: Decimal
    brokerage: Decimal
    stt: Decimal
    exchange_fee: Decimal
    sebi_fee: Decimal
    stamp_duty: Decimal
    gst: Decimal
    dp_charge: Decimal
    total: Decimal

    def to_dict(self) -> dict[str, str]:
        return {
            "turnover": f"{self.turnover:.2f}",
            "brokerage": f"{self.brokerage:.2f}",
            "stt": f"{self.stt:.2f}",
            "exchange_fee": f"{self.exchange_fee:.2f}",
            "sebi_fee": f"{self.sebi_fee:.2f}",
            "stamp_duty": f"{self.stamp_duty:.2f}",
            "gst": f"{self.gst:.2f}",
            "dp_charge": f"{self.dp_charge:.2f}",
            "total": f"{self.total:.2f}",
        }


def apply_slippage(
    reference_price: float | Decimal,
    side: str,
    slippage_bps: float,
) -> Decimal:
    """Adverse slippage: BUY pays up, SELL receives less (4 dp fill price)."""
    ref = _d(reference_price)
    if ref <= 0:
        raise ValueError("reference_price must be > 0.")
    bps = _d(slippage_bps)
    if bps < 0:
        raise ValueError("slippage_bps must be >= 0.")
    impact = ref * bps / BPS_DIVISOR
    side_u = str(side).upper()
    if side_u == "BUY":
        return _q4(ref + impact)
    if side_u == "SELL":
        return _q4(max(FOUR_DP, ref - impact))
    raise ValueError(f"Unknown side: {side!r}")


def order_charges(
    turnover: float | Decimal,
    side: str,
    costs: CostConfig,
) -> ChargeBreakdown:
    """Statutory + brokerage charges for one delivery leg (excludes price slippage)."""
    notional = _q2(_d(turnover))
    side_u = str(side).upper()
    if side_u not in {"BUY", "SELL"}:
        raise ValueError(f"Unknown side: {side!r}")
    if notional < 0:
        raise ValueError("turnover must be non-negative.")

    if costs.brokerage_flat > 0 or costs.brokerage_pct > 0:
        raw_brokerage = max(
            _d(costs.brokerage_flat),
            notional * _d(costs.brokerage_pct) / Decimal("100"),
        )
        if costs.brokerage_cap > 0:
            raw_brokerage = min(raw_brokerage, _d(costs.brokerage_cap))
        brokerage = _q2(raw_brokerage)
    else:
        brokerage = Decimal("0.00")
    stt_pct = costs.stt_buy_pct if side_u == "BUY" else costs.stt_sell_pct
    stt = _q2(notional * _d(stt_pct) / Decimal("100"))
    exchange_fee = _q2(notional * _d(costs.exchange_fee_pct) / Decimal("100"))
    sebi_fee = _q2(notional * _d(costs.sebi_fee_pct) / Decimal("100"))
    stamp_duty = (
        _q2(notional * _d(costs.stamp_duty_buy_pct) / Decimal("100"))
        if side_u == "BUY"
        else Decimal("0.00")
    )
    gst = _q2((brokerage + exchange_fee + sebi_fee) * _d(costs.gst_pct) / Decimal("100"))
    dp_charge = _q2(_d(costs.dp_charge_per_sell)) if side_u == "SELL" else Decimal("0.00")
    total = _q2(brokerage + stt + exchange_fee + sebi_fee + stamp_duty + gst + dp_charge)
    return ChargeBreakdown(
        turnover=notional,
        brokerage=brokerage,
        stt=stt,
        exchange_fee=exchange_fee,
        sebi_fee=sebi_fee,
        stamp_duty=stamp_duty,
        gst=gst,
        dp_charge=dp_charge,
        total=total,
    )
