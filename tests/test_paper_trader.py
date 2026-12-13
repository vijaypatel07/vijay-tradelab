"""Unit tests for the local Indian stock paper-trading & trading journal platform."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.charges import calculate_indian_charges  # noqa: E402
from core.db import (  # noqa: E402
    add_to_watchlist,
    adjust_wallet_funds,
    authenticate_user,
    create_user,
    delete_strategy,
    get_funds_ledger,
    get_net_deposits,
    get_pending_orders,
    get_positions,
    get_strategies,
    get_trade_log,
    get_wallet_balance,
    get_watchlist,
    init_db,
    remove_from_watchlist,
    reset_user_account,
    update_position_journal,
    update_trade_journal,
    upsert_strategy,
)
from core.engine import (  # noqa: E402
    InsufficientFundsError,
    InsufficientHoldingsError,
    cancel_limit_order,
    check_and_fill_pending_orders,
    check_and_trigger_sl_targets,
    compute_allocation,
    compute_analytics_summary,
    compute_daily_pnl_summary,
    compute_equity_curve,
    compute_outcome_breakdown,
    compute_position_size_for_risk,
    compute_r_multiple,
    compute_risk_reward_metrics,
    compute_sip_projection,
    compute_strategy_breakdown,
    enrich_open_positions,
    execute_buy,
    execute_sell,
    place_limit_order,
)
from core.market_data import (  # noqa: E402
    build_candlestick_figure,
    build_echarts_allocation_option,
    build_echarts_candlestick_option,
    build_echarts_daily_pnl_option,
    build_echarts_equity_option,
    build_echarts_sip_option,
    build_echarts_strategy_bar_option,
    coerce_period_for_interval,
    is_indian_market_open,
    normalize_indian_symbol,
    normalize_ohlcv_df,
)


@pytest.fixture()
def db_file(tmp_path: Path) -> Path:
    path = tmp_path / "test_paper_trader.db"
    init_db(path)
    return path


def test_multi_user_auth_and_portfolio_isolation(db_file: Path) -> None:
    alice = create_user(db_file, "Alice", "secret123", starting_capital=200_000.0, charge_mode="raw")
    bob = create_user(db_file, "bob", "hunter2", starting_capital=100_000.0, charge_mode="delivery")

    assert alice["username"] == "alice"
    assert authenticate_user(db_file, "ALICE", "secret123") is not None
    assert authenticate_user(db_file, "alice", "wrongpw") is None
    assert len(get_strategies(db_file, alice["id"])) >= 5

    with pytest.raises(ValueError):
        create_user(db_file, "alice", "anotherpw")
    with pytest.raises(ValueError, match="Password must be at least 4 characters"):
        create_user(db_file, "shortpw", "123")

    execute_buy(db_file, alice["id"], "RELIANCE.NS", 10, 2500.0, strategy_tag="Breakout")
    add_to_watchlist(db_file, alice["id"], "TATAMOTORS.NS")
    remove_from_watchlist(db_file, bob["id"], "RELIANCE.NS")

    assert get_wallet_balance(db_file, alice["id"]) == pytest.approx(175_000.0)
    assert get_wallet_balance(db_file, bob["id"]) == pytest.approx(100_000.0)
    assert len(get_positions(db_file, alice["id"])) == 1
    assert len(get_positions(db_file, bob["id"])) == 0
    assert len(get_trade_log(db_file, alice["id"])) == 1
    assert len(get_trade_log(db_file, bob["id"])) == 0
    assert "TATAMOTORS.NS" in get_watchlist(db_file, alice["id"])
    assert "TATAMOTORS.NS" not in get_watchlist(db_file, bob["id"])
    assert "RELIANCE.NS" not in get_watchlist(db_file, bob["id"])

    with pytest.raises(InsufficientHoldingsError):
        execute_sell(db_file, bob["id"], "RELIANCE.NS", 1, 2500.0)


def test_indian_charges_calculation() -> None:
    raw = calculate_indian_charges(100_000.0, "BUY", "raw")
    assert raw.total == 0.0

    delivery_buy = calculate_indian_charges(100_000.0, "BUY", "delivery")
    assert delivery_buy.brokerage == 0.0
    assert delivery_buy.stt == pytest.approx(100.0)
    assert delivery_buy.stamp_duty == pytest.approx(15.0)
    assert delivery_buy.total > 115.0

    intraday_buy = calculate_indian_charges(200_000.0, "BUY", "intraday")
    assert intraday_buy.brokerage == pytest.approx(20.0)
    assert intraday_buy.stt == 0.0

    intraday_sell = calculate_indian_charges(200_000.0, "SELL", "intraday")
    assert intraday_sell.stt == pytest.approx(50.0)
    assert intraday_sell.stamp_duty == 0.0


def test_buy_averaging_partial_sell_and_cash_reconciliation(db_file: Path) -> None:
    user = create_user(db_file, "trader1", "pass1234", starting_capital=100_000.0, charge_mode="delivery")
    uid = user["id"]

    t1 = "2026-12-01T09:30:00+05:30"
    t2 = "2026-12-01T11:00:00+05:30"
    t3 = "2026-12-02T10:15:00+05:30"
    t4 = "2026-12-02T14:30:00+05:30"

    b1 = execute_buy(db_file, uid, "TCS.NS", 10, 1000.0, stop_loss=950.0, target_price=1200.0, executed_at=t1)
    b2 = execute_buy(db_file, uid, "TCS.NS", 10, 1200.0, executed_at=t2)

    positions = get_positions(db_file, uid)
    assert len(positions) == 1
    assert positions[0]["quantity"] == 20
    assert positions[0]["avg_entry_price"] == pytest.approx(1100.0)
    assert positions[0]["opened_at"] == t1
    assert positions[0]["stop_loss"] == pytest.approx(950.0)

    s1 = execute_sell(db_file, uid, "TCS.NS", 8, 1250.0, executed_at=t3)
    assert s1.gross_pnl == pytest.approx(1200.0)
    assert len(get_positions(db_file, uid)) == 1
    assert get_positions(db_file, uid)[0]["quantity"] == 12

    s2 = execute_sell(db_file, uid, "TCS.NS", 12, 1300.0, executed_at=t4)
    assert s2.gross_pnl == pytest.approx(2400.0)
    assert len(get_positions(db_file, uid)) == 0

    final_cash = get_wallet_balance(db_file, uid)
    closed = get_trade_log(db_file, uid, side="SELL")
    total_realized_net = sum(t["net_pnl"] for t in closed)
    assert final_cash == pytest.approx(100_000.0 + total_realized_net, abs=0.05)
    assert b1.charges + b2.charges > 0

    reset_user_account(db_file, uid, new_starting_capital=250_000.0)
    assert get_wallet_balance(db_file, uid) == pytest.approx(250_000.0)
    assert get_trade_log(db_file, uid) == []


def test_strategy_playbook_and_journal_workflow(db_file: Path) -> None:
    alice = create_user(db_file, "journal_a", "pass1234", starting_capital=100_000.0, charge_mode="raw")
    bob = create_user(db_file, "journal_b", "pass1234", starting_capital=100_000.0, charge_mode="raw")
    uid = alice["id"]

    # Create & update strategy playbook notes
    created = upsert_strategy(
        db_file,
        uid,
        name="ORB 15m",
        playbook_notes="Buy above first 15m high on >1.5x volume.",
        target_rr="1:2.5",
        timeframe="15m",
    )
    assert created["name"] == "ORB 15m"
    updated = upsert_strategy(
        db_file,
        uid,
        name="ORB 15m",
        playbook_notes="Updated: Require NIFTY above VWAP too.",
        target_rr="1:3.0",
        timeframe="15m",
    )
    assert "NIFTY above VWAP" in updated["playbook_notes"]

    # Execute buy with thesis & conviction, then refine open position notes
    rr = compute_risk_reward_metrics(1000.0, 10, 950.0, 1150.0)
    assert rr["risk_inr"] == pytest.approx(500.0)
    assert rr["reward_inr"] == pytest.approx(1500.0)
    assert rr["rr_ratio"] == pytest.approx(3.0)

    execute_buy(
        db_file,
        uid,
        "INFY.NS",
        10,
        1000.0,
        stop_loss=950.0,
        target_price=1150.0,
        strategy_tag="ORB 15m",
        notes="Clean opening range break.",
        conviction=4,
    )
    update_position_journal(
        db_file,
        uid,
        "INFY.NS",
        stop_loss=965.0,
        target_price=1150.0,
        strategy_tag="ORB 15m",
        trade_notes="Trailed SL to higher swing low.",
        conviction=5,
    )
    pos = get_positions(db_file, uid)[0]
    assert pos["stop_loss"] == pytest.approx(965.0)
    assert pos["conviction"] == 5
    assert "Trailed SL" in pos["trade_notes"]

    # Close position with exit reflection, then annotate via journal editor
    sell_res = execute_sell(
        db_file,
        uid,
        "INFY.NS",
        10,
        1120.0,
        lesson_notes="Took profit slightly early before 1150.",
        setup_tag="Early Exit",
        conviction=4,
    )
    update_trade_journal(
        db_file,
        uid,
        sell_res.trade_id,
        strategy_tag="ORB 15m",
        notes="Clean opening range break + trailed SL.",
        lesson_notes="Wait for 15m candle close next time.",
        setup_tag="Followed Plan",
        conviction=5,
    )
    logged = [t for t in get_trade_log(db_file, uid) if t["id"] == sell_res.trade_id][0]
    assert logged["setup_tag"] == "Followed Plan"
    assert logged["conviction"] == 5
    assert "15m candle close" in logged["lesson_notes"]

    # Cross-user journal edit must be rejected
    with pytest.raises(ValueError):
        update_trade_journal(db_file, bob["id"], sell_res.trade_id, "Swing", "x", "y", "", 3)

    delete_strategy(db_file, uid, int(created["id"]))
    assert all(s["name"] != "ORB 15m" for s in get_strategies(db_file, uid))


def test_legacy_sqlite_migration(tmp_path: Path) -> None:
    """Verify init_db cleanly upgrades a v1 database without losing user data."""
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            starting_capital REAL NOT NULL,
            charge_mode TEXT NOT NULL DEFAULT 'delivery',
            created_at TEXT NOT NULL
        );
        CREATE TABLE wallets (
            user_id INTEGER PRIMARY KEY,
            cash_balance REAL NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            symbol TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            avg_entry_price REAL NOT NULL,
            total_buy_charges REAL NOT NULL DEFAULT 0.0,
            stop_loss REAL,
            target_price REAL,
            strategy_tag TEXT NOT NULL,
            trade_notes TEXT NOT NULL DEFAULT '',
            opened_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE trade_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            entry_price REAL,
            gross_pnl REAL NOT NULL DEFAULT 0.0,
            charges REAL NOT NULL DEFAULT 0.0,
            net_pnl REAL NOT NULL DEFAULT 0.0,
            stop_loss REAL,
            target_price REAL,
            strategy_tag TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            exit_reason TEXT NOT NULL DEFAULT 'MANUAL',
            entry_timestamp TEXT,
            executed_at TEXT NOT NULL
        );
        INSERT INTO users VALUES (1, 'legacy', 'hash', 100000.0, 'delivery', '2026-12-01T10:00:00+05:30');
        INSERT INTO wallets VALUES (1, 100000.0, '2026-12-01T10:00:00+05:30');
        """
    )
    conn.commit()
    conn.close()

    init_db(legacy_db)
    assert get_wallet_balance(legacy_db, 1) == pytest.approx(100_000.0)
    assert len(get_strategies(legacy_db, 1)) >= 5


def test_order_validation_guards(db_file: Path) -> None:
    user = create_user(db_file, "guarduser", "pass1234", starting_capital=10_000.0, charge_mode="raw")
    uid = user["id"]

    with pytest.raises(InsufficientFundsError):
        execute_buy(db_file, uid, "INFY.NS", 20, 1000.0)

    with pytest.raises(ValueError):
        execute_buy(db_file, uid, "INFY.NS", 1, 1000.0, stop_loss=1050.0)

    with pytest.raises(ValueError):
        execute_buy(db_file, uid, "INFY.NS", 1, 1000.0, target_price=950.0)

    execute_buy(db_file, uid, "INFY.NS", 5, 1000.0)
    with pytest.raises(InsufficientHoldingsError):
        execute_sell(db_file, uid, "INFY.NS", 6, 1020.0)


def test_sl_target_session_high_low_backfill(db_file: Path) -> None:
    user = create_user(db_file, "sltester", "pass1234", starting_capital=100_000.0, charge_mode="raw")
    uid = user["id"]

    execute_buy(
        db_file,
        uid,
        "SBIN.NS",
        10,
        500.0,
        stop_loss=480.0,
        target_price=530.0,
        executed_at="2026-12-03T10:10:00+05:30",
    )
    execute_buy(
        db_file,
        uid,
        "ICICIBANK.NS",
        10,
        1000.0,
        stop_loss=970.0,
        target_price=1040.0,
        executed_at="2026-12-03T10:10:00+05:30",
    )
    execute_buy(
        db_file,
        uid,
        "HDFCBANK.NS",
        5,
        1500.0,
        stop_loss=1450.0,
        target_price=1600.0,
        executed_at="2026-12-03T10:10:00+05:30",
    )

    candles_by_sym = {
        "SBIN.NS": pd.DataFrame(
            {
                "Open": [495.0, 505.0, 520.0],
                "High": [500.0, 515.0, 535.0],
                "Low": [470.0, 495.0, 512.0],
                "Close": [498.0, 512.0, 532.0],
                "Volume": [1000, 1000, 1000],
            },
            index=pd.DatetimeIndex(
                [
                    "2026-12-03 10:00:00+05:30",
                    "2026-12-03 10:15:00+05:30",
                    "2026-12-03 10:30:00+05:30",
                ]
            ),
        ),
        "ICICIBANK.NS": pd.DataFrame(
            {
                "Open": [1000.0],
                "High": [1050.0],
                "Low": [960.0],
                "Close": [1010.0],
                "Volume": [2000],
            },
            index=pd.DatetimeIndex(["2026-12-03 10:15:00+05:30"]),
        ),
        "HDFCBANK.NS": pd.DataFrame(
            {
                "Open": [1500.0],
                "High": [1540.0],
                "Low": [1480.0],
                "Close": [1520.0],
                "Volume": [1500],
            },
            index=pd.DatetimeIndex(["2026-12-03 10:15:00+05:30"]),
        ),
    }

    triggered = check_and_trigger_sl_targets(
        db_path=db_file,
        user_id=uid,
        candle_fetcher=lambda sym, _opened: candles_by_sym[sym],
    )

    by_sym = {t.symbol: t for t in triggered}
    assert set(by_sym.keys()) == {"SBIN.NS", "ICICIBANK.NS"}
    assert by_sym["SBIN.NS"].exit_reason == "AUTO_TARGET"
    assert by_sym["SBIN.NS"].exit_price == pytest.approx(530.0)
    assert by_sym["SBIN.NS"].net_pnl == pytest.approx(300.0)

    assert by_sym["ICICIBANK.NS"].exit_reason == "AUTO_SL"
    assert by_sym["ICICIBANK.NS"].exit_price == pytest.approx(970.0)
    assert by_sym["ICICIBANK.NS"].net_pnl == pytest.approx(-300.0)

    remaining = get_positions(db_file, uid)
    assert len(remaining) == 1
    assert remaining[0]["symbol"] == "HDFCBANK.NS"


def test_analytics_equity_curve_strategy_and_allocation(db_file: Path) -> None:
    user = create_user(db_file, "analyst", "pass1234", starting_capital=100_000.0, charge_mode="raw")
    uid = user["id"]

    execute_buy(db_file, uid, "TCS.NS", 10, 1000.0, strategy_tag="Breakout", executed_at="2026-12-01T10:00:00+05:30")
    execute_sell(db_file, uid, "TCS.NS", 10, 1200.0, executed_at="2026-12-01T12:00:00+05:30")

    execute_buy(db_file, uid, "INFY.NS", 10, 1000.0, strategy_tag="EMA Crossover", executed_at="2026-12-02T10:00:00+05:30")
    execute_sell(db_file, uid, "INFY.NS", 10, 900.0, executed_at="2026-12-02T14:00:00+05:30")

    execute_buy(db_file, uid, "RELIANCE.NS", 10, 1000.0, strategy_tag="Breakout", executed_at="2026-12-03T10:00:00+05:30")
    execute_sell(db_file, uid, "RELIANCE.NS", 10, 1150.0, executed_at="2026-12-03T11:00:00+05:30")

    execute_buy(db_file, uid, "HDFCBANK.NS", 10, 1500.0, strategy_tag="Swing", executed_at="2026-12-04T10:00:00+05:30")

    closed = get_trade_log(db_file, uid, side="SELL")
    positions = get_positions(db_file, uid)
    enriched = enrich_open_positions(positions, {"HDFCBANK.NS": 1600.0})
    cash = get_wallet_balance(db_file, uid)

    summary = compute_analytics_summary(closed, enriched, 100_000.0, cash)
    assert summary["total_closed_trades"] == 3
    assert summary["win_rate_pct"] == pytest.approx(66.67)
    assert summary["realized_net_pnl"] == pytest.approx(2500.0)
    assert summary["unrealized_pnl"] == pytest.approx(1000.0)
    assert summary["profit_factor"] == pytest.approx(3.5)
    assert summary["max_drawdown_inr"] == pytest.approx(1000.0)
    assert summary["avg_win_hold_hours"] == pytest.approx(1.5)
    assert summary["avg_loss_hold_hours"] == pytest.approx(4.0)

    curve = compute_equity_curve(closed, 100_000.0)
    assert list(curve["equity"]) == [102_000.0, 101_000.0, 102_500.0]

    strat_df = compute_strategy_breakdown(closed)
    breakout_row = strat_df[strat_df["Strategy"] == "Breakout"].iloc[0]
    assert breakout_row["Trades"] == 2
    assert breakout_row["Win Rate (%)"] == pytest.approx(100.0)
    assert breakout_row["Net P&L (₹)"] == pytest.approx(3500.0)

    stock_alloc, sector_alloc = compute_allocation(enriched)
    assert stock_alloc["Weight (%)"].sum() == pytest.approx(100.0)
    assert sector_alloc.iloc[0]["Sector"] == "Banking & Finance"

    eq_opt = build_echarts_equity_option(curve)
    assert isinstance(eq_opt["dataset"]["source"], pd.DataFrame)
    bar_opt = build_echarts_strategy_bar_option(strat_df)
    assert len(bar_opt["series"]) == 2
    alloc_opt = build_echarts_allocation_option(sector_alloc, "Sector", "Sectors")
    assert alloc_opt["series"][0]["type"] == "pie"

    assert compute_r_multiple(1000.0, 1150.0, 950.0) == pytest.approx(3.0)
    assert compute_r_multiple(1000.0, 950.0, None) is None
    assert compute_position_size_for_risk(1000.0, 980.0, 2000.0, 50_000.0) == 50
    assert compute_position_size_for_risk(1000.0, 980.0, 2000.0, 100_000.0) == 100

    daily_df = compute_daily_pnl_summary(closed)
    assert len(daily_df) == 3
    daily_opt = build_echarts_daily_pnl_option(daily_df)
    assert len(daily_opt["series"]) == 2

    outcome_df = compute_outcome_breakdown(closed)
    assert not outcome_df.empty


def test_market_data_helpers_and_chart_specs() -> None:
    assert normalize_indian_symbol("reliance") == "RELIANCE.NS"
    assert normalize_indian_symbol("TCS.BO") == "TCS.BO"
    assert normalize_indian_symbol("NIFTY 50") == "^NSEI"
    assert normalize_indian_symbol("BANK NIFTY") == "^NSEBANK"

    assert coerce_period_for_interval("1wk", "5y") == "5y"
    assert coerce_period_for_interval("1d", "6mo") == "6mo"

    idx = pd.date_range("2026-12-03 09:15", periods=5, freq="15min")
    multi_df = pd.DataFrame(
        {
            ("Open", "RELIANCE.NS"): [100, 101, 102, 103, 104],
            ("High", "RELIANCE.NS"): [102, 103, 104, 105, 106],
            ("Low", "RELIANCE.NS"): [99, 100, 101, 102, 103],
            ("Close", "RELIANCE.NS"): [101, 102, 103, 104, 105],
            ("Volume", "RELIANCE.NS"): [1000, 1200, 1100, 1300, 1500],
        },
        index=idx,
    )
    norm_df = normalize_ohlcv_df(multi_df)
    assert list(norm_df.columns) == ["Open", "High", "Low", "Close", "Volume"]
    assert norm_df.index.tz is not None

    echarts_opt = build_echarts_candlestick_option(
        norm_df,
        "RELIANCE.NS",
        interval="15m",
        open_position={"avg_entry_price": 102.0, "stop_loss": 98.0, "target_price": 110.0},
    )
    assert isinstance(echarts_opt["dataset"]["source"], pd.DataFrame)
    assert echarts_opt["series"][0]["type"] == "candlestick"
    assert len(echarts_opt["series"][0]["markLine"]["data"]) == 3

    fig_intraday = build_candlestick_figure(
        norm_df,
        "RELIANCE.NS",
        interval="15m",
        open_position={"avg_entry_price": 102.0, "stop_loss": 98.0, "target_price": 110.0},
    )
    assert len(fig_intraday.layout.xaxis.rangebreaks) == 2

    fig_daily = build_candlestick_figure(norm_df, "RELIANCE.NS", interval="1d")
    assert len(fig_daily.layout.xaxis.rangebreaks) == 1

    fig_empty = build_candlestick_figure(pd.DataFrame(), "RELIANCE.NS", interval="15m")
    assert len(fig_empty.data) == 0


def test_limit_orders_funds_ledger_and_sip_projector(db_file: Path) -> None:
    from datetime import datetime
    from core.db import IST

    user = create_user(db_file, "investor1", "pass1234", starting_capital=100_000.0, charge_mode="raw")
    uid = user["id"]

    # Deposit & withdraw funds ledger + net deposits return accuracy
    new_bal = adjust_wallet_funds(db_file, uid, "DEPOSIT", 50_000.0, note="Monthly SIP")
    assert new_bal == pytest.approx(150_000.0)
    new_bal = adjust_wallet_funds(db_file, uid, "WITHDRAW", 10_000.0, note="Partial withdrawal")
    assert new_bal == pytest.approx(140_000.0)
    assert get_net_deposits(db_file, uid) == pytest.approx(40_000.0)
    assert len(get_funds_ledger(db_file, uid)) == 3  # INITIAL + DEPOSIT + WITHDRAW

    with pytest.raises(ValueError):
        adjust_wallet_funds(db_file, uid, "WITHDRAW", 500_000.0)

    # Deposits must not inflate trading return %
    summary = compute_analytics_summary([], [], 100_000.0, new_bal, net_deposits=40_000.0)
    assert summary["total_return_pct"] == pytest.approx(0.0)

    # Queue BUY limit & cancellable order
    o1 = place_limit_order(
        db_file,
        uid,
        "RELIANCE.NS",
        "BUY",
        10,
        2400.0,
        stop_loss=2300.0,
        target_price=2650.0,
        strategy_tag="Support Bounce",
        created_at="2026-12-03T10:00:00+05:30",
    )
    o2 = place_limit_order(
        db_file,
        uid,
        "TCS.NS",
        "BUY",
        5,
        3500.0,
        created_at="2026-12-03T10:00:00+05:30",
    )
    cancel_limit_order(db_file, uid, int(o2["id"]))
    assert len(get_pending_orders(db_file, uid, status="OPEN")) == 1

    candles = pd.DataFrame(
        {
            "Open": [2430.0, 2410.0],
            "High": [2440.0, 2425.0],
            "Low": [2415.0, 2390.0],  # 10:15 candle dips below 2400 limit!
            "Close": [2420.0, 2418.0],
            "Volume": [1000, 1200],
        },
        index=pd.DatetimeIndex(
            ["2026-12-03 10:05:00+05:30", "2026-12-03 10:15:00+05:30"]
        ),
    )
    filled = check_and_fill_pending_orders(db_file, uid, lambda _s, _t: candles)
    assert len(filled) == 1
    assert filled[0].symbol == "RELIANCE.NS"
    assert filled[0].price == pytest.approx(2400.0)
    assert len(get_pending_orders(db_file, uid, status="OPEN")) == 0
    assert len(get_positions(db_file, uid)) == 1

    # SIP projection + ECharts spec
    sip_df = compute_sip_projection(10_000.0, 12.0, 5)
    assert len(sip_df) == 5
    assert sip_df.iloc[-1]["Invested (₹)"] == pytest.approx(600_000.0)
    assert sip_df.iloc[-1]["Projected Value (₹)"] > 800_000.0
    sip_opt = build_echarts_sip_option(sip_df)
    assert len(sip_opt["series"]) == 2

    # Market open/closed clock helper
    assert is_indian_market_open(datetime(2026, 12, 4, 11, 0, tzinfo=IST))[0] is True  # Friday
    assert is_indian_market_open(datetime(2026, 12, 4, 16, 0, tzinfo=IST))[0] is False
    assert is_indian_market_open(datetime(2026, 12, 5, 11, 0, tzinfo=IST))[0] is False  # Saturday
