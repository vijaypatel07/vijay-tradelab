from __future__ import annotations

from decimal import Decimal

import pytest

from signals.config import CostConfig, load_config
from signals.costs import apply_slippage, order_charges


def test_slippage_is_adverse_and_rounded() -> None:
    buy = apply_slippage(100.0, "BUY", 10.0)
    sell = apply_slippage(100.0, "SELL", 10.0)
    assert buy == Decimal("100.1000")
    assert sell == Decimal("99.9000")
    assert sell < Decimal("100") < buy
    assert apply_slippage(100.0, "BUY", 0.0) == Decimal("100.0000")
    # Tiny price cannot go non-positive after sell slippage.
    assert apply_slippage(0.0001, "SELL", 100.0) == Decimal("0.0001")


def test_slippage_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError):
        apply_slippage(0.0, "BUY", 10.0)
    with pytest.raises(ValueError):
        apply_slippage(100.0, "BUY", -1.0)
    with pytest.raises(ValueError):
        apply_slippage(100.0, "HOLD", 10.0)


def test_default_delivery_charges_hand_computed() -> None:
    cfg = load_config()
    costs = cfg.backtest.costs
    buy = order_charges(100_000, "BUY", costs)
    # Defaults: zero brokerage, 0.1% STT, 0.00297% exchange, 0.0001% SEBI,
    # 0.015% stamp (buy), 18% GST on brokerage+exchange+SEBI, DP on sell.
    assert buy.brokerage == Decimal("0.00")
    assert buy.stt == Decimal("100.00")
    assert buy.exchange_fee == Decimal("2.97")
    assert buy.sebi_fee == Decimal("0.10")
    assert buy.stamp_duty == Decimal("15.00")
    assert buy.gst == Decimal("0.55")
    assert buy.dp_charge == Decimal("0.00")
    assert buy.total == Decimal("118.62")

    sell = order_charges(100_000, "SELL", costs)
    assert sell.stt == Decimal("100.00")
    assert sell.exchange_fee == Decimal("2.97")
    assert sell.sebi_fee == Decimal("0.10")
    assert sell.stamp_duty == Decimal("0.00")
    assert sell.gst == Decimal("0.55")
    assert sell.dp_charge == Decimal("15.93")
    assert sell.total == Decimal("119.55")


def test_brokerage_cap_flat_and_gst_base() -> None:
    costs = CostConfig(
        brokerage_flat=5.0,
        brokerage_pct=0.1,
        brokerage_cap=20.0,
        stt_buy_pct=0.0,
        stt_sell_pct=0.0,
        exchange_fee_pct=0.0,
        sebi_fee_pct=0.0,
        stamp_duty_buy_pct=0.0,
        gst_pct=18.0,
        dp_charge_per_sell=0.0,
        slippage_bps=0.0,
    )
    # 0.1% of 100,000 = 100, capped at 20; GST = 18% of 20 = 3.60.
    high = order_charges(100_000, "BUY", costs)
    assert high.brokerage == Decimal("20.00")
    assert high.gst == Decimal("3.60")
    assert high.total == Decimal("23.60")
    # Small turnover: max(flat 5, 0.1%) = 5; GST 0.90.
    low = order_charges(1_000, "BUY", costs)
    assert low.brokerage == Decimal("5.00")
    assert low.gst == Decimal("0.90")
    assert low.total == Decimal("5.90")
    # SELL has no stamp; DP only when configured.
    assert order_charges(1_000, "SELL", costs).stamp_duty == Decimal("0.00")


def test_zero_cost_config_is_all_zero() -> None:
    costs = CostConfig(
        brokerage_flat=0.0,
        brokerage_pct=0.0,
        brokerage_cap=0.0,
        stt_buy_pct=0.0,
        stt_sell_pct=0.0,
        exchange_fee_pct=0.0,
        sebi_fee_pct=0.0,
        stamp_duty_buy_pct=0.0,
        gst_pct=0.0,
        dp_charge_per_sell=0.0,
        slippage_bps=0.0,
    )
    for side in ("BUY", "SELL"):
        assert order_charges(50_000, side, costs).total == Decimal("0.00")
