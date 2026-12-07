"""Look-ahead bias sentinel and execution fidelity tests for the NSE backtester."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal

from app.quant.backtester import (
    _precompute_symbol_indicators,
    _slice_causal_indicators,
    evaluate_strategy_signal,
    run_backtest,
)
from app.quant.charges import apply_slippage, calculate_order_charges
from app.market_data.providers import IST
from app.schemas.backtest import BacktestRunRequest
from app.schemas.common import ChargeProfile, Exchange, OrderSide
from app.schemas.market import CandleBar


def _make_bar(day: date, open_p: Decimal, high_p: Decimal, low_p: Decimal, close_p: Decimal, vol: int = 500_000) -> CandleBar:
    return CandleBar(
        ts=datetime.combine(day, time(15, 30), tzinfo=IST),
        open=open_p,
        high=high_p,
        low=low_p,
        close=close_p,
        volume=vol,
    )


def _build_120_bar_regime_series(start_day: date = date(2024, 1, 1)) -> list[CandleBar]:
    """Construct a deterministic 120-bar daily series with multiple trend cycles before T=80."""
    bars: list[CandleBar] = []
    curr_day = start_day
    close = Decimal("1000.00")

    for idx in range(120):
        while curr_day.weekday() >= 5:
            curr_day += timedelta(days=1)

        if idx < 30:
            delta = Decimal("-5.00")
        elif idx < 51:
            delta = Decimal("15.00")
        elif idx < 69:
            delta = Decimal("-12.00")
        elif idx < 81:
            delta = Decimal("18.00")
        elif idx < 95:
            delta = Decimal("3.00")
        elif idx < 108:
            delta = Decimal("-8.00")
        else:
            delta = Decimal("10.00")

        open_p = close
        close_p = max(Decimal("50.00"), open_p + delta)
        high_p = max(open_p, close_p) + Decimal("5.00")
        low_p = max(Decimal("20.00"), min(open_p, close_p) - Decimal("5.00"))
        bars.append(_make_bar(curr_day, open_p, high_p, low_p, close_p))

        close = close_p
        curr_day += timedelta(days=1)

    return bars


def _mutate_after_cutoff(bars: list[CandleBar], cutoff_idx: int) -> list[CandleBar]:
    """Clone bars[0..cutoff_idx] identically and inject extreme +80%/-60% shocks after cutoff."""
    mutated = list(bars[: cutoff_idx + 1])
    prev_close = mutated[-1].close

    for offset, bar in enumerate(bars[cutoff_idx + 1 :]):
        if offset % 2 == 0:
            # Extreme +80% spike
            open_p = (prev_close * Decimal("1.75")).quantize(Decimal("0.01"))
            close_p = (prev_close * Decimal("1.80")).quantize(Decimal("0.01"))
            high_p = (close_p * Decimal("1.05")).quantize(Decimal("0.01"))
            low_p = (open_p * Decimal("0.98")).quantize(Decimal("0.01"))
        else:
            # Extreme -60% crash
            open_p = (prev_close * Decimal("0.45")).quantize(Decimal("0.01"))
            close_p = (prev_close * Decimal("0.40")).quantize(Decimal("0.01"))
            high_p = (open_p * Decimal("1.02")).quantize(Decimal("0.01"))
            low_p = (close_p * Decimal("0.95")).quantize(Decimal("0.01"))

        mutated.append(
            CandleBar(
                ts=bar.ts,
                open=open_p,
                high=max(open_p, close_p, high_p),
                low=max(Decimal("1.00"), min(open_p, close_p, low_p)),
                close=close_p,
                volume=bar.volume * 5,
            )
        )
        prev_close = close_p

    return mutated


class TestLookAheadBiasSentinel:
    def test_future_price_spikes_and_crashes_never_alter_entries_through_bar_t(self) -> None:
        cutoff_idx = 80
        baseline_bars = _build_120_bar_regime_series()
        mutated_bars = _mutate_after_cutoff(baseline_bars, cutoff_idx)

        assert baseline_bars[: cutoff_idx + 1] == mutated_bars[: cutoff_idx + 1]
        assert baseline_bars[cutoff_idx + 1 :] != mutated_bars[cutoff_idx + 1 :]

        cutoff_ts = baseline_bars[cutoff_idx].ts
        request = BacktestRunRequest(
            run_name="Look-Ahead Sentinel EMA Cross",
            strategy_template="EMA_CROSS",
            symbols=["RELIANCE"],
            exchange=Exchange.NSE,
            timeframe="1d",
            start_date=baseline_bars[0].ts.date(),
            end_date=baseline_bars[-1].ts.date(),
            in_sample_ratio=Decimal("0.60"),
            initial_capital=Decimal("100000.00"),
            position_size_pct=Decimal("25.00"),
            stop_loss_pct=Decimal("10.00"),
            target_pct=Decimal("15.00"),
            slippage_bps=Decimal("5.00"),
            charge_profile=ChargeProfile.NSE_CNC,
            params={"fast_period": 5, "slow_period": 15},
        )

        baseline_res = run_backtest(request, {"RELIANCE": baseline_bars}, data_source="TEST_FIXTURE")
        mutated_res = run_backtest(request, {"RELIANCE": mutated_bars}, data_source="TEST_FIXTURE")

        baseline_pre_t = [t for t in baseline_res.trades if t.entry_ts <= cutoff_ts]
        mutated_pre_t = [t for t in mutated_res.trades if t.entry_ts <= cutoff_ts]

        # Sanity: fixture must have actually entered trades at or before bar T=80
        assert len(baseline_pre_t) >= 2
        assert len(baseline_pre_t) == len(mutated_pre_t)

        for b_trade, m_trade in zip(baseline_pre_t, mutated_pre_t):
            assert b_trade.symbol == m_trade.symbol
            assert b_trade.entry_ts == m_trade.entry_ts
            assert b_trade.entry_price == m_trade.entry_price
            assert b_trade.quantity == m_trade.quantity
            assert b_trade.sample_split == m_trade.sample_split
            assert b_trade.regime_label == m_trade.regime_label
            if b_trade.exit_ts <= cutoff_ts:
                assert b_trade == m_trade

        # Equity curve up through bar T=80 must also be 100% invariant to post-T shocks
        assert baseline_res.equity_curve[: cutoff_idx + 1] == mutated_res.equity_curve[: cutoff_idx + 1]
        assert baseline_res.in_sample_cutoff == mutated_res.in_sample_cutoff

    def test_all_strategy_templates_signals_invariant_to_future_mutations(self) -> None:
        cutoff_idx = 80
        baseline_bars = _build_120_bar_regime_series()
        mutated_bars = _mutate_after_cutoff(baseline_bars, cutoff_idx)

        template_configs = [
            ("EMA_CROSS", {"fast_period": 5, "slow_period": 15}),
            ("SMA_CROSS", {"sma_fast_period": 5, "sma_slow_period": 15}),
            ("RSI_MEAN_REVERSION", {"rsi_period": 14, "oversold": 45, "exit_threshold": 65}),
            ("MACD_TREND", {"fast": 12, "slow": 26, "signal": 9}),
            ("BREAKOUT_20D", {"lookback": 10, "exit_lookback": 5}),
            ("BOLLINGER_MEAN_REVERSION", {"bb_period": 12, "bb_std": "1.8"}),
        ]

        for template, params in template_configs:
            ind_base = _precompute_symbol_indicators(baseline_bars, params)
            ind_mut = _precompute_symbol_indicators(mutated_bars, params)

            for k in range(cutoff_idx + 1):
                for has_pos in (False, True):
                    sig_base = evaluate_strategy_signal(
                        template,
                        baseline_bars[: k + 1],
                        _slice_causal_indicators(ind_base, k + 1),
                        params,
                        has_pos,
                    )
                    sig_mut = evaluate_strategy_signal(
                        template,
                        mutated_bars[: k + 1],
                        _slice_causal_indicators(ind_mut, k + 1),
                        params,
                        has_pos,
                    )
                    assert sig_base == sig_mut, (
                        f"Look-ahead leak detected in {template} at bar {k} (has_pos={has_pos})"
                    )


class TestBacktesterExecutionAndPartitions:
    def test_next_bar_open_execution_with_slippage_and_nse_charges(self) -> None:
        start = date(2024, 6, 3)
        bars: list[CandleBar] = []
        # Bars 0..4: flat consolidation inside [98, 102]
        for idx in range(5):
            day = start + timedelta(days=idx)
            bars.append(_make_bar(day, Decimal("100.00"), Decimal("102.00"), Decimal("98.00"), Decimal("100.00")))

        # Bar 5: closes at 105 > prior 5-bar high (102) -> triggers BUY signal at t=5
        bars.append(_make_bar(start + timedelta(days=5), Decimal("101.00"), Decimal("106.00"), Decimal("100.00"), Decimal("105.00")))
        # Bar 6: gaps up to open=110.00 -> must execute at bar[6].open + slippage!
        bars.append(_make_bar(start + timedelta(days=6), Decimal("110.00"), Decimal("114.00"), Decimal("108.00"), Decimal("112.00")))
        # Bars 7..8: drift gently without hitting SL/Target -> force closed at bar[8].close = 115.00
        bars.append(_make_bar(start + timedelta(days=7), Decimal("112.00"), Decimal("116.00"), Decimal("110.00"), Decimal("114.00")))
        bars.append(_make_bar(start + timedelta(days=8), Decimal("114.00"), Decimal("117.00"), Decimal("112.00"), Decimal("115.00")))

        req = BacktestRunRequest(
            run_name="Next Bar Open Check",
            strategy_template="BREAKOUT_20D",
            symbols=["TCS"],
            exchange=Exchange.NSE,
            timeframe="1d",
            start_date=bars[0].ts.date(),
            end_date=bars[-1].ts.date(),
            in_sample_ratio=Decimal("0.70"),
            initial_capital=Decimal("100000.00"),
            position_size_pct=Decimal("50.00"),
            stop_loss_pct=Decimal("40.00"),
            target_pct=Decimal("90.00"),
            slippage_bps=Decimal("10.00"),
            charge_profile=ChargeProfile.NSE_CNC,
            params={"lookback": 5, "exit_lookback": 3},
        )

        result = run_backtest(req, {"TCS": bars}, data_source="TEST_FIXTURE")
        assert len(result.trades) == 1
        trade = result.trades[0]

        expected_entry, _ = apply_slippage(Decimal("110.00"), OrderSide.BUY, Decimal("10.00"))
        assert trade.entry_ts == bars[6].ts
        assert trade.entry_price == expected_entry
        assert trade.quantity == Decimal("454")
        assert trade.exit_ts == bars[8].ts
        assert trade.exit_reason == "END_OF_BACKTEST"

        expected_exit, _ = apply_slippage(Decimal("115.00"), OrderSide.SELL, Decimal("10.00"))
        assert trade.exit_price == expected_exit

        buy_fee = calculate_order_charges(
            (Decimal("454") * expected_entry).quantize(Decimal("0.01")),
            OrderSide.BUY,
            ChargeProfile.NSE_CNC,
        ).total
        sell_fee = calculate_order_charges(
            (Decimal("454") * expected_exit).quantize(Decimal("0.01")),
            OrderSide.SELL,
            ChargeProfile.NSE_CNC,
        ).total
        assert trade.total_costs == (buy_fee + sell_fee).quantize(Decimal("0.01"))

    def test_in_sample_out_of_sample_regimes_and_survivorship_caveat(self) -> None:
        bars = _build_120_bar_regime_series()
        req = BacktestRunRequest(
            run_name="IS/OOS & Regime Partition Test",
            strategy_template="EMA_CROSS",
            symbols=["RELIANCE"],
            exchange=Exchange.NSE,
            timeframe="1d",
            start_date=bars[0].ts.date(),
            end_date=bars[-1].ts.date(),
            in_sample_ratio=Decimal("0.60"),
            initial_capital=Decimal("100000.00"),
            position_size_pct=Decimal("20.00"),
            stop_loss_pct=Decimal("4.00"),
            target_pct=Decimal("8.00"),
            slippage_bps=Decimal("5.00"),
            charge_profile=ChargeProfile.NSE_CNC,
            params={"fast_period": 5, "slow_period": 15},
        )

        result = run_backtest(req, {"RELIANCE": bars}, data_source="TEST_FIXTURE")
        assert result.in_sample_cutoff is not None
        assert result.metrics.total_trades >= 2

        is_trades = [t for t in result.trades if t.sample_split == "IN_SAMPLE"]
        oos_trades = [t for t in result.trades if t.sample_split == "OUT_OF_SAMPLE"]
        assert len(is_trades) + len(oos_trades) == result.metrics.total_trades
        assert result.in_sample_metrics.total_trades == len(is_trades)
        assert result.out_of_sample_metrics.total_trades == len(oos_trades)
        for t in is_trades:
            assert t.entry_ts.date() <= result.in_sample_cutoff
        for t in oos_trades:
            assert t.entry_ts.date() >= result.in_sample_cutoff

        regimes = [rb.regime for rb in result.regime_breakdown]
        assert regimes == ["BULL", "BEAR", "SIDEWAYS"]
        assert sum(rb.trades for rb in result.regime_breakdown) == result.metrics.total_trades
        assert sum(
            (rb.net_pnl for rb in result.regime_breakdown), Decimal("0.00")
        ) == sum((t.net_pnl for t in result.trades), Decimal("0.00"))

        assert len(result.universe_caveat.strip()) > 20
        assert "survivorship" in result.universe_caveat.lower()
        assert "delisted" in result.universe_caveat.lower()
