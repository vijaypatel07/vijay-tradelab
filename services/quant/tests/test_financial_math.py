"""Exact Decimal unit tests for NSE charges, slippage, metrics, and risk guards."""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import pytest

from app.quant.charges import (
    apply_slippage,
    calculate_order_charges,
    statutory_charges_total,
)
from app.quant.metrics import compute_performance_metrics
from app.quant.risk import (
    calculate_position_size,
    compute_trade_risk_metrics,
    detect_consecutive_losses,
    evaluate_pretrade_risk,
)
from app.schemas.common import (
    ChargeProfile,
    Exchange,
    FreshnessTier,
    OrderSide,
    Segment,
)
from app.schemas.trading import PortfolioSummary, PositionView


def _make_portfolio_summary(
    *,
    net_equity: Decimal = Decimal("100000.00"),
    today_realized_pnl: Decimal = Decimal("0.00"),
    daily_loss_limit_pct: Decimal = Decimal("3.00"),
    daily_loss_breached: bool = False,
    max_trade_risk_pct: Decimal = Decimal("1.00"),
    max_sector_exposure_pct: Decimal = Decimal("35.00"),
) -> PortfolioSummary:
    return PortfolioSummary(
        id="00000000-0000-0000-0000-000000000101",
        name="Risk Fixture Portfolio",
        market=Exchange.NSE,
        currency="INR",
        charge_profile=ChargeProfile.NSE_CNC,
        initial_capital=Decimal("100000.00"),
        cash_balance=net_equity,
        invested_cost=Decimal("0.00"),
        market_value=Decimal("0.00"),
        unrealized_pnl=Decimal("0.00"),
        realized_pnl=today_realized_pnl,
        total_fees_paid=Decimal("0.00"),
        net_equity=net_equity,
        net_return_pct=Decimal("0.00"),
        today_realized_pnl=today_realized_pnl,
        daily_loss_limit_pct=daily_loss_limit_pct,
        daily_loss_breached=daily_loss_breached,
        max_trade_risk_pct=max_trade_risk_pct,
        max_sector_exposure_pct=max_sector_exposure_pct,
        created_at=datetime(2025, 1, 1, 9, 15, tzinfo=timezone.utc),
    )


def _make_position(
    *,
    symbol: str,
    sector: str,
    market_value: Decimal,
    qty: Decimal = Decimal("10.0000"),
) -> PositionView:
    price = (market_value / qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return PositionView(
        id=f"pos-{symbol}",
        portfolio_id="00000000-0000-0000-0000-000000000101",
        symbol=symbol,
        exchange=Exchange.NSE,
        segment=Segment.CNC,
        sector=sector,
        quantity=qty,
        avg_entry_price=price,
        open_buy_fees=Decimal("25.00"),
        current_price=price,
        market_value=market_value,
        unrealized_pnl=Decimal("0.00"),
        unrealized_pct=Decimal("0.00"),
        planned_sl=price * Decimal("0.95"),
        planned_target=price * Decimal("1.10"),
        data_source="TEST_FIXTURE",
        data_freshness=FreshnessTier.DELAYED,
    )


class TestNSEChargesAndSlippage:
    def test_nse_cnc_delivery_buy_and_sell_exact_decimal(self) -> None:
        turnover = Decimal("100000.00")

        buy_charges = calculate_order_charges(
            turnover=turnover,
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_CNC,
        )
        assert buy_charges.brokerage == Decimal("0.00")
        assert buy_charges.stt == Decimal("100.00")
        assert buy_charges.exchange_fee == Decimal("2.97")
        assert buy_charges.sebi_fee == Decimal("0.20")
        assert buy_charges.stamp_duty == Decimal("15.00")
        # 18% GST on (0 + 2.97 + 0.20) = 0.5706 -> 0.57
        assert buy_charges.gst == Decimal("0.57")
        assert buy_charges.slippage_cost == Decimal("0.00")
        assert buy_charges.total == Decimal("118.74")

        sell_charges = calculate_order_charges(
            turnover=turnover,
            side=OrderSide.SELL,
            charge_profile=ChargeProfile.NSE_CNC,
        )
        assert sell_charges.brokerage == Decimal("0.00")
        assert sell_charges.stt == Decimal("100.00")
        assert sell_charges.exchange_fee == Decimal("2.97")
        assert sell_charges.sebi_fee == Decimal("0.20")
        assert sell_charges.stamp_duty == Decimal("0.00")
        assert sell_charges.gst == Decimal("0.57")
        assert sell_charges.total == Decimal("103.74")

    def test_nse_mis_intraday_20_rupee_cap_at_high_turnover(self) -> None:
        turnover = Decimal("200000.00")  # 0.03% = ₹60, must cap at ₹20.00

        buy_mis = calculate_order_charges(
            turnover=turnover,
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_MIS,
        )
        assert buy_mis.brokerage == Decimal("20.00")
        assert buy_mis.stt == Decimal("0.00")
        assert buy_mis.exchange_fee == Decimal("5.94")
        assert buy_mis.sebi_fee == Decimal("0.40")
        assert buy_mis.stamp_duty == Decimal("6.00")
        # 18% * (20.00 + 5.94 + 0.40) = 4.7412 -> 4.74
        assert buy_mis.gst == Decimal("4.74")
        assert buy_mis.total == Decimal("37.08")

        sell_mis = calculate_order_charges(
            turnover=turnover,
            side=OrderSide.SELL,
            charge_profile=ChargeProfile.NSE_MIS,
        )
        assert sell_mis.brokerage == Decimal("20.00")
        assert sell_mis.stt == Decimal("50.00")
        assert sell_mis.exchange_fee == Decimal("5.94")
        assert sell_mis.sebi_fee == Decimal("0.40")
        assert sell_mis.stamp_duty == Decimal("0.00")
        assert sell_mis.gst == Decimal("4.74")
        assert sell_mis.total == Decimal("81.08")

    def test_nse_mis_proportional_brokerage_below_cap_and_small_tickets(self) -> None:
        # Mid ticket below ₹66,666.67 cap boundary
        mid_mis = calculate_order_charges(
            turnover=Decimal("50000.00"),
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_MIS,
        )
        assert mid_mis.brokerage == Decimal("15.00")
        assert mid_mis.exchange_fee == Decimal("1.49")
        assert mid_mis.sebi_fee == Decimal("0.10")
        assert mid_mis.stamp_duty == Decimal("1.50")
        assert mid_mis.gst == Decimal("2.99")
        assert mid_mis.total == Decimal("21.08")

        # Small ₹200 ticket: 0.03% = ₹0.06 (< ₹20 cap)
        small_200 = calculate_order_charges(
            turnover=Decimal("200.00"),
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_MIS,
        )
        assert small_200.brokerage == Decimal("0.06")
        assert small_200.stt == Decimal("0.00")
        assert small_200.exchange_fee == Decimal("0.01")
        assert small_200.sebi_fee == Decimal("0.00")
        assert small_200.stamp_duty == Decimal("0.01")
        assert small_200.gst == Decimal("0.01")
        assert small_200.total == Decimal("0.09")

        # Tiny ₹150 ticket: 0.03% = 0.045 -> ROUND_HALF_UP to ₹0.05
        small_150 = calculate_order_charges(
            turnover=Decimal("150.00"),
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_MIS,
        )
        assert small_150.brokerage == Decimal("0.05")
        assert small_150.gst == Decimal("0.01")
        assert small_150.total == Decimal("0.06")

    def test_raw_profile_and_zero_turnover_return_zero_statutory_charges(self) -> None:
        raw = calculate_order_charges(
            turnover=Decimal("100000.00"),
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.RAW,
        )
        assert raw.brokerage == Decimal("0.00")
        assert raw.stt == Decimal("0.00")
        assert raw.exchange_fee == Decimal("0.00")
        assert raw.sebi_fee == Decimal("0.00")
        assert raw.stamp_duty == Decimal("0.00")
        assert raw.gst == Decimal("0.00")
        assert raw.slippage_cost == Decimal("0.00")
        assert raw.total == Decimal("0.00")

        raw_with_slip = calculate_order_charges(
            turnover=Decimal("100000.00"),
            side=OrderSide.SELL,
            charge_profile=ChargeProfile.RAW,
            slippage_cost=Decimal("25.50"),
        )
        assert raw_with_slip.slippage_cost == Decimal("25.50")
        assert raw_with_slip.total == Decimal("25.50")
        assert statutory_charges_total(raw_with_slip) == Decimal("0.00")

        zero_cnc = calculate_order_charges(
            turnover=Decimal("0.00"),
            side=OrderSide.BUY,
            charge_profile=ChargeProfile.NSE_CNC,
        )
        assert zero_cnc.total == Decimal("0.00")
        assert zero_cnc.stt == Decimal("0.00")

    def test_apply_slippage_directional_and_boundary_guards(self) -> None:
        buy_fill, buy_slip = apply_slippage(
            Decimal("1000.00"), OrderSide.BUY, Decimal("5.00")
        )
        assert buy_slip == Decimal("0.5000")
        assert buy_fill == Decimal("1000.5000")
        assert buy_fill > Decimal("1000.00")

        sell_fill, sell_slip = apply_slippage(
            Decimal("1000.00"), OrderSide.SELL, Decimal("5.00")
        )
        assert sell_slip == Decimal("0.5000")
        assert sell_fill == Decimal("999.5000")
        assert sell_fill < Decimal("1000.00")

        zero_fill, zero_slip = apply_slippage(
            Decimal("2500.00"), OrderSide.BUY, Decimal("0.00")
        )
        assert zero_slip == Decimal("0.0000")
        assert zero_fill == Decimal("2500.0000")

        # Floor guard prevents negative/zero sell price under extreme slippage
        clamped_fill, _ = apply_slippage(
            Decimal("0.0010"), OrderSide.SELL, Decimal("20000")
        )
        assert clamped_fill == Decimal("0.0001")

        with pytest.raises(ValueError):
            apply_slippage(Decimal("0.00"), OrderSide.BUY, Decimal("5.00"))
        with pytest.raises(ValueError):
            apply_slippage(Decimal("100.00"), OrderSide.BUY, Decimal("-1.00"))


class TestPerformanceMetrics:
    def test_hand_calculated_mixed_trades_kpis_and_drawdown(self) -> None:
        t0 = datetime(2025, 1, 1, 15, 30, tzinfo=timezone.utc)
        initial_cap = Decimal("100000.00")
        pnls = [
            Decimal("10000.00"),
            Decimal("-11000.00"),
            Decimal("6000.00"),
            Decimal("-1500.00"),
        ]
        costs = [
            Decimal("100.00"),
            Decimal("120.00"),
            Decimal("90.00"),
            Decimal("40.00"),
        ]
        equity_series = [
            (t0, Decimal("100000.00")),
            (t0 + timedelta(days=1), Decimal("110000.00")),
            (t0 + timedelta(days=2), Decimal("99000.00")),
            (t0 + timedelta(days=3), Decimal("105000.00")),
            (t0 + timedelta(days=4), Decimal("103500.00")),
        ]

        summary, curve = compute_performance_metrics(
            trade_pnls=pnls,
            total_costs_list=costs,
            initial_capital=initial_cap,
            equity_series=equity_series,
            timeframe="1d",
        )

        assert summary.total_trades == 4
        assert summary.winning_trades == 2
        assert summary.losing_trades == 2
        assert summary.win_rate_pct == Decimal("50.00")
        assert summary.avg_win == Decimal("8000.00")
        assert summary.avg_loss == Decimal("6250.00")
        # 16000 / 12500 = 1.28 exact
        assert summary.profit_factor == Decimal("1.28")
        # (0.5 * 8000) - (0.5 * 6250) = 875.00 exact
        assert summary.expectancy == Decimal("875.00")
        assert summary.max_drawdown_inr == Decimal("11000.00")
        assert summary.max_drawdown_pct == Decimal("10.00")
        assert summary.final_equity == Decimal("103500.00")
        assert summary.net_return_pct == Decimal("3.50")
        assert summary.total_costs == Decimal("350.00")

        assert len(curve) == 5
        assert curve[2].drawdown_pct == Decimal("-10.00")
        assert curve[0].drawdown_pct == Decimal("0.00")

        # Verify Sharpe & Sortino against exact hand calculation
        rets = [0.1, -0.1, 6000.0 / 99000.0, -1500.0 / 105000.0]
        mean_r = sum(rets) / len(rets)
        std_r = math.sqrt(sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1))
        downside_r = math.sqrt(sum((min(0.0, r) ** 2) for r in rets) / len(rets))
        expected_sharpe = Decimal(f"{(mean_r / std_r) * math.sqrt(252):.10f}").quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        expected_sortino = Decimal(
            f"{(mean_r / downside_r) * math.sqrt(252):.10f}"
        ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

        assert summary.sharpe_ratio == expected_sharpe
        assert summary.sortino_ratio == expected_sortino

    def test_zero_loss_returns_none_profit_factor_and_safe_sortino(self) -> None:
        t0 = datetime(2025, 1, 1, 15, 30, tzinfo=timezone.utc)
        summary, _ = compute_performance_metrics(
            trade_pnls=[Decimal("500.00"), Decimal("1000.00")],
            total_costs_list=[Decimal("20.00"), Decimal("25.00")],
            initial_capital=Decimal("100000.00"),
            equity_series=[
                (t0, Decimal("100000.00")),
                (t0 + timedelta(days=1), Decimal("100500.00")),
                (t0 + timedelta(days=2), Decimal("101500.00")),
            ],
            timeframe="1d",
        )

        assert summary.profit_factor is None
        assert summary.win_rate_pct == Decimal("100.00")
        assert summary.losing_trades == 0
        assert summary.avg_loss == Decimal("0.00")
        assert summary.sortino_ratio == Decimal("0.0000")
        assert summary.max_drawdown_pct == Decimal("0.00")

    def test_zero_trades_and_zero_variance_safety(self) -> None:
        empty_summary, empty_curve = compute_performance_metrics(
            trade_pnls=[],
            total_costs_list=[],
            initial_capital=Decimal("100000.00"),
            equity_series=[],
            timeframe="1d",
        )
        assert empty_summary.total_trades == 0
        assert empty_summary.win_rate_pct == Decimal("0.00")
        assert empty_summary.profit_factor == Decimal("0.00")
        assert empty_summary.expectancy == Decimal("0.00")
        assert empty_summary.sharpe_ratio == Decimal("0.0000")
        assert empty_summary.sortino_ratio == Decimal("0.0000")
        assert empty_summary.final_equity == Decimal("100000.00")
        assert empty_curve == []

        t0 = datetime(2025, 1, 1, 15, 30, tzinfo=timezone.utc)
        flat_summary, _ = compute_performance_metrics(
            trade_pnls=[],
            total_costs_list=[],
            initial_capital=Decimal("100000.00"),
            equity_series=[
                (t0, Decimal("100000.00")),
                (t0 + timedelta(days=1), Decimal("100000.00")),
                (t0 + timedelta(days=2), Decimal("100000.00")),
                (t0 + timedelta(days=3), Decimal("100000.00")),
            ],
            timeframe="1d",
        )
        assert flat_summary.sharpe_ratio == Decimal("0.0000")
        assert flat_summary.sortino_ratio == Decimal("0.0000")
        assert flat_summary.max_drawdown_pct == Decimal("0.00")


class TestRiskEngine:
    def test_calculate_position_size_and_trade_risk_metrics(self) -> None:
        # 1% of ₹1,00,000 = ₹1,000; ₹50 risk/share -> 20 shares
        assert calculate_position_size(
            equity=Decimal("100000"),
            risk_pct=Decimal("1.00"),
            entry_price=Decimal("2500"),
            stop_loss=Decimal("2450"),
        ) == Decimal("20")

        # Floor rounding: ₹1,000 / ₹60 = 16.666 -> 16 shares
        assert calculate_position_size(
            equity=Decimal("100000"),
            risk_pct=Decimal("1.00"),
            entry_price=Decimal("2500"),
            stop_loss=Decimal("2440"),
        ) == Decimal("16")

        # Invalid stop-loss (SL >= entry or non-positive) returns 0
        assert calculate_position_size(
            Decimal("100000"), Decimal("1.00"), Decimal("2500"), Decimal("2500")
        ) == Decimal("0")
        assert calculate_position_size(
            Decimal("100000"), Decimal("1.00"), Decimal("2500"), Decimal("2600")
        ) == Decimal("0")

        risk_inr, risk_pct, rr_ratio = compute_trade_risk_metrics(
            entry_price=Decimal("1000.00"),
            quantity=Decimal("25"),
            planned_sl=Decimal("980.00"),
            planned_target=Decimal("1060.00"),
            equity=Decimal("100000.00"),
        )
        assert risk_inr == Decimal("500.00")
        assert risk_pct == Decimal("0.50")
        assert rr_ratio == Decimal("3.00")

    def test_detect_consecutive_losses_resets_on_win_or_breakeven(self) -> None:
        pnls = [
            Decimal("-100.00"),
            Decimal("-200.00"),
            Decimal("0.00"),       # breakeven resets streak
            Decimal("-50.00"),
            Decimal("-75.00"),
            Decimal("-125.00"),
            Decimal("300.00"),     # win resets current streak
            Decimal("-40.00"),
        ]
        current_streak, max_streak = detect_consecutive_losses(pnls)
        assert current_streak == 1
        assert max_streak == 3

    def test_evaluate_pretrade_risk_daily_loss_sector_and_tilt_alerts(self) -> None:
        summary = _make_portfolio_summary(
            net_equity=Decimal("100000.00"),
            today_realized_pnl=Decimal("-3200.00"),  # exceeds -3.00% (-₹3,000) limit
            daily_loss_limit_pct=Decimal("3.00"),
            max_trade_risk_pct=Decimal("1.00"),
            max_sector_exposure_pct=Decimal("35.00"),
        )
        existing_it = _make_position(
            symbol="TCS",
            sector="IT",
            market_value=Decimal("30000.00"),
            qty=Decimal("10.0000"),
        )

        warnings = evaluate_pretrade_risk(
            portfolio=summary,
            side=OrderSide.BUY,
            symbol="INFY",
            sector="IT",
            quantity=Decimal("10"),
            reference_price=Decimal("1000.00"),  # +₹10,000 IT -> 40% > 35%
            planned_sl=Decimal("850.00"),        # ₹1,500 risk = 1.5% > 1.0%
            positions=[existing_it],
            recent_closed_pnls=[
                Decimal("-100.00"),
                Decimal("-200.00"),
                Decimal("-300.00"),
            ],
        )

        joined = " | ".join(warnings).lower()
        assert "daily loss limit breached" in joined
        assert "per-trade risk" in joined
        assert "sector concentration warning" in joined
        assert "consecutive loss tilt alert" in joined
