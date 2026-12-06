"""Simulated Indian equity transaction cost & brokerage calculator."""

from dataclasses import dataclass
from typing import Literal

ChargeMode = Literal["delivery", "intraday", "raw"]
OrderSide = Literal["BUY", "SELL"]

VALID_CHARGE_MODES = ("delivery", "intraday", "raw")


@dataclass(frozen=True)
class ChargeBreakdown:
    """Detailed Indian equity charge breakdown in INR."""

    brokerage: float
    stt: float
    exchange_fee: float
    sebi_fee: float
    stamp_duty: float
    gst: float
    total: float


def calculate_indian_charges(
    turnover: float,
    side: OrderSide,
    mode: ChargeMode = "delivery",
) -> ChargeBreakdown:
    """Calculate simulated NSE equity brokerage, STT, exchange fees, stamp duty, and GST.

    Args:
        turnover: Executed order value (quantity * price) in INR.
        side: 'BUY' or 'SELL'.
        mode: 'delivery' (CNC), 'intraday' (MIS), or 'raw' (zero fees).

    Returns:
        ChargeBreakdown rounded to 2 decimal places.
    """
    if turnover < 0:
        raise ValueError("Turnover must be non-negative.")
    if side not in ("BUY", "SELL"):
        raise ValueError(f"Invalid side: {side}")
    if mode not in VALID_CHARGE_MODES:
        raise ValueError(f"Invalid charge mode: {mode}")

    if mode == "raw" or turnover == 0:
        return ChargeBreakdown(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    # NSE equity exchange transaction charge (0.00297%) + SEBI + IPFT (0.0001% each)
    exchange_fee = turnover * 0.0000297
    sebi_fee = turnover * 0.000002

    if mode == "delivery":
        brokerage = 0.0
        stt = turnover * 0.001  # 0.1% on both buy and sell
        stamp_duty = turnover * 0.00015 if side == "BUY" else 0.0  # 0.015% buy only
    else:  # intraday
        brokerage = min(20.0, turnover * 0.0003)  # 0.03% capped at INR 20
        stt = turnover * 0.00025 if side == "SELL" else 0.0  # 0.025% sell only
        stamp_duty = turnover * 0.00003 if side == "BUY" else 0.0  # 0.003% buy only

    gst = 0.18 * (brokerage + exchange_fee + sebi_fee)

    brokerage_r = round(brokerage, 2)
    stt_r = round(stt, 2)
    exchange_r = round(exchange_fee, 2)
    sebi_r = round(sebi_fee, 2)
    stamp_r = round(stamp_duty, 2)
    gst_r = round(gst, 2)
    total_r = round(brokerage_r + stt_r + exchange_r + sebi_r + stamp_r + gst_r, 2)

    return ChargeBreakdown(
        brokerage=brokerage_r,
        stt=stt_r,
        exchange_fee=exchange_r,
        sebi_fee=sebi_r,
        stamp_duty=stamp_r,
        gst=gst_r,
        total=total_r,
    )
