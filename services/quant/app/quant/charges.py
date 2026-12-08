"""Decimal-accurate Indian NSE equity transaction charges and slippage helpers."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.schemas.common import ChargeBreakdownModel, ChargeProfile, Exchange, OrderSide

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
BPS_DIVISOR = Decimal("10000")

# NSE (0.00297%) vs BSE (0.00375%) equity transaction charge + SEBI & IPFT combined (0.0002%)
EXCHANGE_FEE_RATE = Decimal("0.0000297")
BSE_EXCHANGE_FEE_RATE = Decimal("0.0000375")
SEBI_FEE_RATE = Decimal("0.000002")
GST_RATE = Decimal("0.18")

# Equity Delivery (CNC) rates
CNC_BROKERAGE_FLAT = Decimal("0.00")
CNC_STT_RATE = Decimal("0.001")       # 0.1% on both BUY and SELL
CNC_STAMP_RATE = Decimal("0.00015")   # 0.015% on BUY only

# Equity Intraday (MIS) rates
MIS_BROKERAGE_RATE = Decimal("0.0003")  # 0.03% capped at INR 20 per order
MIS_BROKERAGE_CAP = Decimal("20.00")
MIS_STT_RATE = Decimal("0.00025")       # 0.025% on SELL only
MIS_STAMP_RATE = Decimal("0.00003")     # 0.003% on BUY only


def _q2(value: Decimal) -> Decimal:
    """Round a Decimal amount to 2 decimal places (paise) using ROUND_HALF_UP."""
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    """Round a Decimal price to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _to_decimal(value: Decimal | int | str) -> Decimal:
    """Convert numeric inputs to Decimal without binary float rounding artifacts."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def apply_slippage(
    reference_price: Decimal,
    side: OrderSide,
    slippage_bps: Decimal,
) -> tuple[Decimal, Decimal]:
    """Apply basis-point execution slippage to a reference price.

    BUY orders experience adverse upward price impact (`reference_price + slippage`),
    while SELL orders experience adverse downward price impact (`reference_price - slippage`).

    Args:
        reference_price: Quoted or bar open/exit price in INR before slippage.
        side: Order direction (`OrderSide.BUY` or `OrderSide.SELL`).
        slippage_bps: Slippage in basis points (1 bp = 0.01% = 0.0001).

    Returns:
        Tuple `(fill_price, per_unit_slippage)` rounded to 4 decimal places.
    """
    ref = _to_decimal(reference_price)
    bps = _to_decimal(slippage_bps)
    normalized_side = OrderSide(side)

    if ref <= Decimal("0"):
        raise ValueError("reference_price must be positive.")
    if bps < Decimal("0"):
        raise ValueError("slippage_bps must be non-negative.")

    per_unit_slippage = _q4(ref * bps / BPS_DIVISOR)
    if normalized_side == OrderSide.BUY:
        fill_price = _q4(ref + per_unit_slippage)
    else:
        fill_price = _q4(max(FOUR_DP, ref - per_unit_slippage))

    return fill_price, per_unit_slippage


def calculate_order_charges(
    turnover: Decimal,
    side: OrderSide,
    charge_profile: ChargeProfile,
    slippage_cost: Decimal = Decimal("0.00"),
    exchange: Exchange = Exchange.NSE,
) -> ChargeBreakdownModel:
    """Calculate exact Indian NSE equity charges in INR using Decimal arithmetic.

    Supports:
    - `ChargeProfile.NSE_CNC`: Delivery (INR 0 brokerage, 0.1% STT buy+sell,
      0.015% buy stamp, 0.00297% NSE exchange, 0.0002% SEBI/IPFT, 18% GST).
    - `ChargeProfile.NSE_MIS`: Intraday (`min(20.00, turnover * 0.03%)` brokerage,
      0.025% sell STT, 0.003% buy stamp, 0.00297% NSE exchange, 0.0002% SEBI/IPFT, 18% GST).
    - `ChargeProfile.RAW`: Zero brokerage and statutory charges.

    Note: `total` equals the sum of all rounded breakdown components including
    `slippage_cost` (`Decimal("0.00")` by default). When `fill_price` already
    embeds slippage, cash settlement deducts `total - slippage_cost`.

    Args:
        turnover: Executed order value (`quantity * fill_price`) in INR.
        side: `OrderSide.BUY` or `OrderSide.SELL`.
        charge_profile: Fee regime (`NSE_CNC`, `NSE_MIS`, or `RAW`).
        slippage_cost: Total INR slippage impact for display/accounting transparency.

    Returns:
        `ChargeBreakdownModel` with all amounts quantized to 2 decimal places.
    """
    turnover_d = _to_decimal(turnover)
    slippage_d = _to_decimal(slippage_cost)
    normalized_side = OrderSide(side)
    profile = ChargeProfile(charge_profile)

    if turnover_d < Decimal("0"):
        raise ValueError("turnover must be non-negative.")
    if slippage_d < Decimal("0"):
        raise ValueError("slippage_cost must be non-negative.")

    slippage_r = _q2(slippage_d)

    if profile == ChargeProfile.RAW or turnover_d == Decimal("0"):
        zero = Decimal("0.00")
        explanation = (
            "RAW zero-fee mode: ₹0 brokerage & statutory taxes"
            if profile == ChargeProfile.RAW
            else "Zero turnover: ₹0 brokerage & statutory taxes"
        )
        if slippage_r > zero:
            explanation += f" (modeled slippage impact ₹{slippage_r:,.2f})."
        return ChargeBreakdownModel(
            brokerage=zero,
            stt=zero,
            exchange_fee=zero,
            sebi_fee=zero,
            stamp_duty=zero,
            gst=zero,
            slippage_cost=slippage_r,
            total=slippage_r,
            charge_profile=profile,
            explanation=explanation,
        )

    exch_rate = BSE_EXCHANGE_FEE_RATE if exchange == Exchange.BSE else EXCHANGE_FEE_RATE
    exch_pct_label = "0.00375% BSE txn" if exchange == Exchange.BSE else "0.00297% NSE txn"
    exchange_raw = turnover_d * exch_rate
    sebi_raw = turnover_d * SEBI_FEE_RATE

    if profile == ChargeProfile.NSE_CNC:
        brokerage_raw = CNC_BROKERAGE_FLAT
        stt_raw = turnover_d * CNC_STT_RATE
        stamp_raw = (
            turnover_d * CNC_STAMP_RATE
            if normalized_side == OrderSide.BUY
            else Decimal("0.00")
        )
        profile_desc = "NSE Delivery (CNC): ₹0 brokerage, 0.1% STT (buy+sell), 0.015% buy stamp"
    else:  # ChargeProfile.NSE_MIS
        brokerage_raw = min(MIS_BROKERAGE_CAP, turnover_d * MIS_BROKERAGE_RATE)
        stt_raw = (
            turnover_d * MIS_STT_RATE
            if normalized_side == OrderSide.SELL
            else Decimal("0.00")
        )
        stamp_raw = (
            turnover_d * MIS_STAMP_RATE
            if normalized_side == OrderSide.BUY
            else Decimal("0.00")
        )
        profile_desc = (
            "NSE Intraday (MIS): min(₹20, 0.03%) brokerage, 0.025% sell STT, 0.003% buy stamp"
        )

    gst_raw = GST_RATE * (brokerage_raw + exchange_raw + sebi_raw)

    brokerage_r = _q2(brokerage_raw)
    stt_r = _q2(stt_raw)
    exchange_r = _q2(exchange_raw)
    sebi_r = _q2(sebi_raw)
    stamp_r = _q2(stamp_raw)
    gst_r = _q2(gst_raw)
    total_r = _q2(
        brokerage_r + stt_r + exchange_r + sebi_r + stamp_r + gst_r + slippage_r
    )

    explanation = f"{profile_desc}, {exch_pct_label}, 0.0002% SEBI/IPFT, 18% GST."
    if slippage_r > Decimal("0.00"):
        explanation += f" Includes ₹{slippage_r:,.2f} estimated slippage."

    return ChargeBreakdownModel(
        brokerage=brokerage_r,
        stt=stt_r,
        exchange_fee=exchange_r,
        sebi_fee=sebi_r,
        stamp_duty=stamp_r,
        gst=gst_r,
        slippage_cost=slippage_r,
        total=total_r,
        charge_profile=profile,
        explanation=explanation,
    )


def statutory_charges_total(breakdown: ChargeBreakdownModel) -> Decimal:
    """Return cash brokerage + statutory taxes excluding modeled slippage."""
    return _q2(breakdown.total - breakdown.slippage_cost)
