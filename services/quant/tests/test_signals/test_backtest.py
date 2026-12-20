from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from signals.backtest import (
    _OpenPosition,
    _weekly_trail_reason,
    build_report_payload,
    compute_split_date,
    main as backtest_main,
    run_backtest,
    run_sensitivity_grid,
    simulate_symbol,
)
from signals.calendar import load_exchange_calendar
from signals.config import CostConfig, load_config
from signals.costs import apply_slippage, order_charges
from signals.data import UnknownEarningsCalendar
from signals.models import CoreSignal, EvaluationContext, EarningsInfo
from signals.precompute import compute_snapshot
from signals.prepared import prepare_symbol
from signals.reporting import compute_metrics, split_metrics
from signals.engine import evaluate_position
from signals.strategies.positional import (
    positional_candidate_mask,
    positional_screen,
)
from signals.strategies.swing import swing_candidate_mask, swing_screen
from signals.trade_plan import trade_plan
from signals.universe import load_snapshot, save_snapshot_atomic, snapshot_is_fresh
from signals_test_helpers import (
    base_uptrend,
    clean_calendar,
    make_regime,
    nifty_for,
    positional_breakout_frame,
    positional_pullback_frame,
    swing_breakout_frame,
    swing_pullback_frame,
)


ZERO_COSTS = CostConfig(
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


@pytest.fixture(scope="module")
def base_cfg():
    return load_config()


@pytest.fixture(scope="module")
def zero_cfg(base_cfg):
    return base_cfg.replace_section("backtest", costs=ZERO_COSTS)


def _frame(bars: list[tuple[float, float, float, float, float]], start: str = "2024-01-01") -> pd.DataFrame:
    dates = pd.bdate_range(start, periods=len(bars))
    frame = pd.DataFrame(
        [list(b) for b in bars],
        columns=["open", "high", "low", "close", "volume"],
        index=dates,
    )
    frame.index.name = "date"
    return frame.astype(float)


def _append_bars(frame: pd.DataFrame, bars: list[tuple[float, float, float, float, float]]) -> pd.DataFrame:
    start = frame.index[-1] + pd.offsets.BDay(1)
    dates = pd.bdate_range(start=start, periods=len(bars))
    extra = pd.DataFrame(
        [list(b) for b in bars],
        columns=["open", "high", "low", "close", "volume"],
        index=dates,
    )
    extra.index.name = "date"
    out = pd.concat([frame, extra.astype(float)])
    out.index.name = "date"
    return out


def _buy_signal(
    cfg,
    mode: str,
    symbol: str,
    as_of: date,
    *,
    trigger: float | None = 99.0,
    stop_raw: float | None = 95.0,
    atr: float | None = 4.0,
    resistance: float | None = None,
    avg_volume: float | None = 1_000_000.0,
    setup: str = "B",
) -> CoreSignal:
    plan = trade_plan(
        mode=mode,
        entry_ref=100.0,
        stop_raw=stop_raw,
        atr=atr,
        avg_volume=avg_volume,
        resistance=resistance,
        capital=cfg.general.capital_inr,
        config=cfg,
        setup=setup,
    ).plan
    return CoreSignal(
        symbol=symbol,
        exchange="NSE",
        mode=mode,  # type: ignore[arg-type]
        status="BUY",
        confidence=90,
        summary="test",
        checklist=(),
        regime=None,  # type: ignore[arg-type]
        plan=plan,
        setup=setup,
        flags=("results_calendar_unknown",),
        as_of_session=as_of,
        data_timestamp="",
        weekly_completed_through=None,
        last_close=100.0,
        trigger_level=trigger,
        stop_raw=stop_raw,
        resistance=resistance,
        atr_value=atr,
        avg_volume=avg_volume,
        entry_qualified=True,
    )


def _wait_signal(mode: str, symbol: str, as_of: date) -> CoreSignal:
    return CoreSignal(
        symbol=symbol,
        exchange="NSE",
        mode=mode,  # type: ignore[arg-type]
        status="WAIT",
        confidence=0,
        summary="test wait",
        checklist=(),
        regime=None,  # type: ignore[arg-type]
        plan=None,
        setup=None,
        flags=(),
        as_of_session=as_of,
        data_timestamp="",
        weekly_completed_through=None,
        last_close=100.0,
        trigger_level=None,
        stop_raw=None,
        resistance=None,
        atr_value=None,
        avg_volume=None,
    )


def _fake_fn(
    mode: str,
    *,
    buy_dates: dict[date, dict] | None = None,
    always: dict | None = None,
    calls: list | None = None,
):
    buy_dates = buy_dates or {}

    def fn(prep, pos, ctx, config):
        day = prep.d.dates[pos].date()
        if calls is not None:
            calls.append((day, config, prep.d.dates[-1].date()))
        if always is not None:
            return _buy_signal(config, mode, prep.symbol, day, **always)
        params = buy_dates.get(day)
        if params is not None:
            return _buy_signal(config, mode, prep.symbol, day, **params)
        return _wait_signal(mode, prep.symbol, day)

    return fn


def _run_fake(prep, cfg, fn, start: date | None = None, end: date | None = None, split_date: date | None = None):
    start = start or prep.d.dates[0].date()
    end = end or prep.d.dates[-1].date()
    split = split_date or end
    ctx = lambda p, pos: EvaluationContext(as_of=p.d.dates[pos].date())
    return simulate_symbol(
        prep,
        cfg,
        start=start,
        end=end,
        split_date=split,
        context_for_pos=ctx,
        signal_fn=fn,
    )


def _prep(frame: pd.DataFrame, mode: str, cfg) -> object:
    return prepare_symbol("TEST", frame, mode, cfg, clean_calendar())


# ---------------------------------------------------------------------------
# Entry timing and gap policy
# ---------------------------------------------------------------------------
def test_signal_at_close_enters_next_open_never_same_day(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),     # signal day
        (102.0, 102.5, 101.5, 102.0, 1_000_000.0), # next open above trigger
    ])
    prep = _prep(frame, "swing", zero_cfg)
    signal_day = frame.index[0].date()
    fn = _fake_fn("swing", buy_dates={signal_day: {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, skipped = _run_fake(prep, zero_cfg, fn)
    assert len(trades) == 1
    trade = trades[0]
    assert trade.signal_date == signal_day
    assert trade.entry_date == frame.index[1].date()
    assert trade.entry_date > trade.signal_date
    assert trade.entry_reference_open == 102.0
    assert trade.entry_price == 102.0
    # Entry bar's high 102.5 did not hit T1 (102 + 1.5*(102-95) = 112.50).
    assert trade.target_1 == 112.50
    assert trade.target_2 == 123.00
    # Position was still open at the final bar, so it is force-closed at that close.
    assert trade.final_exit_reason == "END_OF_DATA"
    assert trade.exit_date == frame.index[1].date()
    assert trade.holding_days == 1
    assert not any(k.startswith("gap_below") for k in skipped)


def test_signal_on_last_bar_never_enters(zero_cfg) -> None:
    frame = _frame([(98.0, 99.5, 97.0, 99.0, 1_000_000.0)])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {}})
    trades, skipped = _run_fake(prep, zero_cfg, fn)
    assert trades == []
    assert skipped.get("signal_on_last_bar") == 1


def test_gap_open_below_trigger_skips_entry(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (98.90, 99.0, 98.0, 98.5, 1_000_000.0),  # open below trigger 99.0
        (99.5, 100.0, 99.0, 99.8, 1_000_000.0),
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0}})
    trades, skipped = _run_fake(prep, zero_cfg, fn)
    assert trades == []
    assert skipped["gap_below_trigger"] == 1


def test_gap_open_above_trigger_revalidates_plan_rejects_too_wide(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (130.0, 131.0, 129.0, 130.0, 1_000_000.0),  # gap up: risk 35 > 2.5*4 = 10
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, skipped = _run_fake(prep, zero_cfg, fn)
    assert trades == []
    assert skipped.get("plan_invalid_at_open:RISK_TOO_WIDE") == 1


def test_gap_open_plan_rejected_when_resistance_below_t1(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.0, 101.0, 1_000_000.0),
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn(
        "swing",
        buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0, "resistance": 108.0}},
    )
    trades, skipped = _run_fake(prep, zero_cfg, fn)
    assert trades == []
    # At fill 101, R=6, T1=110 > resistance 108.
    assert skipped.get("plan_invalid_at_open:RESISTANCE_BELOW_T1") == 1


# ---------------------------------------------------------------------------
# Swing exits, stop-first, entry-bar exits, time-stop
# ---------------------------------------------------------------------------
def test_swing_t1_books_half_and_moves_stop_to_breakeven(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),    # 0 signal
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),# 1 entry, day 1
        (104.0, 112.0, 103.0, 108.0, 1_000_000.0),# 2 T1 at 110 (high 112 < T2 119)
        (105.0, 106.0, 100.9, 102.0, 1_000_000.0),# 3 low 100.9 hits moved stop 101
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    assert len(trades) == 1
    t = trades[0]
    assert t.entry_price == 101.0
    assert t.initial_stop == 95.0
    assert t.quantity == 833
    assert t.target_1 == 110.0 and t.target_2 == 119.0
    assert [(leg.reason, leg.quantity, leg.price) for leg in t.exits] == [
        ("T1", 416, 110.0),
        ("STOP", 417, 101.0),
    ]
    assert t.final_exit_reason == "STOP"
    assert t.exit_date == frame.index[3].date()
    assert t.holding_days == 3
    expected_gross = 416 * (110.0 - 101.0) + 417 * (101.0 - 101.0)
    assert t.gross_pnl == pytest.approx(expected_gross)
    assert t.charges == 0.0
    assert t.net_pnl == pytest.approx(expected_gross)
    assert t.risk_amount == pytest.approx((101.0 - 95.0) * 833)
    assert t.r_multiple == pytest.approx(expected_gross / ((101.0 - 95.0) * 833))


def test_swing_t1_then_t2_same_bar(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (104.0, 120.0, 103.0, 118.0, 1_000_000.0),  # high >= T1 110 and T2 119
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    t = trades[0]
    assert [(leg.reason, leg.quantity, leg.price) for leg in t.exits] == [
        ("T1", 416, 110.0),
        ("T2", 417, 119.0),
    ]
    gross = 416 * 9.0 + 417 * 18.0
    assert t.gross_pnl == pytest.approx(gross)
    assert t.r_multiple == pytest.approx(gross / (6.0 * 833))
    assert t.holding_days == 2
    assert t.final_exit_reason == "T2"


def test_swing_book_fraction_comes_from_config(zero_cfg) -> None:
    cfg = zero_cfg.replace_section("swing", book_fraction=0.25)
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (104.0, 120.0, 103.0, 118.0, 1_000_000.0),
    ])
    prep = _prep(frame, "swing", cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, cfg, fn)
    t = trades[0]
    assert t.quantity == 833
    # floor(833 * 0.25) = 208 booked at T1; 625 remain for T2.
    assert [(leg.reason, leg.quantity) for leg in t.exits] == [("T1", 208), ("T2", 625)]
    gross = 208 * (110.0 - 101.0) + 625 * (119.0 - 101.0)
    assert t.gross_pnl == pytest.approx(gross)


def test_swing_t2_is_capped_at_resistance(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (104.0, 117.0, 103.0, 115.0, 1_000_000.0),
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn(
        "swing",
        buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0, "resistance": 115.0}},
    )
    trades, _ = _run_fake(prep, zero_cfg, fn)
    t = trades[0]
    assert t.target_1 == 110.0
    assert t.target_2 == 115.0  # capped from 119.0
    assert [(leg.reason, leg.price) for leg in t.exits] == [("T1", 110.0), ("T2", 115.0)]


def test_swing_stop_wins_over_target_in_same_bar(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (101.0, 121.0, 94.0, 100.0, 1_000_000.0),  # touches both stop 95 and T2 119
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    t = trades[0]
    assert [(leg.reason, leg.quantity, leg.price) for leg in t.exits] == [("STOP", 833, 95.0)]
    assert t.final_exit_reason == "STOP"
    assert t.r_multiple == pytest.approx(-1.0)
    assert t.holding_days == 2


def test_swing_gap_through_stop_fills_at_worse_open(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (90.0, 92.0, 89.0, 91.0, 1_000_000.0),  # opens below stop 95
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    t = trades[0]
    assert [(leg.reason, leg.price) for leg in t.exits] == [("STOP_GAP", 90.0)]
    assert t.r_multiple == pytest.approx((90.0 - 101.0) / 6.0)


def test_swing_entry_bar_can_stop_out_same_day(zero_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 94.0, 96.0, 1_000_000.0),  # entered at 101 open, low 94 hits stop 95
    ])
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    t = trades[0]
    assert t.entry_date == t.exit_date == frame.index[1].date()
    assert [(leg.reason, leg.price) for leg in t.exits] == [("STOP", 95.0)]
    assert t.holding_days == 1
    assert t.r_multiple == pytest.approx(-1.0)


def test_swing_time_stop_entry_session_is_day_one(zero_cfg) -> None:
    bars = [
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),    # 0 signal
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),# 1 entry = holding day 1
    ]
    # Bars 2..12 stay between stop 95 and T1 110, closing at 103.
    bars += [(101.0, 105.0, 100.0, 103.0, 1_000_000.0) for _ in range(11)]
    frame = _frame(bars)
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    assert len(trades) == 1
    t = trades[0]
    # Entry bar is index 1 (day 1); day 10 is index 10.
    assert t.exit_date == frame.index[10].date()
    assert t.holding_days == 10
    assert [(leg.reason, leg.price, leg.quantity) for leg in t.exits] == [("TIME_STOP", 103.0, 833)]
    assert t.gross_pnl == pytest.approx((103.0 - 101.0) * 833)
    # The remaining bars after day 10 do not create a second trade here.
    assert len(trades) == 1


# ---------------------------------------------------------------------------
# Costs, partial exits and R
# ---------------------------------------------------------------------------
def test_default_costs_partial_exit_and_r_are_net(base_cfg) -> None:
    frame = _frame([
        (98.0, 99.5, 97.0, 99.0, 1_000_000.0),
        (101.0, 101.5, 100.5, 101.0, 1_000_000.0),
        (104.0, 120.0, 103.0, 118.0, 1_000_000.0),
    ])
    prep = _prep(frame, "swing", base_cfg)
    fn = _fake_fn("swing", buy_dates={frame.index[0].date(): {"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0}})
    trades, _ = _run_fake(prep, base_cfg, fn)
    assert len(trades) == 1
    t = trades[0]
    costs = base_cfg.backtest.costs
    # Fill = open + 10 bps, rounded to 0.05 tick.
    expected_entry = Decimal("101.10")
    assert t.entry_price == float(expected_entry)
    assert t.initial_stop == 95.0
    risk_per_share = expected_entry - Decimal("95.00")
    assert risk_per_share == Decimal("6.10")
    assert t.quantity == 819
    assert [leg.quantity for leg in t.exits] == [409, 410]
    expected_t1 = expected_entry + Decimal("1.5") * risk_per_share
    expected_t2 = expected_entry + Decimal("3") * risk_per_share
    assert t.target_1 == float(expected_t1)
    assert t.target_2 == float(expected_t2)

    entry_charges = order_charges(expected_entry * 819, "BUY", costs).total
    t1_ref = expected_t1
    t1_fill = apply_slippage(float(t1_ref), "SELL", costs.slippage_bps)
    t1_charges = order_charges(t1_fill * 409, "SELL", costs).total
    t2_ref = expected_t2
    t2_fill = apply_slippage(float(t2_ref), "SELL", costs.slippage_bps)
    t2_charges = order_charges(t2_fill * 410, "SELL", costs).total
    assert t.exits[0].price == float(t1_fill)
    assert t.exits[1].price == float(t2_fill)
    assert t.exits[0].charges == pytest.approx(float(t1_charges), abs=0.01)
    assert t.exits[1].charges == pytest.approx(float(t2_charges), abs=0.01)
    expected_gross = 409 * float(t1_fill) + 410 * float(t2_fill) - 819 * float(expected_entry)
    expected_charges = float(entry_charges + t1_charges + t2_charges)
    assert t.gross_pnl == pytest.approx(expected_gross, abs=0.02)
    assert t.charges == pytest.approx(expected_charges, abs=0.02)
    assert t.net_pnl == pytest.approx(expected_gross - expected_charges, abs=0.05)
    expected_risk = float(risk_per_share) * 819
    assert t.risk_amount == pytest.approx(expected_risk, abs=0.01)
    assert t.r_multiple == pytest.approx((expected_gross - expected_charges) / expected_risk, abs=1e-4)


# ---------------------------------------------------------------------------
# One position at a time and window end
# ---------------------------------------------------------------------------
def test_one_position_at_a_time_and_forced_close_at_window_end(zero_cfg) -> None:
    bars = [(98.0, 99.5, 97.0, 99.0, 1_000_000.0)] + [
        (101.0, 104.0, 100.0, 102.0, 1_000_000.0) for _ in range(7)
    ]
    frame = _frame(bars)
    prep = _prep(frame, "swing", zero_cfg)
    fn = _fake_fn("swing", always={"trigger": 99.0, "stop_raw": 95.0, "atr": 4.0})
    trades, _ = _run_fake(prep, zero_cfg, fn)
    assert len(trades) == 1
    t = trades[0]
    assert t.entry_date == frame.index[1].date()
    assert t.exit_date == frame.index[-1].date()
    assert t.final_exit_reason == "END_OF_DATA"
    assert [(leg.reason, leg.price, leg.quantity) for leg in t.exits] == [("END_OF_DATA", 102.0, 833)]
    assert t.holding_days == 7


# ---------------------------------------------------------------------------
# Positional exits: T1/T2, stop remains, weekly trail
# ---------------------------------------------------------------------------
def _positional_base_frame(n: int = 120) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-01", periods=n)
    close = np.linspace(80.0, 100.0, n)
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    volume = np.full(n, 1_000_000.0)
    frame = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=dates,
    )
    frame.index.name = "date"
    return frame


def test_positional_t1_then_t2_and_initial_stop_remains(zero_cfg) -> None:
    base = _positional_base_frame(120)
    frame = _append_bars(
        base,
        [
            (101.0, 101.5, 100.5, 101.0, 1_000_000.0),  # 120 entry
            (102.0, 166.0, 100.0, 160.0, 1_000_000.0),  # 121 T1 at 163 (qty 80)
            (103.0, 104.0, 95.0, 100.0, 1_000_000.0),   # 122 low 95 > initial stop 70 (would hit BE 101)
            (104.0, 230.0, 98.0, 220.0, 1_100_000.0),   # 123 T2 at 225
        ],
    )
    prep = _prep(frame, "positional", zero_cfg)
    signal_day = frame.index[119].date()
    fn = _fake_fn(
        "positional",
        buy_dates={
            signal_day: {"trigger": 99.0, "stop_raw": 70.0, "atr": 10.0, "setup": "B"},
        },
    )
    trades, _ = _run_fake(prep, zero_cfg, fn, start=frame.index[100].date())
    assert len(trades) == 1
    t = trades[0]
    assert t.entry_date == frame.index[120].date()
    assert t.entry_price == 101.0 and t.initial_stop == 70.0
    assert t.quantity == 161
    assert t.target_1 == 163.0 and t.target_2 == 225.0
    assert [(leg.reason, leg.quantity, leg.price) for leg in t.exits] == [
        ("T1", 80, 163.0),
        ("T2", 81, 225.0),
    ]
    assert t.final_exit_reason == "T2"
    assert t.holding_days == 4
    gross = 80 * (163.0 - 101.0) + 81 * (225.0 - 101.0)
    assert t.gross_pnl == pytest.approx(gross)
    assert t.r_multiple == pytest.approx(gross / (31.0 * 161))


def test_positional_weekly_trail_exits_next_open(zero_cfg) -> None:
    base = _positional_base_frame(120)  # ends Friday 2024-06-14
    frame = _append_bars(
        base,
        [
            (101.0, 101.5, 100.5, 101.0, 1_000_000.0),  # Mon 6/17 entry
            (102.0, 106.0, 101.5, 105.0, 1_000_000.0),  # Tue
            (105.0, 110.5, 104.0, 110.0, 1_000_000.0),  # Wed highest high 110.5 (< T1 163)
            (103.0, 104.0, 102.0, 103.0, 1_000_000.0),  # Thu
            (103.0, 104.0, 84.0, 85.0, 1_000_000.0),    # Fri: weekly close 85 < EMA10/chandelier
            (86.0, 88.0, 85.0, 87.0, 1_000_000.0),      # Mon: trail exits at open 86
            (87.0, 88.0, 86.0, 87.0, 1_000_000.0),
        ],
    )
    prep = _prep(frame, "positional", zero_cfg)
    signal_day = frame.index[119].date()
    fn = _fake_fn(
        "positional",
        buy_dates={
            signal_day: {"trigger": 99.0, "stop_raw": 70.0, "atr": 10.0, "setup": "B"},
        },
    )
    trades, skipped = _run_fake(prep, zero_cfg, fn, start=frame.index[100].date())
    assert len(trades) == 1
    t = trades[0]
    assert t.entry_date == frame.index[120].date()
    assert t.quantity == 161
    assert len(t.exits) == 1
    leg = t.exits[0]
    # Weekly close formed Friday; exit is the next session's open, not Friday's close.
    assert leg.date == frame.index[125].date()
    assert leg.date > frame.index[124].date()
    assert leg.reason.startswith("TRAIL_")
    assert leg.price == 86.0
    assert leg.quantity == 161
    assert t.exit_date == frame.index[125].date()
    assert t.holding_days == 6
    assert skipped.get("trail_exit_scheduled", 0) == 1
    assert t.gross_pnl == pytest.approx((86.0 - 101.0) * 161)


class _StubPrep:
    def __init__(self, daily_dates, highs, available_from, close, ema_trail, atr):
        self.d = SimpleNamespace(dates=pd.DatetimeIndex(daily_dates), high=np.asarray(highs, dtype=float))
        self.w = SimpleNamespace(
            available_from=tuple(available_from),
            close=np.asarray(close, dtype=float),
            ema_trail=np.asarray(ema_trail, dtype=float),
            atr=np.asarray(atr, dtype=float),
        )

    def weekly_pos_for(self, as_of):
        target = as_of.toordinal() if isinstance(as_of, date) else pd.Timestamp(as_of).date().toordinal()
        idx = -1
        for i, avail in enumerate(self.w.available_from):
            if avail is not None and avail.toordinal() <= target:
                idx = i
        return idx if idx >= 0 else None


def _stub_state(entry_date: date, entry_pos: int = 5) -> _OpenPosition:
    return _OpenPosition(
        signal=None,  # type: ignore[arg-type]
        entry_pos=entry_pos,
        entry_date=entry_date,
        entry_price=100.0,
        initial_stop=90.0,
        stop=90.0,
        target_1=120.0,
        target_2=130.0,
        quantity=10,
        remaining=10,
        book_qty=5,
        entry_trigger=99.0,
        entry_reference_open=100.0,
        entry_charges=Decimal("0"),
        trail_checked_w=None,
    )


def test_weekly_trail_chandelier_ema_conditions_and_no_lookahead(base_cfg) -> None:
    # Daily: Mon Jan 8 (entry, index 5) .. Fri Jan 12 week completes; later bars exist.
    daily_dates = pd.bdate_range("2024-01-01", periods=15)  # Jan 1 .. Jan 19
    highs = np.array([100, 100, 100, 100, 100, 104, 105, 108, 109, 110, 200, 200, 200, 200, 200], dtype=float)
    # Weekly bars: Dec 29 (avail Jan 5), Jan 12, Jan 19.
    avail = (date(2024, 1, 5), date(2024, 1, 12), date(2024, 1, 19))
    entry_date = date(2024, 1, 8)
    pos_idx = 9  # Fri Jan 12 (index 9 of the daily bdate_range)
    state = _stub_state(entry_date)
    # Highest high from entry (idx 5) through Jan 12 (idx 9) is 110; future 200s excluded.
    # ATR 1 => chandelier = 110 - 3 = 107.
    stub = _StubPrep(
        daily_dates,
        highs,
        avail,
        close=(100.0, 100.0, 100.0),
        ema_trail=(96.0, 97.0, 97.0),
        atr=(1.0, 1.0, 1.0),
    )
    # close 100 < chandelier 107 but > EMA 97 => chandelier only (future highs ignored).
    assert _weekly_trail_reason(state, stub, pos_idx, base_cfg) == "TRAIL_CHANDELIER"
    # Already checked this week: calling again returns None even with different values.
    stub.w.close[1] = 50.0
    assert _weekly_trail_reason(state, stub, pos_idx, base_cfg) is None

    # EMA only: close 105 < EMA 106, above chandelier (110 - 3*3 = 101).
    state2 = _stub_state(entry_date)
    stub2 = _StubPrep(
        daily_dates, highs, avail,
        close=(100.0, 105.0, 100.0), ema_trail=(96.0, 106.0, 96.0), atr=(3.0, 3.0, 3.0),
    )
    assert _weekly_trail_reason(state2, stub2, pos_idx, base_cfg) == "TRAIL_EMA"

    # Both conditions.
    state3 = _stub_state(entry_date)
    stub3 = _StubPrep(
        daily_dates, highs, avail,
        close=(100.0, 90.0, 100.0), ema_trail=(96.0, 98.0, 96.0), atr=(1.0, 1.0, 1.0),
    )
    assert _weekly_trail_reason(state3, stub3, pos_idx, base_cfg) == "TRAIL_EMA+CHANDELIER"

    # No trigger.
    state4 = _stub_state(entry_date)
    stub4 = _StubPrep(
        daily_dates, highs, avail,
        close=(100.0, 108.0, 100.0), ema_trail=(96.0, 97.0, 96.0), atr=(1.0, 1.0, 1.0),
    )
    assert _weekly_trail_reason(state4, stub4, pos_idx, base_cfg) is None
    # It still marks the week as checked.
    assert state4.trail_checked_w == 1

    # Entry week's own completed weekly bar (available_from == entry_date) is not used.
    state5 = _stub_state(date(2024, 1, 12), entry_pos=9)
    stub5 = _StubPrep(
        daily_dates, highs, avail,
        close=(100.0, 10.0, 100.0), ema_trail=(96.0, 99.0, 96.0), atr=(1.0, 1.0, 1.0),
    )
    assert _weekly_trail_reason(state5, stub5, 9, base_cfg) is None
    # The entry week is marked as already checked so it is never reconsidered.
    assert state5.trail_checked_w == 1


# ---------------------------------------------------------------------------
# run_backtest integration with the real strategy
# ---------------------------------------------------------------------------
def _linear_frame(dates: pd.DatetimeIndex, start: float, end: float, volume: float = 1_000_000.0) -> pd.DataFrame:
    close = np.linspace(start, end, len(dates))
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * 1.002
    low = np.minimum(open_, close) * 0.998
    frame = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": np.full(len(dates), volume)},
        index=dates,
    )
    frame.index.name = "date"
    return frame


def test_run_backtest_real_strategy_buy_enters_next_open_and_split(zero_cfg) -> None:
    fixture = swing_breakout_frame(seed=3)  # 420 sessions, BUY at the last fixture bar
    dates = fixture.index
    trigger_est = float(fixture["high"].iloc[-21:-1].max())
    last_close = float(fixture["close"].iloc[-1])
    next_open = max(last_close * 1.001, trigger_est + 0.25)
    next_open = round(next_open, 2)
    extra_bars = [
        (next_open, next_open + 1.0, next_open - 0.5, next_open + 0.4, 1_100_000.0),
        (next_open + 0.4, next_open + 1.2, next_open - 0.2, next_open + 0.8, 1_000_000.0),
        (next_open + 0.8, next_open + 1.5, next_open + 0.1, next_open + 1.0, 1_000_000.0),
        (next_open + 1.0, next_open + 1.6, next_open + 0.3, next_open + 1.2, 1_000_000.0),
        (next_open + 1.2, next_open + 1.7, next_open + 0.5, next_open + 1.4, 1_000_000.0),
        (next_open + 1.4, next_open + 1.8, next_open + 0.7, next_open + 1.5, 1_000_000.0),
    ]
    test_frame = _append_bars(fixture, extra_bars)
    all_dates = test_frame.index
    decoy1 = _linear_frame(all_dates, 100.0, 118.0)
    decoy2 = _linear_frame(all_dates, 200.0, 236.0)
    nifty = _linear_frame(all_dates, 10_000.0, 15_000.0)
    frames = {"TEST": test_frame, "DECOY1": decoy1, "DECOY2": decoy2}
    symbols = ["TEST", "DECOY1", "DECOY2"]
    start = all_dates[300].date()
    end = all_dates[-1].date()

    result = run_backtest(
        "swing",
        frames,
        nifty,
        symbols,
        zero_cfg,
        start=start,
        end=end,
        calendar=clean_calendar(),
        earnings_calendar=UnknownEarningsCalendar(),
    )
    expected_split = compute_split_date(nifty, start, end, zero_cfg.backtest.split_fraction)
    assert result.split_date == expected_split
    assert result.symbols_tested == 3
    assert len(result.trades) == 1
    t = result.trades[0]
    assert t.symbol == "TEST"
    assert t.setup == "B"
    assert t.signal_date == all_dates[419].date()
    assert t.entry_date == all_dates[420].date()
    assert t.exit_date == end
    assert t.final_exit_reason == "END_OF_DATA"
    assert t.in_sample is False  # signal date after the 70% split date
    assert result.metrics["all"]["sample_size"] == 1
    assert result.metrics["in_sample"]["sample_size"] == 0
    assert result.metrics["out_of_sample"]["sample_size"] == 1
    assert type(result).__name__ == "BacktestResult"
    assert result.results_calendar_known == 0
    assert "results_calendar_unknown" in t.flags


# ---------------------------------------------------------------------------
# Fast-screen equivalence (must never skip a real BUY)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "mode,factory",
    [
        ("swing", swing_breakout_frame),
        ("swing", swing_pullback_frame),
        ("positional", positional_breakout_frame),
        ("positional", positional_pullback_frame),
    ],
)
def test_fast_screen_is_superset_of_full_buy(base_cfg, mode, factory) -> None:
    frame = factory()
    prep = prepare_symbol("TEST", frame, mode, base_cfg, clean_calendar())
    regime = make_regime(frame, base_cfg)
    ctx = EvaluationContext(
        as_of=frame.index[-1].date(),
        exchange="NSE",
        regime=regime,
        universe_status="member",
        universe_has_rank=True,
        swing_rs_pct=88.0,
        positional_rs_pct=88.0,
        fallback_excess_6m=0.15,
        earnings=EarningsInfo(status="UNKNOWN", source="test"),
        flags=(),
        data_source="TEST",
    )
    screen = swing_screen if mode == "swing" else positional_screen
    buys = 0
    for pos in range(len(prep.d.close)):
        full = evaluate_position(prep, pos, ctx, base_cfg)
        if full.status == "BUY":
            buys += 1
            assert screen(prep, pos, ctx, base_cfg) is True, (mode, pos)
    assert buys >= 1, f"{mode}/{factory.__name__} fixture should produce at least one BUY"
    # A regime veto is a necessary failure: the screen rejects those BUY bars.
    veto = replace(regime, allow_new_buy=False)
    veto_ctx = replace(ctx, regime=veto)
    for pos in range(len(prep.d.close)):
        full = evaluate_position(prep, pos, ctx, base_cfg)
        if full.status == "BUY":
            assert screen(prep, pos, veto_ctx, base_cfg) is False
    assert ctx.regime is not None


@pytest.mark.parametrize(
    "mode,factory",
    [
        ("swing", swing_breakout_frame),
        ("swing", swing_pullback_frame),
        ("positional", positional_breakout_frame),
        ("positional", positional_pullback_frame),
    ],
)
def test_vector_candidate_mask_matches_scalar_screen_and_weekly_positions(base_cfg, mode, factory) -> None:
    frame = factory()
    prep = prepare_symbol("TEST", frame, mode, base_cfg, clean_calendar())
    regime = make_regime(frame, base_cfg)
    ctx = EvaluationContext(
        as_of=frame.index[-1].date(),
        exchange="NSE",
        regime=regime,
        universe_status="member",
        universe_has_rank=True,
        swing_rs_pct=88.0,
        positional_rs_pct=88.0,
        fallback_excess_6m=0.15,
        earnings=EarningsInfo(status="UNKNOWN", source="test"),
    )
    n = len(prep.d.close)
    # Vectorized weekly mapping must match the scalar helper for every bar.
    wvec = prep.weekly_positions()
    for pos, ts in enumerate(prep.d.dates):
        expected = prep.weekly_pos_for(ts.date())
        assert int(wvec[pos]) == (-1 if expected is None else int(expected)), (mode, pos)
    mask_fn = swing_candidate_mask if mode == "swing" else positional_candidate_mask
    screen = swing_screen if mode == "swing" else positional_screen
    for allow in (True, False):
        allow_arr = np.full(n, allow, dtype=bool)
        rank_ok = np.ones(n, dtype=bool)
        rs = np.full(n, 88.0, dtype=float)
        excess = np.full(n, 0.15, dtype=float)
        mask = mask_fn(
            prep, base_cfg,
            regime_allow=allow_arr, universe_rank_ok=rank_ok, rs_pct=rs, fallback_excess=excess,
        )
        assert mask.dtype == bool and len(mask) == n
        for pos in range(n):
            expected = screen(prep, pos, ctx if allow else replace(ctx, regime=replace(regime, allow_new_buy=False)), base_cfg)
            assert bool(mask[pos]) == bool(expected), (mode, factory.__name__, pos, allow)
    # Fallback strength path: rank unavailable, excess positive.
    mask = mask_fn(
        prep, base_cfg,
        regime_allow=np.ones(n, dtype=bool),
        universe_rank_ok=np.zeros(n, dtype=bool),
        rs_pct=np.full(n, np.nan),
        fallback_excess=np.full(n, 0.15),
    )
    ctx_fb = replace(ctx, universe_status="outside", universe_has_rank=False, swing_rs_pct=None, positional_rs_pct=None)
    for pos in range(n):
        assert bool(mask[pos]) == bool(screen(prep, pos, ctx_fb, base_cfg)), (mode, pos)
    # Negative fallback excess never qualifies.
    mask_neg = mask_fn(
        prep, base_cfg,
        regime_allow=np.ones(n, dtype=bool),
        universe_rank_ok=np.zeros(n, dtype=bool),
        rs_pct=np.full(n, np.nan),
        fallback_excess=np.full(n, -0.05),
    )
    assert not mask_neg.any()


# ---------------------------------------------------------------------------
# Split date, sensitivity and metrics edge cases
# ---------------------------------------------------------------------------
def test_compute_split_date_uses_first_70_percent_of_sessions() -> None:
    dates = pd.bdate_range("2024-01-01", periods=10)
    nifty = _linear_frame(dates, 100.0, 110.0)
    start, end = dates[0].date(), dates[-1].date()
    assert compute_split_date(nifty, start, end, 0.70) == dates[6].date()  # floor(7)=7th session
    assert compute_split_date(nifty, start, end, 0.50) == dates[4].date()  # index 4
    two = nifty.iloc[:2]
    assert compute_split_date(two, dates[0].date(), dates[1].date(), 0.70) == dates[0].date()


def test_sensitivity_grid_uses_only_in_sample_data_and_variants(base_cfg) -> None:
    dates = pd.bdate_range("2024-01-01", periods=12)
    frames = {
        "A": _linear_frame(dates, 100.0, 110.0),
        "B": _linear_frame(dates, 100.0, 105.0),
        "C": _linear_frame(dates, 100.0, 102.0),
    }
    # Put a wild OOS sentinel bar after the split; it must never be visible to the grid.
    frames["A"].iloc[-1, frames["A"].columns.get_loc("close")] = 99_999.0
    nifty = _linear_frame(dates, 10_000.0, 10_500.0)
    start = dates[0].date()
    split_date = dates[6].date()
    calls: list[tuple[date, object, date]] = []
    # Fake fn is WAIT everywhere; wrap to assert truncation inside signal evaluation.
    def assert_truncated(prep, pos, ctx, config):
        assert prep.d.dates[-1].date() <= split_date, "OOS bar leaked into IS grid"
        calls.append((prep.d.dates[pos].date(), config, prep.d.dates[-1].date()))
        return _wait_signal("swing", prep.symbol, prep.d.dates[pos].date())

    rows = run_sensitivity_grid(
        "swing",
        frames,
        nifty,
        ["A", "B", "C"],
        base_cfg,
        start=start,
        split_date=split_date,
        calendar=clean_calendar(),
        earnings_calendar=UnknownEarningsCalendar(),
        signal_fn=assert_truncated,
    )
    assert len(rows) == 8  # default + 2 fast + 2 slow + 1 stop buffer + 2 max risk
    assert rows[0]["axis"] == "default" and rows[0]["is_default"] is True
    assert rows[0]["value"] is None
    assert all(r["is_default"] is False for r in rows[1:])
    assert all(r["trade_count"] == 0 for r in rows)
    axes = {r["axis"] for r in rows[1:]}
    assert axes == {"fast_ema", "slow_ema", "stop_atr_buffer", "max_risk_atr"}
    fast_values = {r["value"] for r in rows if r["axis"] == "fast_ema"}
    assert fast_values == {15, 25}
    # Every observed prepared frame ended at or before the split date.
    assert calls, "signal function should be evaluated during grid runs"
    assert all(seen_last <= split_date for _, _, seen_last in calls)
    assert all(day <= split_date for day, _, _ in calls)
    # Variant configurations actually reach the strategy call.
    fast_configs = {
        cfg.swing.fast_ema_length
        for _, cfg, _ in calls
        if cfg.swing.fast_ema_length in {15, 25}
    }
    assert fast_configs == {15, 25}


def test_positional_sensitivity_variants(base_cfg) -> None:
    from signals.backtest import sensitivity_variants

    variants = sensitivity_variants(base_cfg, "positional")
    axes = [axis for axis, _, _ in variants]
    assert axes.count("weekly_fast_ema") == 2
    assert axes.count("weekly_slow_ema") == 2
    assert axes.count("stop_atr_buffer") == 1
    assert axes.count("max_risk_atr") == 2
    for axis, value, cfg in variants:
        if axis == "weekly_fast_ema":
            assert cfg.positional.weekly_fast_ema_length == value
        elif axis == "weekly_slow_ema":
            assert cfg.positional.weekly_slow_ema_length == value
        elif axis == "stop_atr_buffer":
            assert cfg.positional.stop_atr_buffer == value
        elif axis == "max_risk_atr":
            assert cfg.positional.max_risk_atr == value


# ---------------------------------------------------------------------------
# Precompute wiring and CLI error
# ---------------------------------------------------------------------------
def test_compute_snapshot_wiring_with_fake_loader(monkeypatch, tmp_path: Path, base_cfg) -> None:
    import signals.precompute as precompute

    dates = pd.bdate_range("2024-01-01", periods=420)
    frames = {
        "A": _linear_frame(dates, 100.0, 180.0),
        "B": _linear_frame(dates, 100.0, 130.0),
        "C": _linear_frame(dates, 100.0, 105.0),
    }
    nifty = nifty_for(dates)
    as_of = dates[-1].date()
    fake_history = SimpleNamespace(
        frames=frames,
        nifty=pd.DataFrame({"close": nifty}, index=dates),
        requested=["A", "B", "C"],
        loaded=["A", "B", "C"],
        failed={},
        universe_path=Path("assets/nifty500.csv"),
        fetched_from=dates[0].date(),
        fetched_to=as_of,
    )

    def fake_loader(config, universe_arg, **kwargs):
        assert universe_arg == "nifty500"
        assert kwargs["start"] == as_of and kwargs["end"] == as_of
        return fake_history

    monkeypatch.setattr(precompute, "load_historical_data", fake_loader)
    payload = compute_snapshot(base_cfg, universe_arg="nifty500", offline=True, as_of=as_of)
    assert payload["as_of_session"] == as_of.isoformat()
    assert payload["universe_size"] == 3
    assert payload["symbols_loaded"] == 3
    assert payload["symbols_failed"] == 0
    assert payload["breadth_available"] is True
    assert payload["breadth_pct"] == pytest.approx(100.0)
    assert set(payload["swing_rs_pct"]) == {"A", "B", "C"}
    assert payload["swing_rs_pct"]["A"] == pytest.approx(100.0)
    assert payload["swing_rs_pct"]["C"] == pytest.approx(0.0)
    assert set(payload["positional_rs_pct"]) == {"A", "B", "C"}
    assert set(payload["excess_6m"]) == {"A", "B", "C"}
    assert payload["flags"] == []

    path = tmp_path / "precomputed_universe.json"
    saved = save_snapshot_atomic(path, payload)
    assert saved == path and path.is_file()
    loaded = load_snapshot(path)
    assert loaded is not None and loaded["as_of_session"] == as_of.isoformat()
    assert snapshot_is_fresh(loaded, as_of) is True
    assert snapshot_is_fresh(loaded, date(2020, 1, 1)) is False


def test_cli_missing_universe_exits_cleanly(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "does_not_exist.csv"
    rc = backtest_main(
        [
            "--mode", "swing",
            "--universe", str(missing),
            "--start", "2024-01-01",
            "--no-sensitivity",
        ]
    )
    assert rc == 2
    captured = capsys.readouterr()
    assert "Universe CSV not found" in captured.err


# ---------------------------------------------------------------------------
# Report payload builder
# ---------------------------------------------------------------------------
def test_build_report_payload_includes_required_metadata_and_caveats(zero_cfg, tmp_path: Path) -> None:
    dates = pd.bdate_range("2024-01-01", periods=12)
    frames = {
        "A": _linear_frame(dates, 100.0, 110.0),
        "B": _linear_frame(dates, 100.0, 105.0),
        "C": _linear_frame(dates, 100.0, 102.0),
    }
    nifty = _linear_frame(dates, 10_000.0, 10_500.0)
    result = run_backtest(
        "swing", frames, nifty, ["A", "B", "C"], zero_cfg,
        start=dates[0].date(), end=dates[-1].date(),
        calendar=clean_calendar(), earnings_calendar=UnknownEarningsCalendar(),
        signal_fn=_fake_fn("swing", always=None, buy_dates={}),
    )
    from signals.backtest import LoadedHistory

    history = LoadedHistory(
        frames=frames,
        nifty=nifty,
        requested=["A", "B", "C"],
        loaded=["A", "B", "C"],
        failed={},
        universe_path=Path("assets/nifty500.csv"),
        errors={},
        fetched_from=dates[0].date(),
        fetched_to=dates[-1].date(),
    )
    from datetime import datetime

    payload = build_report_payload(
        result,
        zero_cfg,
        history,
        sensitivity_rows=[{"axis": "default", "value": None, "is_default": True, "trade_count": 0}],
        sensitivity_enabled=True,
        generated_at=datetime(2024, 6, 1, 10, 0, 0),
        elapsed_seconds=0.5,
        max_symbols=None,
    )
    assert payload["mode"] == "swing"
    assert payload["split_date"] == result.split_date.isoformat()
    assert payload["universe"]["requested"] == 3
    assert payload["universe"]["loaded"] == 3
    assert payload["data_coverage"]["symbols_loaded"] == 3
    assert payload["warnings"] and "SURVIVORSHIP BIAS" in payload["warnings"][0]
    assert payload["results_calendar"]["symbols_known"] == 0
    assert payload["results_calendar"]["coverage_pct"] == 0.0
    assert payload["metadata"]["sample_size_all"] == 0
    assert payload["config_hash"]
    assert payload["disclaimer"] == "Personal use, not investment advice."
    # A coverage caveat is present when no earnings dates were known.
    assert any("Results calendar coverage" in c for c in payload["caveats"])
    # Development cap adds an explicit caveat.
    payload_cap = build_report_payload(
        result,
        zero_cfg,
        history,
        sensitivity_rows=[],
        sensitivity_enabled=False,
        generated_at=datetime(2024, 6, 1, 10, 0, 0),
        elapsed_seconds=0.5,
        max_symbols=2,
    )
    assert any("DEVELOPMENT CAP" in c for c in payload_cap["caveats"])
