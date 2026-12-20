"""Unified PostgreSQL (psycopg) and local SQLite trading & market cache repository."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
import uuid
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterator, Optional, Sequence

try:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.types.json import Jsonb
except ImportError:  # pragma: no cover - optional when running SQLite-only sandbox
    psycopg = None  # type: ignore[assignment]
    dict_row = None  # type: ignore[assignment]
    Jsonb = None  # type: ignore[assignment]

from app.core.auth import hash_password, verify_password
from app.core.config import Settings
from app.market_data.catalog import normalize_symbol, resolve_exchange
from app.quant.charges import (
    apply_slippage,
    calculate_order_charges,
    statutory_charges_total,
)
from app.market_data.providers import parse_ist_datetime
from app.schemas.backtest import (
    BacktestMetricsSummary,
    BacktestRunResult,
    BacktestTradeRecord,
    EquityPoint,
    RegimeBreakdown,
)
from app.schemas.common import (
    ChargeProfile,
    EmotionalState,
    Exchange,
    FreshnessTier,
    OrderSide,
    OrderStatus,
    OrderType,
    Segment,
)
from app.schemas.journal import (
    AlertCreateRequest,
    JournalEntryCreateRequest,
    JournalEntryRecord,
    JournalEntryUpdateRequest,
    StrategyCreateRequest,
    StrategyRecord,
    StrategyUpdateRequest,
    WatchlistAddItemRequest,
    WatchlistCreateRequest,
    WatchlistReorderRequest,
    WatchlistUpdateRequest,
)
from app.schemas.market import CandleBar
from app.schemas.profile import (
    AccountRegisterRequest,
    PublicAccountSummary,
    UserPreferences,
    UserProfileSettingsResponse,
    UserProfileSettingsUpdateRequest,
)
from app.schemas.trading import (
    ExecutionRecord,
    FundsAdjustmentRequest,
    FundsLedgerItem,
    OrderRecord,
    PortfolioCreateRequest,
    PositionUpdateRequest,
)

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
ZERO_2DP = Decimal("0.00")
ZERO_4DP = Decimal("0.0000")

DEFAULT_SEED_STRATEGIES: tuple[dict[str, Any], ...] = (
    {
        "name": "EMA 20/50 Trend Follow",
        "category": "SWING",
        "target_rr": Decimal("2.50"),
        "default_timeframe": "1d",
        "rules_markdown": (
            "1. Confirm price is above rising 50 EMA and 20 EMA crosses above 50 EMA.\n"
            "2. Define stop-loss below recent swing low (cap risk <= 1% of portfolio equity).\n"
            "3. Target >= 2.5R or trail stop below 20 EMA close."
        ),
    },
    {
        "name": "RSI Oversold Bounce",
        "category": "MEAN_REVERSION",
        "target_rr": Decimal("2.00"),
        "default_timeframe": "1d",
        "rules_markdown": (
            "1. Screen liquid Nifty 50 stocks where Wilder RSI(14) dipped below 30.\n"
            "2. Enter only after RSI(14) turns back above 30 on strong close.\n"
            "3. Keep hard stop below reversal candle low and exit near RSI 60."
        ),
    },
)

DEFAULT_WATCHLIST_NAME = "Nifty 50 Core"
DEFAULT_WATCHLIST_SYMBOLS: tuple[str, ...] = (
    "RELIANCE",
    "TCS",
    "INFY",
    "HDFCBANK",
    "ICICIBANK",
    "SBIN",
    "BHARTIARTL",
    "ITC",
    "LT",
    "TITAN",
)

_SQLITE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS profiles (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT 'Trader',
    preferred_market TEXT NOT NULL DEFAULT 'NSE' CHECK (preferred_market IN ('NSE', 'BSE', 'BOTH')),
    beginner_explain_mode INTEGER NOT NULL DEFAULT 1,
    preferences_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS local_accounts (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    email TEXT,
    display_name TEXT NOT NULL DEFAULT 'Trader',
    password_hash TEXT NOT NULL,
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_username_lower ON local_accounts(LOWER(username));
CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_email_lower ON local_accounts(LOWER(email)) WHERE email IS NOT NULL;

CREATE TABLE IF NOT EXISTS portfolios (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    market TEXT NOT NULL DEFAULT 'NSE' CHECK (market IN ('NSE', 'BSE')),
    currency TEXT NOT NULL DEFAULT 'INR' CHECK (currency IN ('INR')),
    initial_capital TEXT NOT NULL CHECK (CAST(initial_capital AS REAL) > 0),
    cash_balance TEXT NOT NULL CHECK (CAST(cash_balance AS REAL) >= 0),
    charge_profile TEXT NOT NULL DEFAULT 'NSE_CNC' CHECK (charge_profile IN ('NSE_CNC', 'NSE_MIS', 'RAW')),
    max_trade_risk_pct TEXT NOT NULL DEFAULT '1.00' CHECK (CAST(max_trade_risk_pct AS REAL) > 0 AND CAST(max_trade_risk_pct AS REAL) <= 25),
    daily_loss_limit_pct TEXT NOT NULL DEFAULT '3.00' CHECK (CAST(daily_loss_limit_pct AS REAL) > 0 AND CAST(daily_loss_limit_pct AS REAL) <= 50),
    max_sector_exposure_pct TEXT NOT NULL DEFAULT '35.00' CHECK (CAST(max_sector_exposure_pct AS REAL) > 0 AND CAST(max_sector_exposure_pct AS REAL) <= 100),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_portfolios_user_id ON portfolios(user_id);

CREATE TABLE IF NOT EXISTS funds_ledger (
    id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    entry_type TEXT NOT NULL CHECK (
        entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE', 'RESET')
    ),
    amount TEXT NOT NULL,
    balance_after TEXT NOT NULL CHECK (CAST(balance_after AS REAL) >= 0),
    reference_id TEXT,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_funds_ledger_portfolio ON funds_ledger(portfolio_id, created_at DESC);

CREATE TABLE IF NOT EXISTS strategies (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'SWING' CHECK (category IN ('INTRADAY', 'SWING', 'POSITIONAL', 'MEAN_REVERSION', 'MOMENTUM')),
    rules_markdown TEXT NOT NULL DEFAULT '',
    target_rr TEXT NOT NULL DEFAULT '2.00' CHECK (CAST(target_rr AS REAL) > 0),
    default_timeframe TEXT NOT NULL DEFAULT '1d',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
    idempotency_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    order_type TEXT NOT NULL CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP', 'STOP_LIMIT')),
    quantity TEXT NOT NULL CHECK (CAST(quantity AS REAL) > 0),
    filled_quantity TEXT NOT NULL DEFAULT '0.0000' CHECK (CAST(filled_quantity AS REAL) >= 0 AND CAST(filled_quantity AS REAL) <= CAST(quantity AS REAL)),
    limit_price TEXT,
    stop_price TEXT,
    planned_sl TEXT,
    planned_target TEXT,
    intended_holding_months INTEGER,
    slippage_bps TEXT NOT NULL DEFAULT '5.00',
    max_fill_pct TEXT NOT NULL DEFAULT '100.00',
    triggered INTEGER NOT NULL DEFAULT 0,
    validity TEXT NOT NULL DEFAULT 'DAY',
    order_mode TEXT NOT NULL DEFAULT 'REGULAR',
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'FILLED', 'CANCELLED', 'REJECTED')),
    rejection_reason TEXT NOT NULL DEFAULT '',
    data_source TEXT NOT NULL,
    data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (portfolio_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_orders_portfolio_status ON orders(portfolio_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    fill_qty TEXT NOT NULL CHECK (CAST(fill_qty AS REAL) > 0),
    reference_price TEXT NOT NULL CHECK (CAST(reference_price AS REAL) > 0),
    fill_price TEXT NOT NULL CHECK (CAST(fill_price AS REAL) > 0),
    slippage_cost TEXT NOT NULL DEFAULT '0.0000',
    brokerage_fee TEXT NOT NULL DEFAULT '0.0000',
    stt_fee TEXT NOT NULL DEFAULT '0.0000',
    exchange_fee TEXT NOT NULL DEFAULT '0.0000',
    sebi_fee TEXT NOT NULL DEFAULT '0.0000',
    stamp_duty TEXT NOT NULL DEFAULT '0.0000',
    gst_fee TEXT NOT NULL DEFAULT '0.0000',
    total_charges TEXT NOT NULL DEFAULT '0.0000',
    realized_gross_pnl TEXT NOT NULL DEFAULT '0.0000',
    realized_net_pnl TEXT NOT NULL DEFAULT '0.0000',
    data_source TEXT NOT NULL,
    data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
    executed_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_executions_portfolio_time ON executions(portfolio_id, executed_at DESC);

CREATE TABLE IF NOT EXISTS positions (
    id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
    sector TEXT NOT NULL DEFAULT 'Other',
    quantity TEXT NOT NULL CHECK (CAST(quantity AS REAL) > 0),
    avg_entry_price TEXT NOT NULL CHECK (CAST(avg_entry_price AS REAL) > 0),
    open_buy_fees TEXT NOT NULL DEFAULT '0.0000' CHECK (CAST(open_buy_fees AS REAL) >= 0),
    planned_sl TEXT,
    planned_target TEXT,
    intended_holding_months INTEGER,
    investment_thesis TEXT NOT NULL DEFAULT '',
    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
    opened_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (portfolio_id, symbol, exchange, segment)
);

CREATE TABLE IF NOT EXISTS journal_entries (
    id TEXT PRIMARY KEY,
    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    entry_price TEXT,
    exit_price TEXT,
    planned_sl TEXT,
    planned_target TEXT,
    realized_net_pnl TEXT,
    r_multiple TEXT,
    intended_holding_months INTEGER,
    conviction INTEGER NOT NULL DEFAULT 3 CHECK (conviction BETWEEN 1 AND 5),
    thesis TEXT NOT NULL DEFAULT '',
    entry_reason TEXT NOT NULL DEFAULT '',
    exit_reason TEXT NOT NULL DEFAULT '',
    risk_factors TEXT NOT NULL DEFAULT '',
    market_conditions TEXT NOT NULL DEFAULT '',
    exit_reflection TEXT NOT NULL DEFAULT '',
    emotional_state TEXT NOT NULL DEFAULT 'CALM' CHECK (
        emotional_state IN ('CALM', 'CONFIDENT', 'FOMO', 'FEARFUL', 'REVENGE', 'HESITANT')
    ),
    mistake_tags TEXT NOT NULL DEFAULT '[]',
    screenshot_paths TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_journal_portfolio_created ON journal_entries(portfolio_id, created_at DESC);

CREATE TABLE IF NOT EXISTS backtest_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
    run_name TEXT NOT NULL,
    strategy_template TEXT NOT NULL,
    universe_symbols TEXT NOT NULL,
    timeframe TEXT NOT NULL DEFAULT '1d',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    in_sample_cutoff TEXT,
    initial_capital TEXT NOT NULL CHECK (CAST(initial_capital AS REAL) > 0),
    slippage_bps TEXT NOT NULL DEFAULT '5.00' CHECK (CAST(slippage_bps AS REAL) >= 0),
    charge_profile TEXT NOT NULL DEFAULT 'NSE_CNC' CHECK (charge_profile IN ('NSE_CNC', 'NSE_MIS', 'RAW')),
    parameters_json TEXT NOT NULL DEFAULT '{}',
    total_trades INTEGER NOT NULL DEFAULT 0,
    win_rate_pct TEXT NOT NULL DEFAULT '0.00',
    profit_factor TEXT,
    expectancy TEXT NOT NULL DEFAULT '0.0000',
    sharpe_ratio TEXT NOT NULL DEFAULT '0.0000',
    sortino_ratio TEXT NOT NULL DEFAULT '0.0000',
    max_drawdown_pct TEXT NOT NULL DEFAULT '0.00',
    net_return_pct TEXT NOT NULL DEFAULT '0.00',
    final_equity TEXT NOT NULL DEFAULT '0.0000',
    equity_curve_json TEXT NOT NULL DEFAULT '[]',
    regime_stats_json TEXT NOT NULL DEFAULT '{}',
    universe_caveat TEXT NOT NULL DEFAULT '',
    data_source TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_backtest_runs_user ON backtest_runs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS backtest_trades (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES backtest_runs(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL DEFAULT 'BUY' CHECK (side IN ('BUY', 'SELL')),
    entry_ts TEXT NOT NULL,
    exit_ts TEXT NOT NULL,
    quantity TEXT NOT NULL,
    entry_price TEXT NOT NULL,
    exit_price TEXT NOT NULL,
    gross_pnl TEXT NOT NULL,
    total_costs TEXT NOT NULL,
    net_pnl TEXT NOT NULL,
    r_multiple TEXT NOT NULL DEFAULT '0.00',
    sample_split TEXT NOT NULL DEFAULT 'IN_SAMPLE' CHECK (sample_split IN ('IN_SAMPLE', 'OUT_OF_SAMPLE')),
    regime_label TEXT NOT NULL DEFAULT 'SIDEWAYS' CHECK (regime_label IN ('BULL', 'BEAR', 'SIDEWAYS'))
);
CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_trades(run_id, entry_ts);

CREATE TABLE IF NOT EXISTS market_bars_cache (
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    timeframe TEXT NOT NULL,
    bar_ts TEXT NOT NULL,
    open TEXT NOT NULL,
    high TEXT NOT NULL,
    low TEXT NOT NULL,
    close TEXT NOT NULL,
    volume INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    freshness_tier TEXT NOT NULL CHECK (freshness_tier IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (symbol, exchange, timeframe, bar_ts)
);

CREATE TABLE IF NOT EXISTS watchlists (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS watchlist_items (
    id TEXT PRIMARY KEY,
    watchlist_id TEXT NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    notes TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL,
    UNIQUE (watchlist_id, symbol, exchange)
);

CREATE TABLE IF NOT EXISTS price_alerts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    condition TEXT NOT NULL CHECK (condition IN ('ABOVE', 'BELOW', 'RSI_BELOW', 'RSI_ABOVE')),
    threshold TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    triggered_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS signal_snapshots (
    id TEXT PRIMARY KEY,
    snapshot_date TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    mode TEXT NOT NULL CHECK (mode IN ('swing', 'positional')),
    core_status TEXT NOT NULL,
    core_confidence INTEGER NOT NULL,
    final_status TEXT NOT NULL,
    plan_json TEXT NOT NULL DEFAULT '{}',
    regime_json TEXT NOT NULL DEFAULT '{}',
    events_json TEXT NOT NULL DEFAULT '{}',
    institution_json TEXT NOT NULL DEFAULT '{}',
    mention_counts_json TEXT NOT NULL DEFAULT '{}',
    context_decision_json TEXT NOT NULL DEFAULT '{}',
    context_veto TEXT,
    flags_json TEXT NOT NULL DEFAULT '[]',
    data_timestamp TEXT NOT NULL DEFAULT '',
    config_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (snapshot_date, symbol, exchange, mode)
);
CREATE INDEX IF NOT EXISTS idx_signal_snapshots_symbol ON signal_snapshots(symbol, mode, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS idx_signal_snapshots_date ON signal_snapshots(snapshot_date DESC);

CREATE TABLE IF NOT EXISTS signal_universe_snapshots (
    as_of_session TEXT PRIMARY KEY,
    payload_json TEXT NOT NULL,
    generated_at TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_signal_universe_snapshots_created ON signal_universe_snapshots(created_at DESC);

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id TEXT PRIMARY KEY,
    user_id TEXT,
    event_type TEXT NOT NULL,
    actor_mode TEXT NOT NULL DEFAULT '',
    target_id TEXT,
    ip_address TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC);
"""

_POSTGRES_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS app_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS profiles (
        id UUID PRIMARY KEY,
        display_name TEXT NOT NULL DEFAULT 'Trader',
        preferred_market TEXT NOT NULL DEFAULT 'NSE' CHECK (preferred_market IN ('NSE', 'BSE', 'BOTH')),
        beginner_explain_mode BOOLEAN NOT NULL DEFAULT TRUE,
        preferences_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE profiles ADD COLUMN IF NOT EXISTS preferences_json JSONB NOT NULL DEFAULT '{}'::jsonb",
    """
    CREATE TABLE IF NOT EXISTS local_accounts (
        id UUID PRIMARY KEY,
        username TEXT NOT NULL UNIQUE,
        email TEXT,
        display_name TEXT NOT NULL DEFAULT 'Trader',
        password_hash TEXT NOT NULL,
        token_version INTEGER NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE local_accounts ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_username_lower ON local_accounts(LOWER(username))",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_email_lower ON local_accounts(LOWER(email)) WHERE email IS NOT NULL",
    """
    CREATE TABLE IF NOT EXISTS portfolios (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL,
        name TEXT NOT NULL,
        market TEXT NOT NULL DEFAULT 'NSE' CHECK (market IN ('NSE', 'BSE')),
        currency TEXT NOT NULL DEFAULT 'INR' CHECK (currency IN ('INR')),
        initial_capital NUMERIC(18, 4) NOT NULL CHECK (initial_capital > 0),
        cash_balance NUMERIC(18, 4) NOT NULL CHECK (cash_balance >= 0),
        charge_profile TEXT NOT NULL DEFAULT 'NSE_CNC' CHECK (charge_profile IN ('NSE_CNC', 'NSE_MIS', 'RAW')),
        max_trade_risk_pct NUMERIC(6, 2) NOT NULL DEFAULT 1.00 CHECK (max_trade_risk_pct > 0 AND max_trade_risk_pct <= 25),
        daily_loss_limit_pct NUMERIC(6, 2) NOT NULL DEFAULT 3.00 CHECK (daily_loss_limit_pct > 0 AND daily_loss_limit_pct <= 50),
        max_sector_exposure_pct NUMERIC(6, 2) NOT NULL DEFAULT 35.00 CHECK (max_sector_exposure_pct > 0 AND max_sector_exposure_pct <= 100),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_portfolios_user_id ON portfolios(user_id)",
    """
    CREATE TABLE IF NOT EXISTS funds_ledger (
        id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        entry_type TEXT NOT NULL CHECK (
            entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE', 'RESET')
        ),
        amount NUMERIC(18, 4) NOT NULL,
        balance_after NUMERIC(18, 4) NOT NULL CHECK (balance_after >= 0),
        reference_id UUID,
        note TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_funds_ledger_portfolio ON funds_ledger(portfolio_id, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS strategies (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL,
        name TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT 'SWING' CHECK (category IN ('INTRADAY', 'SWING', 'POSITIONAL', 'MEAN_REVERSION', 'MOMENTUM')),
        rules_markdown TEXT NOT NULL DEFAULT '',
        target_rr NUMERIC(6, 2) NOT NULL DEFAULT 2.00 CHECK (target_rr > 0),
        default_timeframe TEXT NOT NULL DEFAULT '1d',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (user_id, name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS orders (
        id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        strategy_id UUID REFERENCES strategies(id) ON DELETE SET NULL,
        idempotency_key TEXT NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
        segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
        side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
        order_type TEXT NOT NULL CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP', 'STOP_LIMIT')),
        quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
        filled_quantity NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (filled_quantity >= 0 AND filled_quantity <= quantity),
        limit_price NUMERIC(18, 4),
        stop_price NUMERIC(18, 4),
        planned_sl NUMERIC(18, 4),
        planned_target NUMERIC(18, 4),
        intended_holding_months INTEGER,
        slippage_bps NUMERIC(8, 2) NOT NULL DEFAULT 5.00,
        max_fill_pct NUMERIC(6, 2) NOT NULL DEFAULT 100.00,
        triggered BOOLEAN NOT NULL DEFAULT FALSE,
        validity TEXT NOT NULL DEFAULT 'DAY',
        order_mode TEXT NOT NULL DEFAULT 'REGULAR',
        status TEXT NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'FILLED', 'CANCELLED', 'REJECTED')),
        rejection_reason TEXT NOT NULL DEFAULT '',
        data_source TEXT NOT NULL,
        data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (portfolio_id, idempotency_key)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_orders_portfolio_status ON orders(portfolio_id, status, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS executions (
        id UUID PRIMARY KEY,
        order_id UUID NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
        portfolio_id UUID NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        symbol TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
        fill_qty NUMERIC(18, 4) NOT NULL CHECK (fill_qty > 0),
        reference_price NUMERIC(18, 4) NOT NULL CHECK (reference_price > 0),
        fill_price NUMERIC(18, 4) NOT NULL CHECK (fill_price > 0),
        slippage_cost NUMERIC(18, 4) NOT NULL DEFAULT 0,
        brokerage_fee NUMERIC(18, 4) NOT NULL DEFAULT 0,
        stt_fee NUMERIC(18, 4) NOT NULL DEFAULT 0,
        exchange_fee NUMERIC(18, 4) NOT NULL DEFAULT 0,
        sebi_fee NUMERIC(18, 4) NOT NULL DEFAULT 0,
        stamp_duty NUMERIC(18, 4) NOT NULL DEFAULT 0,
        gst_fee NUMERIC(18, 4) NOT NULL DEFAULT 0,
        total_charges NUMERIC(18, 4) NOT NULL DEFAULT 0,
        realized_gross_pnl NUMERIC(18, 4) NOT NULL DEFAULT 0,
        realized_net_pnl NUMERIC(18, 4) NOT NULL DEFAULT 0,
        data_source TEXT NOT NULL,
        data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
        executed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_executions_portfolio_time ON executions(portfolio_id, executed_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS positions (
        id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
        segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
        sector TEXT NOT NULL DEFAULT 'Other',
        quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
        avg_entry_price NUMERIC(18, 4) NOT NULL CHECK (avg_entry_price > 0),
        open_buy_fees NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (open_buy_fees >= 0),
        planned_sl NUMERIC(18, 4),
        planned_target NUMERIC(18, 4),
        intended_holding_months INTEGER,
        investment_thesis TEXT NOT NULL DEFAULT '',
        strategy_id UUID REFERENCES strategies(id) ON DELETE SET NULL,
        opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (portfolio_id, symbol, exchange, segment)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS journal_entries (
        id UUID PRIMARY KEY,
        portfolio_id UUID NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        order_id UUID REFERENCES orders(id) ON DELETE SET NULL,
        strategy_id UUID REFERENCES strategies(id) ON DELETE SET NULL,
        symbol TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
        entry_price NUMERIC(18, 4),
        exit_price NUMERIC(18, 4),
        planned_sl NUMERIC(18, 4),
        planned_target NUMERIC(18, 4),
        realized_net_pnl NUMERIC(18, 4),
        r_multiple NUMERIC(8, 2),
        intended_holding_months INTEGER,
        conviction SMALLINT NOT NULL DEFAULT 3 CHECK (conviction BETWEEN 1 AND 5),
        thesis TEXT NOT NULL DEFAULT '',
        entry_reason TEXT NOT NULL DEFAULT '',
        exit_reason TEXT NOT NULL DEFAULT '',
        risk_factors TEXT NOT NULL DEFAULT '',
        market_conditions TEXT NOT NULL DEFAULT '',
        exit_reflection TEXT NOT NULL DEFAULT '',
        emotional_state TEXT NOT NULL DEFAULT 'CALM' CHECK (
            emotional_state IN ('CALM', 'CONFIDENT', 'FOMO', 'FEARFUL', 'REVENGE', 'HESITANT')
        ),
        mistake_tags TEXT[] NOT NULL DEFAULT '{}',
        screenshot_paths TEXT[] NOT NULL DEFAULT '{}',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_journal_portfolio_created ON journal_entries(portfolio_id, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS backtest_runs (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL,
        strategy_id UUID REFERENCES strategies(id) ON DELETE SET NULL,
        run_name TEXT NOT NULL,
        strategy_template TEXT NOT NULL,
        universe_symbols TEXT[] NOT NULL,
        timeframe TEXT NOT NULL DEFAULT '1d',
        start_date DATE NOT NULL,
        end_date DATE NOT NULL,
        in_sample_cutoff DATE,
        initial_capital NUMERIC(18, 4) NOT NULL CHECK (initial_capital > 0),
        slippage_bps NUMERIC(8, 2) NOT NULL DEFAULT 5.00 CHECK (slippage_bps >= 0),
        charge_profile TEXT NOT NULL DEFAULT 'NSE_CNC' CHECK (charge_profile IN ('NSE_CNC', 'NSE_MIS', 'RAW')),
        parameters_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        total_trades INTEGER NOT NULL DEFAULT 0,
        win_rate_pct NUMERIC(8, 2) NOT NULL DEFAULT 0,
        profit_factor NUMERIC(10, 4),
        expectancy NUMERIC(18, 4) NOT NULL DEFAULT 0,
        sharpe_ratio NUMERIC(10, 4) NOT NULL DEFAULT 0,
        sortino_ratio NUMERIC(10, 4) NOT NULL DEFAULT 0,
        max_drawdown_pct NUMERIC(8, 2) NOT NULL DEFAULT 0,
        net_return_pct NUMERIC(10, 2) NOT NULL DEFAULT 0,
        final_equity NUMERIC(18, 4) NOT NULL DEFAULT 0,
        equity_curve_json JSONB NOT NULL DEFAULT '[]'::jsonb,
        regime_stats_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        universe_caveat TEXT NOT NULL DEFAULT '',
        data_source TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_backtest_runs_user ON backtest_runs(user_id, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS backtest_trades (
        id UUID PRIMARY KEY,
        run_id UUID NOT NULL REFERENCES backtest_runs(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        symbol TEXT NOT NULL,
        side TEXT NOT NULL DEFAULT 'BUY' CHECK (side IN ('BUY', 'SELL')),
        entry_ts TIMESTAMPTZ NOT NULL,
        exit_ts TIMESTAMPTZ NOT NULL,
        quantity NUMERIC(18, 4) NOT NULL,
        entry_price NUMERIC(18, 4) NOT NULL,
        exit_price NUMERIC(18, 4) NOT NULL,
        gross_pnl NUMERIC(18, 4) NOT NULL,
        total_costs NUMERIC(18, 4) NOT NULL,
        net_pnl NUMERIC(18, 4) NOT NULL,
        r_multiple NUMERIC(8, 2) NOT NULL DEFAULT 0,
        sample_split TEXT NOT NULL DEFAULT 'IN_SAMPLE' CHECK (sample_split IN ('IN_SAMPLE', 'OUT_OF_SAMPLE')),
        regime_label TEXT NOT NULL DEFAULT 'SIDEWAYS' CHECK (regime_label IN ('BULL', 'BEAR', 'SIDEWAYS'))
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON backtest_trades(run_id, entry_ts)",
    """
    CREATE TABLE IF NOT EXISTS market_bars_cache (
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE',
        timeframe TEXT NOT NULL,
        bar_ts TIMESTAMPTZ NOT NULL,
        open NUMERIC(18, 4) NOT NULL,
        high NUMERIC(18, 4) NOT NULL,
        low NUMERIC(18, 4) NOT NULL,
        close NUMERIC(18, 4) NOT NULL,
        volume BIGINT NOT NULL DEFAULT 0,
        source TEXT NOT NULL,
        freshness_tier TEXT NOT NULL CHECK (freshness_tier IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
        fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (symbol, exchange, timeframe, bar_ts)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS watchlists (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL,
        name TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (user_id, name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS watchlist_items (
        id UUID PRIMARY KEY,
        watchlist_id UUID NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
        user_id UUID NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE',
        notes TEXT NOT NULL DEFAULT '',
        sort_order INTEGER NOT NULL DEFAULT 0,
        added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (watchlist_id, symbol, exchange)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS price_alerts (
        id UUID PRIMARY KEY,
        user_id UUID NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE',
        condition TEXT NOT NULL CHECK (condition IN ('ABOVE', 'BELOW', 'RSI_BELOW', 'RSI_ABOVE')),
        threshold NUMERIC(18, 4) NOT NULL,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        triggered_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS slippage_bps NUMERIC(8, 2) NOT NULL DEFAULT 5.00",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS max_fill_pct NUMERIC(6, 2) NOT NULL DEFAULT 100.00",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS triggered BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS validity TEXT NOT NULL DEFAULT 'DAY'",
    "ALTER TABLE orders ADD COLUMN IF NOT EXISTS order_mode TEXT NOT NULL DEFAULT 'REGULAR'",
    "ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_order_type_check",
    "ALTER TABLE orders ADD CONSTRAINT orders_order_type_check CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP', 'STOP_LIMIT'))",
    "ALTER TABLE positions ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER",
    "ALTER TABLE positions ADD COLUMN IF NOT EXISTS investment_thesis TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE positions ADD COLUMN IF NOT EXISTS strategy_id UUID REFERENCES strategies(id) ON DELETE SET NULL",
    "ALTER TABLE positions DROP CONSTRAINT IF EXISTS positions_portfolio_id_symbol_segment_key",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_positions_portfolio_sym_exch_seg ON positions(portfolio_id, symbol, exchange, segment)",
    "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER",
    "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS entry_reason TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS exit_reason TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS risk_factors TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE journal_entries ADD COLUMN IF NOT EXISTS market_conditions TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE watchlist_items ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE watchlist_items DROP CONSTRAINT IF EXISTS watchlist_items_watchlist_id_symbol_key",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_items_wl_sym_exch ON watchlist_items(watchlist_id, symbol, exchange)",
    "ALTER TABLE funds_ledger DROP CONSTRAINT IF EXISTS funds_ledger_entry_type_check",
    "ALTER TABLE funds_ledger ADD CONSTRAINT funds_ledger_entry_type_check CHECK (entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE', 'RESET'))",
    """
    CREATE TABLE IF NOT EXISTS audit_logs (
        id UUID PRIMARY KEY,
        user_id UUID,
        event_type TEXT NOT NULL,
        actor_mode TEXT NOT NULL DEFAULT '',
        target_id TEXT,
        ip_address TEXT NOT NULL DEFAULT '',
        metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON audit_logs(created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS signal_snapshots (
        id UUID PRIMARY KEY,
        snapshot_date DATE NOT NULL,
        symbol TEXT NOT NULL,
        exchange TEXT NOT NULL DEFAULT 'NSE',
        mode TEXT NOT NULL CHECK (mode IN ('swing', 'positional')),
        core_status TEXT NOT NULL,
        core_confidence INTEGER NOT NULL,
        final_status TEXT NOT NULL,
        plan_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        regime_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        events_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        institution_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        mention_counts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        context_decision_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        context_veto TEXT,
        flags_json JSONB NOT NULL DEFAULT '[]'::jsonb,
        data_timestamp TEXT NOT NULL DEFAULT '',
        config_hash TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (snapshot_date, symbol, exchange, mode)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_signal_snapshots_symbol ON signal_snapshots(symbol, mode, snapshot_date DESC)",
    "CREATE INDEX IF NOT EXISTS idx_signal_snapshots_date ON signal_snapshots(snapshot_date DESC)",
    """
    CREATE TABLE IF NOT EXISTS signal_universe_snapshots (
        as_of_session DATE PRIMARY KEY,
        payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        generated_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_signal_universe_snapshots_created ON signal_universe_snapshots(created_at DESC)",
    "ALTER TABLE app_meta ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE local_accounts ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE signal_snapshots ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE signal_universe_snapshots ENABLE ROW LEVEL SECURITY",
)


def _sanitize_postgres_url(raw_url: str) -> str:
    """Strip pooler-only query parameters unsupported by libpq/psycopg."""
    cleaned = raw_url.strip()
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    if not parsed.query:
        return cleaned
    kept = [(k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=True) if k.lower() != "pgbouncer"]
    return urlunparse(parsed._replace(query=urlencode(kept)))


class NotFoundError(Exception):
    """Raised when an entity does not exist or does not belong to the authenticated user."""


class ConflictError(Exception):
    """Raised on uniqueness conflicts such as duplicate strategy or watchlist names."""


class DomainValidationError(ValueError):
    """Raised when a domain rule or input constraint fails."""


class InsufficientFundsError(DomainValidationError):
    """Raised when virtual cash balance is insufficient for an order or withdrawal."""


class InsufficientHoldingsError(DomainValidationError):
    """Raised when held quantity is insufficient for a SELL order."""


def _q2(val: Decimal) -> Decimal:
    return val.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(val: Decimal) -> Decimal:
    return val.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _dec(value: Any, places: str = "0.0001") -> Decimal:
    if value is None:
        return Decimal("0").quantize(Decimal(places), rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _opt_dec(value: Any, places: str = "0.0001") -> Optional[Decimal]:
    if value is None:
        return None
    return _dec(value, places=places)


def _dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    raise ValueError(f"Unsupported datetime value: {value!r}")


def _opt_dt(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    return _dt(value)


def _parse_date(value: Any) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return date.fromisoformat(str(value))


def _opt_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    return _parse_date(value)


def _str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(x) for x in value]
    if isinstance(value, tuple):
        return [str(x) for x in value]
    if isinstance(value, str):
        loaded = json.loads(value)
        if isinstance(loaded, list):
            return [str(x) for x in loaded]
    return []


def _json_obj(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str):
        return json.loads(value)
    return default


def _is_valid_uuid(val: Optional[str]) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def _is_integrity_error(exc: Exception) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    if psycopg is not None and isinstance(exc, psycopg.IntegrityError):
        return True
    return False


class TxSession:
    """Dialect-agnostic transaction cursor wrapper for PostgreSQL and SQLite."""

    def __init__(
        self,
        *,
        is_postgres: bool,
        pg_cursor: Any = None,
        sqlite_conn: Optional[sqlite3.Connection] = None,
    ) -> None:
        self.is_postgres = is_postgres
        self._pg_cursor = pg_cursor
        self._sqlite_conn = sqlite_conn

    @property
    def for_update(self) -> str:
        return " FOR UPDATE" if self.is_postgres else ""

    @property
    def arr_cast(self) -> str:
        return "::text[]" if self.is_postgres else ""

    @property
    def uuid_cast(self) -> str:
        return "::uuid" if self.is_postgres else ""

    def dec(self, val: Decimal | int | str, places: str = "0.0001") -> Any:
        q = Decimal(str(val)).quantize(Decimal(places), rounding=ROUND_HALF_UP)
        return q if self.is_postgres else str(q)

    def opt_dec(self, val: Optional[Decimal | int | str], places: str = "0.0001") -> Any:
        if val is None:
            return None
        return self.dec(val, places=places)

    def dt(self, val: datetime) -> Any:
        utc_dt = (
            val.astimezone(timezone.utc)
            if val.tzinfo is not None
            else val.replace(tzinfo=timezone.utc)
        )
        return utc_dt if self.is_postgres else utc_dt.isoformat()

    def opt_dt(self, val: Optional[datetime]) -> Any:
        if val is None:
            return None
        return self.dt(val)

    def d(self, val: date) -> Any:
        return val if self.is_postgres else val.isoformat()

    def opt_d(self, val: Optional[date]) -> Any:
        if val is None:
            return None
        return self.d(val)

    def arr(self, values: Sequence[str]) -> Any:
        items = [str(x) for x in values]
        return items if self.is_postgres else json.dumps(items)

    def jsonb(self, obj: Any) -> Any:
        if self.is_postgres:
            if Jsonb is None:  # pragma: no cover
                return json.dumps(obj)
            return Jsonb(obj)
        return json.dumps(obj)

    def boolean(self, val: bool) -> Any:
        return bool(val) if self.is_postgres else (1 if val else 0)

    def _prepare_sql(self, sql: str) -> str:
        if self.is_postgres:
            return sql
        return sql.replace("%s", "?")

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> Optional[dict[str, Any]]:
        prepared = self._prepare_sql(sql)
        if self.is_postgres:
            self._pg_cursor.execute(prepared, tuple(params))
            row = self._pg_cursor.fetchone()
            return dict(row) if row is not None else None
        assert self._sqlite_conn is not None
        cur = self._sqlite_conn.execute(prepared, tuple(params))
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
        prepared = self._prepare_sql(sql)
        if self.is_postgres:
            self._pg_cursor.execute(prepared, tuple(params))
            return [dict(r) for r in self._pg_cursor.fetchall()]
        assert self._sqlite_conn is not None
        cur = self._sqlite_conn.execute(prepared, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        prepared = self._prepare_sql(sql)
        if self.is_postgres:
            self._pg_cursor.execute(prepared, tuple(params))
            return int(self._pg_cursor.rowcount or 0)
        assert self._sqlite_conn is not None
        cur = self._sqlite_conn.execute(prepared, tuple(params))
        return int(cur.rowcount or 0)

    def executemany(self, sql: str, params_seq: Sequence[Sequence[Any]]) -> None:
        if not params_seq:
            return
        prepared = self._prepare_sql(sql)
        if self.is_postgres:
            self._pg_cursor.executemany(prepared, [tuple(p) for p in params_seq])
            return
        assert self._sqlite_conn is not None
        self._sqlite_conn.executemany(prepared, [tuple(p) for p in params_seq])


class TradingRepository:
    """Unified transactional database repository supporting PostgreSQL and local SQLite."""

    def __init__(
        self,
        *,
        database_url: str = "",
        sqlite_path: str = "./services/quant/data/quantlab_dev.db",
    ) -> None:
        self._database_url = _sanitize_postgres_url(database_url)
        self._sqlite_path = sqlite_path.strip() or ":memory:"
        self._is_postgres = bool(self._database_url)
        self._sqlite_lock = threading.RLock()
        self._sqlite_conn: Optional[sqlite3.Connection] = None
        self._pg_schema_lock = threading.RLock()
        self._pg_schema_ready = False

        if self._is_postgres:
            if psycopg is None:
                raise RuntimeError(
                    "psycopg is required when DATABASE_URL is configured."
                )
        else:
            self._init_sqlite()

    @classmethod
    def from_settings(cls, settings: Settings) -> TradingRepository:
        """Construct repository from application settings with production safety checks."""
        db_url = settings.database_url.strip()
        if db_url:
            return cls(database_url=db_url)
        if settings.allow_local_dev_store and not settings.is_production:
            return cls(sqlite_path=settings.resolved_sqlite_path)
        raise RuntimeError(
            "DATABASE_URL is required unless APP_ENV != 'production' and ALLOW_LOCAL_DEV_STORE=true."
        )

    @property
    def db_mode(self) -> str:
        return "POSTGRES" if self._is_postgres else "LOCAL_SQLITE"

    def _init_sqlite(self) -> None:
        if self._sqlite_path != ":memory:":
            db_file = Path(self._sqlite_path)
            db_file.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(db_file), check_same_thread=False)
            conn.execute("PRAGMA journal_mode = WAL;")
        else:
            conn = sqlite3.connect(":memory:", check_same_thread=False)

        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.executescript(_SQLITE_SCHEMA_SQL)

        def _ensure_sqlite_cols(table: str, col_defs: Sequence[tuple[str, str]]) -> None:
            existing_cols = {
                row["name"]
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            for col_name, col_type in col_defs:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}")

        _ensure_sqlite_cols("profiles", [("preferences_json", "TEXT NOT NULL DEFAULT '{}'")])
        _ensure_sqlite_cols("local_accounts", [("token_version", "INTEGER NOT NULL DEFAULT 0")])
        _ensure_sqlite_cols(
            "orders",
            [
                ("intended_holding_months", "INTEGER"),
                ("slippage_bps", "TEXT NOT NULL DEFAULT '5.00'"),
                ("max_fill_pct", "TEXT NOT NULL DEFAULT '100.00'"),
                ("triggered", "INTEGER NOT NULL DEFAULT 0"),
                ("validity", "TEXT NOT NULL DEFAULT 'DAY'"),
                ("order_mode", "TEXT NOT NULL DEFAULT 'REGULAR'"),
            ],
        )
        _ensure_sqlite_cols(
            "positions",
            [
                ("intended_holding_months", "INTEGER"),
                ("investment_thesis", "TEXT NOT NULL DEFAULT ''"),
                ("strategy_id", "TEXT REFERENCES strategies(id) ON DELETE SET NULL"),
            ],
        )
        _ensure_sqlite_cols(
            "journal_entries",
            [
                ("intended_holding_months", "INTEGER"),
                ("entry_reason", "TEXT NOT NULL DEFAULT ''"),
                ("exit_reason", "TEXT NOT NULL DEFAULT ''"),
                ("risk_factors", "TEXT NOT NULL DEFAULT ''"),
                ("market_conditions", "TEXT NOT NULL DEFAULT ''"),
            ],
        )
        _ensure_sqlite_cols("watchlist_items", [("sort_order", "INTEGER NOT NULL DEFAULT 0")])

        # Migrate legacy positions uniqueness constraint (add exchange) if needed
        pos_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='positions'"
        ).fetchone()
        if pos_sql_row and "UNIQUE (portfolio_id, symbol, segment)" in str(pos_sql_row["sql"]):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(
                """
                CREATE TABLE positions_v2 (
                    id TEXT PRIMARY KEY,
                    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
                    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
                    sector TEXT NOT NULL DEFAULT 'Other',
                    quantity TEXT NOT NULL CHECK (CAST(quantity AS REAL) > 0),
                    avg_entry_price TEXT NOT NULL CHECK (CAST(avg_entry_price AS REAL) > 0),
                    open_buy_fees TEXT NOT NULL DEFAULT '0.0000' CHECK (CAST(open_buy_fees AS REAL) >= 0),
                    planned_sl TEXT,
                    planned_target TEXT,
                    intended_holding_months INTEGER,
                    investment_thesis TEXT NOT NULL DEFAULT '',
                    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
                    opened_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (portfolio_id, symbol, exchange, segment)
                );
                INSERT INTO positions_v2 (
                    id, portfolio_id, user_id, symbol, exchange, segment,
                    sector, quantity, avg_entry_price, open_buy_fees,
                    planned_sl, planned_target, intended_holding_months,
                    investment_thesis, strategy_id, opened_at, updated_at
                )
                SELECT
                    id, portfolio_id, user_id, symbol, exchange, segment,
                    sector, quantity, avg_entry_price, open_buy_fees,
                    planned_sl, planned_target, intended_holding_months,
                    investment_thesis, strategy_id, opened_at, updated_at
                FROM positions;
                DROP TABLE positions;
                ALTER TABLE positions_v2 RENAME TO positions;
                """
            )
            conn.execute("PRAGMA foreign_keys = ON;")

        # Migrate legacy watchlist_items uniqueness constraint (add exchange) if needed
        wl_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='watchlist_items'"
        ).fetchone()
        if wl_sql_row and "UNIQUE (watchlist_id, symbol)" in str(wl_sql_row["sql"]):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(
                """
                CREATE TABLE watchlist_items_v2 (
                    id TEXT PRIMARY KEY,
                    watchlist_id TEXT NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL DEFAULT 'NSE',
                    notes TEXT NOT NULL DEFAULT '',
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    added_at TEXT NOT NULL,
                    UNIQUE (watchlist_id, symbol, exchange)
                );
                INSERT INTO watchlist_items_v2 (
                    id, watchlist_id, user_id, symbol, exchange, notes, sort_order, added_at
                )
                SELECT
                    id, watchlist_id, user_id, symbol, exchange, notes, sort_order, added_at
                FROM watchlist_items;
                DROP TABLE watchlist_items;
                ALTER TABLE watchlist_items_v2 RENAME TO watchlist_items;
                """
            )
            conn.execute("PRAGMA foreign_keys = ON;")

        # Migrate legacy SQLite CHECK constraints if opening a pre-upgrade DB file.
        orders_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='orders'"
        ).fetchone()
        if orders_sql_row and "'STOP_LIMIT'" not in str(orders_sql_row["sql"]):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(
                """
                CREATE TABLE orders_v2 (
                    id TEXT PRIMARY KEY,
                    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    strategy_id TEXT REFERENCES strategies(id) ON DELETE SET NULL,
                    idempotency_key TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
                    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
                    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
                    order_type TEXT NOT NULL CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP', 'STOP_LIMIT')),
                    quantity TEXT NOT NULL CHECK (CAST(quantity AS REAL) > 0),
                    filled_quantity TEXT NOT NULL DEFAULT '0.0000' CHECK (CAST(filled_quantity AS REAL) >= 0 AND CAST(filled_quantity AS REAL) <= CAST(quantity AS REAL)),
                    limit_price TEXT,
                    stop_price TEXT,
                    planned_sl TEXT,
                    planned_target TEXT,
                    intended_holding_months INTEGER,
                    slippage_bps TEXT NOT NULL DEFAULT '5.00',
                    max_fill_pct TEXT NOT NULL DEFAULT '100.00',
                    triggered INTEGER NOT NULL DEFAULT 0,
                    validity TEXT NOT NULL DEFAULT 'DAY',
                    order_mode TEXT NOT NULL DEFAULT 'REGULAR',
                    status TEXT NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'FILLED', 'CANCELLED', 'REJECTED')),
                    rejection_reason TEXT NOT NULL DEFAULT '',
                    data_source TEXT NOT NULL,
                    data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE (portfolio_id, idempotency_key)
                );
                INSERT INTO orders_v2 (
                    id, portfolio_id, user_id, strategy_id, idempotency_key,
                    symbol, exchange, segment, side, order_type,
                    quantity, filled_quantity, limit_price, stop_price,
                    planned_sl, planned_target, intended_holding_months,
                    status, rejection_reason, data_source, data_freshness,
                    created_at, updated_at
                )
                SELECT
                    id, portfolio_id, user_id, strategy_id, idempotency_key,
                    symbol, exchange, segment, side, order_type,
                    quantity, filled_quantity, limit_price, stop_price,
                    planned_sl, planned_target, intended_holding_months,
                    status, rejection_reason, data_source, data_freshness,
                    created_at, updated_at
                FROM orders;
                DROP TABLE orders;
                ALTER TABLE orders_v2 RENAME TO orders;
                CREATE INDEX IF NOT EXISTS idx_orders_portfolio_status ON orders(portfolio_id, status, created_at DESC);
                """
            )
            conn.execute("PRAGMA foreign_keys = ON;")

        ledger_sql_row = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='funds_ledger'"
        ).fetchone()
        if ledger_sql_row and "'RESET'" not in str(ledger_sql_row["sql"]):
            conn.execute("PRAGMA foreign_keys = OFF;")
            conn.executescript(
                """
                CREATE TABLE funds_ledger_v2 (
                    id TEXT PRIMARY KEY,
                    portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
                    user_id TEXT NOT NULL,
                    entry_type TEXT NOT NULL CHECK (
                        entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE', 'RESET')
                    ),
                    amount TEXT NOT NULL,
                    balance_after TEXT NOT NULL CHECK (CAST(balance_after AS REAL) >= 0),
                    reference_id TEXT,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                INSERT INTO funds_ledger_v2 (
                    id, portfolio_id, user_id, entry_type,
                    amount, balance_after, reference_id, note, created_at
                )
                SELECT
                    id, portfolio_id, user_id, entry_type,
                    amount, balance_after, reference_id, note, created_at
                FROM funds_ledger;
                DROP TABLE funds_ledger;
                ALTER TABLE funds_ledger_v2 RENAME TO funds_ledger;
                CREATE INDEX IF NOT EXISTS idx_funds_ledger_portfolio ON funds_ledger(portfolio_id, created_at DESC);
                """
            )
            conn.execute("PRAGMA foreign_keys = ON;")

        conn.commit()
        self._sqlite_conn = conn

    def close(self) -> None:
        """Close local SQLite connection cleanly on shutdown."""
        if self._sqlite_conn is not None:
            with self._sqlite_lock:
                self._sqlite_conn.close()
                self._sqlite_conn = None

    def _require_user_uuid(self, user_id: str) -> None:
        if self._is_postgres and not _is_valid_uuid(user_id):
            raise DomainValidationError("Invalid user identifier format.")

    def _ensure_postgres_schema(self) -> None:
        if not self._is_postgres or self._pg_schema_ready:
            return
        with self._pg_schema_lock:
            if self._pg_schema_ready:
                return
            assert psycopg is not None
            with psycopg.connect(self._database_url) as conn:
                with conn.transaction():
                    conn.execute("SELECT pg_advisory_xact_lock(74829103)")
                    for stmt in _POSTGRES_SCHEMA_STATEMENTS:
                        if "ENABLE ROW LEVEL SECURITY" in stmt:
                            conn.execute(
                                f"DO $$ BEGIN {stmt}; EXCEPTION WHEN OTHERS THEN NULL; END $$;"
                            )
                        else:
                            conn.execute(stmt)
            self._pg_schema_ready = True

    def probe_database(self) -> tuple[bool, float]:
        """Verify active SQLite or PostgreSQL connectivity with measured roundtrip latency."""
        started = time.perf_counter()
        try:
            with self.read() as tx:
                row = tx.fetchone("SELECT 1 AS ok")
                ok = row is not None and int(row.get("ok") or 0) == 1
            return ok, round((time.perf_counter() - started) * 1000.0, 2)
        except Exception:
            return False, round((time.perf_counter() - started) * 1000.0, 2)

    @contextmanager
    def transaction(self) -> Iterator[TxSession]:
        """Run an atomic serialized write transaction (BEGIN ... COMMIT / ROLLBACK)."""
        if self._is_postgres:
            self._ensure_postgres_schema()
            assert psycopg is not None
            with psycopg.connect(self._database_url, row_factory=dict_row) as conn:
                with conn.transaction():
                    with conn.cursor() as cur:
                        yield TxSession(is_postgres=True, pg_cursor=cur)
            return

        assert self._sqlite_conn is not None
        with self._sqlite_lock:
            self._sqlite_conn.execute("BEGIN IMMEDIATE")
            try:
                yield TxSession(is_postgres=False, sqlite_conn=self._sqlite_conn)
                self._sqlite_conn.commit()
            except Exception:
                self._sqlite_conn.rollback()
                raise

    @contextmanager
    def read(self) -> Iterator[TxSession]:
        """Open a consistent read session."""
        if self._is_postgres:
            self._ensure_postgres_schema()
            assert psycopg is not None
            with psycopg.connect(self._database_url, row_factory=dict_row) as conn:
                with conn.cursor() as cur:
                    yield TxSession(is_postgres=True, pg_cursor=cur)
            return

        assert self._sqlite_conn is not None
        with self._sqlite_lock:
            yield TxSession(is_postgres=False, sqlite_conn=self._sqlite_conn)

    # ------------------------------------------------------------------
    # BarCacheStore implementation (market_bars_cache)
    # ------------------------------------------------------------------
    def get_bars(
        self,
        symbol: str,
        exchange: Exchange,
        timeframe: str,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        clean_symbol = symbol.strip().upper()
        exch = Exchange(exchange).value
        tf = timeframe.strip().lower()

        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT bar_ts, open, high, low, close, volume
                FROM market_bars_cache
                WHERE symbol = %s AND exchange = %s AND timeframe = %s
                ORDER BY bar_ts ASC
                """,
                (clean_symbol, exch, tf),
            )

        bars: list[CandleBar] = []
        for row in rows:
            bar_dt = parse_ist_datetime(row["bar_ts"])
            bar_d = bar_dt.date()
            if start_date is not None and bar_d < start_date:
                continue
            if end_date is not None and bar_d > end_date:
                continue
            bars.append(
                CandleBar(
                    ts=bar_dt,
                    open=_dec(row["open"], "0.01"),
                    high=_dec(row["high"], "0.01"),
                    low=_dec(row["low"], "0.01"),
                    close=_dec(row["close"], "0.01"),
                    volume=max(0, int(row["volume"] or 0)),
                )
            )

        bars.sort(key=lambda b: b.ts)
        if limit is not None and limit > 0 and len(bars) > limit:
            bars = bars[-limit:]
        return bars

    def save_bars(
        self,
        symbol: str,
        exchange: Exchange,
        timeframe: str,
        bars: Sequence[CandleBar],
        source: str,
        freshness_tier: FreshnessTier,
    ) -> None:
        if not bars:
            return
        clean_symbol = symbol.strip().upper()
        exch = Exchange(exchange).value
        tf = timeframe.strip().lower()
        tier_val = FreshnessTier(freshness_tier).value
        now_utc = datetime.now(timezone.utc)

        with self.transaction() as tx:
            params_seq = [
                (
                    clean_symbol,
                    exch,
                    tf,
                    tx.dt(bar.ts),
                    tx.dec(bar.open, "0.0001"),
                    tx.dec(bar.high, "0.0001"),
                    tx.dec(bar.low, "0.0001"),
                    tx.dec(bar.close, "0.0001"),
                    max(0, int(bar.volume)),
                    source,
                    tier_val,
                    tx.dt(now_utc),
                )
                for bar in bars
            ]
            tx.executemany(
                """
                INSERT INTO market_bars_cache (
                    symbol, exchange, timeframe, bar_ts,
                    open, high, low, close, volume,
                    source, freshness_tier, fetched_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (symbol, exchange, timeframe, bar_ts) DO UPDATE SET
                    open = EXCLUDED.open,
                    high = EXCLUDED.high,
                    low = EXCLUDED.low,
                    close = EXCLUDED.close,
                    volume = EXCLUDED.volume,
                    source = EXCLUDED.source,
                    freshness_tier = EXCLUDED.freshness_tier,
                    fetched_at = EXCLUDED.fetched_at
                """,
                params_seq,
            )

    # ------------------------------------------------------------------
    # Row mappers
    # ------------------------------------------------------------------
    @staticmethod
    def _map_portfolio(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "user_id": str(row["user_id"]),
            "name": str(row["name"]),
            "market": Exchange(str(row["market"])),
            "currency": str(row["currency"]),
            "initial_capital": _dec(row["initial_capital"], "0.01"),
            "cash_balance": _dec(row["cash_balance"], "0.01"),
            "charge_profile": ChargeProfile(str(row["charge_profile"])),
            "max_trade_risk_pct": _dec(row["max_trade_risk_pct"], "0.01"),
            "daily_loss_limit_pct": _dec(row["daily_loss_limit_pct"], "0.01"),
            "max_sector_exposure_pct": _dec(row["max_sector_exposure_pct"], "0.01"),
            "created_at": _dt(row["created_at"]),
            "updated_at": _dt(row["updated_at"]),
        }

    @staticmethod
    def _map_ledger(row: dict[str, Any]) -> FundsLedgerItem:
        return FundsLedgerItem(
            id=str(row["id"]),
            portfolio_id=str(row["portfolio_id"]),
            entry_type=str(row["entry_type"]),
            amount=_dec(row["amount"], "0.01"),
            balance_after=_dec(row["balance_after"], "0.01"),
            note=str(row.get("note") or ""),
            created_at=_dt(row["created_at"]),
        )

    @staticmethod
    def _map_execution(row: dict[str, Any]) -> ExecutionRecord:
        return ExecutionRecord(
            id=str(row["id"]),
            order_id=str(row["order_id"]),
            symbol=str(row["symbol"]),
            side=OrderSide(str(row["side"])),
            fill_qty=_dec(row["fill_qty"], "0.0001"),
            reference_price=_dec(row["reference_price"], "0.0001"),
            fill_price=_dec(row["fill_price"], "0.0001"),
            slippage_cost=_dec(row["slippage_cost"], "0.01"),
            total_charges=_dec(row["total_charges"], "0.01"),
            realized_gross_pnl=_dec(row["realized_gross_pnl"], "0.01"),
            realized_net_pnl=_dec(row["realized_net_pnl"], "0.01"),
            data_source=str(row["data_source"]),
            data_freshness=FreshnessTier(str(row["data_freshness"])),
            executed_at=_dt(row["executed_at"]),
        )

    @staticmethod
    def _map_order(
        row: dict[str, Any],
        executions: Optional[list[ExecutionRecord]] = None,
    ) -> OrderRecord:
        return OrderRecord(
            id=str(row["id"]),
            portfolio_id=str(row["portfolio_id"]),
            strategy_id=str(row["strategy_id"]) if row.get("strategy_id") is not None else None,
            idempotency_key=str(row["idempotency_key"]),
            symbol=str(row["symbol"]),
            exchange=Exchange(str(row["exchange"])),
            segment=Segment(str(row["segment"])),
            side=OrderSide(str(row["side"])),
            order_type=OrderType(str(row["order_type"])),
            quantity=_dec(row["quantity"], "0.0001"),
            filled_quantity=_dec(row["filled_quantity"], "0.0001"),
            limit_price=_opt_dec(row.get("limit_price"), "0.0001"),
            stop_price=_opt_dec(row.get("stop_price"), "0.0001"),
            planned_sl=_opt_dec(row.get("planned_sl"), "0.0001"),
            planned_target=_opt_dec(row.get("planned_target"), "0.0001"),
            intended_holding_months=(
                int(row["intended_holding_months"])
                if row.get("intended_holding_months") is not None
                else None
            ),
            slippage_bps=_dec(row.get("slippage_bps", "5.00"), "0.01"),
            max_fill_pct=_dec(row.get("max_fill_pct", "100.00"), "0.01"),
            triggered=bool(row.get("triggered", False)),
            validity=str(row.get("validity") or "DAY"),
            order_mode=str(row.get("order_mode") or "REGULAR"),
            status=OrderStatus(str(row["status"])),
            rejection_reason=str(row.get("rejection_reason") or ""),
            data_source=str(row["data_source"]),
            data_freshness=FreshnessTier(str(row["data_freshness"])),
            created_at=_dt(row["created_at"]),
            updated_at=_opt_dt(row.get("updated_at")),
            executions=list(executions) if executions is not None else [],
        )

    @staticmethod
    def _map_position(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "portfolio_id": str(row["portfolio_id"]),
            "user_id": str(row["user_id"]),
            "symbol": str(row["symbol"]),
            "exchange": Exchange(str(row["exchange"])),
            "segment": Segment(str(row["segment"])),
            "sector": str(row["sector"]),
            "quantity": _dec(row["quantity"], "0.0001"),
            "avg_entry_price": _dec(row["avg_entry_price"], "0.0001"),
            "open_buy_fees": _dec(row["open_buy_fees"], "0.01"),
            "planned_sl": _opt_dec(row.get("planned_sl"), "0.0001"),
            "planned_target": _opt_dec(row.get("planned_target"), "0.0001"),
            "intended_holding_months": (
                int(row["intended_holding_months"])
                if row.get("intended_holding_months") is not None
                else None
            ),
            "investment_thesis": str(row.get("investment_thesis") or ""),
            "strategy_id": str(row["strategy_id"]) if row.get("strategy_id") is not None else None,
            "opened_at": _dt(row["opened_at"]),
            "updated_at": _dt(row["updated_at"]),
        }

    @staticmethod
    def _map_strategy(row: dict[str, Any]) -> StrategyRecord:
        return StrategyRecord(
            id=str(row["id"]),
            name=str(row["name"]),
            category=str(row["category"]),
            rules_markdown=str(row.get("rules_markdown") or ""),
            target_rr=_dec(row["target_rr"], "0.01"),
            default_timeframe=str(row.get("default_timeframe") or "1d"),
            updated_at=_dt(row["updated_at"]),
        )

    @staticmethod
    def _map_journal(row: dict[str, Any]) -> JournalEntryRecord:
        return JournalEntryRecord(
            id=str(row["id"]),
            portfolio_id=str(row["portfolio_id"]),
            order_id=str(row["order_id"]) if row.get("order_id") is not None else None,
            strategy_id=str(row["strategy_id"]) if row.get("strategy_id") is not None else None,
            symbol=str(row["symbol"]),
            side=OrderSide(str(row["side"])),
            entry_price=_opt_dec(row.get("entry_price"), "0.0001"),
            exit_price=_opt_dec(row.get("exit_price"), "0.0001"),
            planned_sl=_opt_dec(row.get("planned_sl"), "0.0001"),
            planned_target=_opt_dec(row.get("planned_target"), "0.0001"),
            realized_net_pnl=_opt_dec(row.get("realized_net_pnl"), "0.01"),
            r_multiple=_opt_dec(row.get("r_multiple"), "0.01"),
            intended_holding_months=(
                int(row["intended_holding_months"])
                if row.get("intended_holding_months") is not None
                else None
            ),
            conviction=int(row["conviction"]),
            thesis=str(row.get("thesis") or ""),
            entry_reason=str(row.get("entry_reason") or ""),
            exit_reason=str(row.get("exit_reason") or ""),
            risk_factors=str(row.get("risk_factors") or ""),
            market_conditions=str(row.get("market_conditions") or ""),
            exit_reflection=str(row.get("exit_reflection") or ""),
            emotional_state=EmotionalState(str(row["emotional_state"])),
            mistake_tags=_str_list(row.get("mistake_tags")),
            screenshot_paths=_str_list(row.get("screenshot_paths")),
            created_at=_dt(row["created_at"]),
            updated_at=_dt(row["updated_at"]),
        )

    @staticmethod
    def _map_alert(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": str(row["id"]),
            "user_id": str(row["user_id"]),
            "symbol": str(row["symbol"]),
            "exchange": Exchange(str(row["exchange"])).value,
            "condition": str(row["condition"]),
            "threshold": _dec(row["threshold"], "0.0001"),
            "is_active": bool(row["is_active"]),
            "triggered_at": _opt_dt(row.get("triggered_at")),
            "created_at": _dt(row["created_at"]),
        }

    # ------------------------------------------------------------------
    # Seeding defaults on first user portfolio creation
    # ------------------------------------------------------------------
    def _seed_user_defaults(self, tx: TxSession, user_id: str, now_utc: datetime) -> None:
        """Seed beginner Strategy Playbooks and Nifty 50 Core watchlist (zero fake trades)."""
        for strat in DEFAULT_SEED_STRATEGIES:
            strat_id = str(uuid.uuid4())
            tx.execute(
                """
                INSERT INTO strategies (
                    id, user_id, name, category, rules_markdown,
                    target_rr, default_timeframe, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (user_id, name) DO NOTHING
                """,
                (
                    strat_id,
                    user_id,
                    strat["name"],
                    strat["category"],
                    strat["rules_markdown"],
                    tx.dec(strat["target_rr"], "0.01"),
                    strat["default_timeframe"],
                    tx.dt(now_utc),
                    tx.dt(now_utc),
                ),
            )

        wl_id = str(uuid.uuid4())
        tx.execute(
            """
            INSERT INTO watchlists (id, user_id, name, created_at)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (user_id, name) DO NOTHING
            """,
            (wl_id, user_id, DEFAULT_WATCHLIST_NAME, tx.dt(now_utc)),
        )
        wl_row = tx.fetchone(
            "SELECT id FROM watchlists WHERE user_id = %s AND name = %s",
            (user_id, DEFAULT_WATCHLIST_NAME),
        )
        if wl_row is not None:
            actual_wl_id = str(wl_row["id"])
            for sym in DEFAULT_WATCHLIST_SYMBOLS:
                tx.execute(
                    """
                    INSERT INTO watchlist_items (
                        id, watchlist_id, user_id, symbol, exchange, notes, added_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (watchlist_id, symbol, exchange) DO NOTHING
                    """,
                    (
                        str(uuid.uuid4()),
                        actual_wl_id,
                        user_id,
                        sym,
                        Exchange.NSE.value,
                        "Nifty 50 starter watchlist constituent",
                        tx.dt(now_utc),
                    ),
                )

    # ------------------------------------------------------------------
    # Portfolios & Funds Ledger
    # ------------------------------------------------------------------
    def create_portfolio(
        self, user_id: str, req: PortfolioCreateRequest
    ) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        now_utc = datetime.now(timezone.utc)
        portfolio_id = str(uuid.uuid4())
        ledger_id = str(uuid.uuid4())
        init_cap = _q2(req.initial_capital)

        with self.transaction() as tx:
            existing = tx.fetchone(
                "SELECT COUNT(*) AS cnt FROM portfolios WHERE user_id = %s",
                (user_id,),
            )
            is_first_portfolio = int(existing["cnt"] if existing else 0) == 0

            tx.execute(
                """
                INSERT INTO portfolios (
                    id, user_id, name, market, currency,
                    initial_capital, cash_balance, charge_profile,
                    max_trade_risk_pct, daily_loss_limit_pct, max_sector_exposure_pct,
                    created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, 'INR', %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    portfolio_id,
                    user_id,
                    req.name.strip(),
                    req.market.value,
                    tx.dec(init_cap, "0.0001"),
                    tx.dec(init_cap, "0.0001"),
                    req.charge_profile.value,
                    tx.dec(req.max_trade_risk_pct, "0.01"),
                    tx.dec(req.daily_loss_limit_pct, "0.01"),
                    tx.dec(req.max_sector_exposure_pct, "0.01"),
                    tx.dt(now_utc),
                    tx.dt(now_utc),
                ),
            )

            tx.execute(
                """
                INSERT INTO funds_ledger (
                    id, portfolio_id, user_id, entry_type,
                    amount, balance_after, reference_id, note, created_at
                )
                VALUES (%s, %s, %s, 'INITIAL', %s, %s, NULL, %s, %s)
                """,
                (
                    ledger_id,
                    portfolio_id,
                    user_id,
                    tx.dec(init_cap, "0.0001"),
                    tx.dec(init_cap, "0.0001"),
                    "Initial virtual paper capital",
                    tx.dt(now_utc),
                ),
            )

            if is_first_portfolio:
                self._seed_user_defaults(tx, user_id, now_utc)

            row = tx.fetchone(
                "SELECT * FROM portfolios WHERE id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            assert row is not None
            return self._map_portfolio(row)

    def list_portfolios(self, user_id: str) -> list[dict[str, Any]]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            rows = tx.fetchall(
                "SELECT * FROM portfolios WHERE user_id = %s ORDER BY created_at ASC",
                (user_id,),
            )
            return [self._map_portfolio(r) for r in rows]

    def get_portfolio(self, user_id: str, portfolio_id: str) -> dict[str, Any]:
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        with self.read() as tx:
            row = tx.fetchone(
                "SELECT * FROM portfolios WHERE id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            if row is None:
                raise NotFoundError(f"Portfolio {portfolio_id} not found.")
            return self._map_portfolio(row)

    def tx_compute_open_buy_reserved_cash(
        self,
        tx: TxSession,
        user_id: str,
        portfolio_id: str,
        portfolio_profile: ChargeProfile,
        *,
        exclude_order_id: Optional[str] = None,
    ) -> Decimal:
        """Compute total virtual cash locked by OPEN/PARTIAL resting BUY orders."""
        seg_to_prof = {
            Segment.CNC: ChargeProfile.NSE_CNC,
            Segment.MIS: ChargeProfile.NSE_MIS,
            Segment.RAW: ChargeProfile.RAW,
        }
        open_orders = self.tx_list_open_orders(tx, user_id, portfolio_id, lock=False)
        reserved = ZERO_2DP
        for order in open_orders:
            if exclude_order_id is not None and order.id == exclude_order_id:
                continue
            if order.side != OrderSide.BUY or order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL):
                continue
            rem_qty = _q4(order.quantity - order.filled_quantity)
            if rem_qty <= ZERO_4DP:
                continue
            if order.limit_price is not None:
                ref_price = order.limit_price
            elif order.stop_price is not None:
                ref_price = apply_slippage(order.stop_price, OrderSide.BUY, order.slippage_bps)
            elif order.executions:
                ref_price = order.executions[-1].fill_price
            else:
                continue
            if ref_price <= ZERO_4DP:
                continue
            profile = seg_to_prof.get(order.segment, portfolio_profile)
            est_turnover = _q2(rem_qty * ref_price)
            est_fees = statutory_charges_total(
                calculate_order_charges(
                    est_turnover,
                    OrderSide.BUY,
                    profile,
                    exchange=order.exchange,
                )
                if "exchange" in calculate_order_charges.__code__.co_varnames
                else calculate_order_charges(est_turnover, OrderSide.BUY, profile)
            )
            reserved += _q2(est_turnover + est_fees)
        return _q2(reserved)

    def adjust_funds(
        self,
        user_id: str,
        portfolio_id: str,
        req: FundsAdjustmentRequest,
    ) -> FundsLedgerItem:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        now_utc = datetime.now(timezone.utc)
        amount = _q2(req.amount)

        with self.transaction() as tx:
            row = tx.fetchone(
                f"SELECT * FROM portfolios WHERE id = %s AND user_id = %s{tx.for_update}",
                (portfolio_id, user_id),
            )
            if row is None:
                raise NotFoundError(f"Portfolio {portfolio_id} not found.")

            current_cash = _dec(row["cash_balance"], "0.01")
            if req.entry_type == "DEPOSIT":
                new_cash = _q2(current_cash + amount)
            else:
                portfolio_profile = ChargeProfile(str(row["charge_profile"]))
                reserved_cash = self.tx_compute_open_buy_reserved_cash(
                    tx, user_id, portfolio_id, portfolio_profile
                )
                available_cash = max(ZERO_2DP, _q2(current_cash - reserved_cash))
                if available_cash < amount:
                    raise InsufficientFundsError(
                        f"Insufficient available cash (₹{available_cash:,.2f} free after ₹{reserved_cash:,.2f} reserved for open BUY orders) to withdraw ₹{amount:,.2f}."
                    )
                new_cash = _q2(current_cash - amount)

            tx.execute(
                """
                UPDATE portfolios
                SET cash_balance = %s, updated_at = %s
                WHERE id = %s AND user_id = %s
                """,
                (tx.dec(new_cash, "0.0001"), tx.dt(now_utc), portfolio_id, user_id),
            )

            ledger_id = str(uuid.uuid4())
            note = req.note.strip() or (
                "Virtual cash deposit" if req.entry_type == "DEPOSIT" else "Virtual cash withdrawal"
            )
            tx.execute(
                """
                INSERT INTO funds_ledger (
                    id, portfolio_id, user_id, entry_type,
                    amount, balance_after, reference_id, note, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, NULL, %s, %s)
                """,
                (
                    ledger_id,
                    portfolio_id,
                    user_id,
                    req.entry_type,
                    tx.dec(amount, "0.0001"),
                    tx.dec(new_cash, "0.0001"),
                    note,
                    tx.dt(now_utc),
                ),
            )
            inserted = tx.fetchone(
                "SELECT * FROM funds_ledger WHERE id = %s",
                (ledger_id,),
            )
            assert inserted is not None
            return self._map_ledger(inserted)

    def list_funds_ledger(
        self, user_id: str, portfolio_id: str, limit: int = 200
    ) -> list[FundsLedgerItem]:
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        with self.read() as tx:
            p = tx.fetchone(
                "SELECT id FROM portfolios WHERE id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            if p is None:
                raise NotFoundError(f"Portfolio {portfolio_id} not found.")
            rows = tx.fetchall(
                """
                SELECT * FROM funds_ledger
                WHERE portfolio_id = %s AND user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (portfolio_id, user_id, limit),
            )
            return [self._map_ledger(r) for r in rows]

    def get_latest_reset_at(
        self, user_id: str, portfolio_id: str
    ) -> Optional[datetime]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return None
        with self.read() as tx:
            row = tx.fetchone(
                """
                SELECT created_at FROM funds_ledger
                WHERE portfolio_id = %s AND user_id = %s AND entry_type = 'RESET'
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (portfolio_id, user_id),
            )
            return _dt(row["created_at"]) if row is not None else None

    def get_funds_aggregates(
        self,
        user_id: str,
        portfolio_id: str,
        *,
        since: Optional[datetime] = None,
    ) -> dict[str, Decimal]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return {"deposits": ZERO_2DP, "withdrawals": ZERO_2DP}
        with self.read() as tx:
            if since is not None:
                rows = tx.fetchall(
                    """
                    SELECT entry_type, amount
                    FROM funds_ledger
                    WHERE portfolio_id = %s AND user_id = %s AND created_at > %s
                    """,
                    (portfolio_id, user_id, tx.dt(since)),
                )
            else:
                rows = tx.fetchall(
                    """
                    SELECT entry_type, amount
                    FROM funds_ledger
                    WHERE portfolio_id = %s AND user_id = %s
                    """,
                    (portfolio_id, user_id),
                )
        deposits = ZERO_2DP
        withdrawals = ZERO_2DP
        for row in rows:
            etype = str(row["entry_type"])
            amt = _dec(row["amount"], "0.01")
            if etype == "DEPOSIT":
                deposits += amt
            elif etype == "WITHDRAW":
                withdrawals += amt
        return {
            "deposits": _q2(deposits),
            "withdrawals": _q2(withdrawals),
        }

    # ------------------------------------------------------------------
    # Transactional order & execution primitives
    # ------------------------------------------------------------------
    def tx_lock_portfolio(
        self, tx: TxSession, user_id: str, portfolio_id: str
    ) -> dict[str, Any]:
        if tx.is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        row = tx.fetchone(
            f"SELECT * FROM portfolios WHERE id = %s AND user_id = %s{tx.for_update}",
            (portfolio_id, user_id),
        )
        if row is None:
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        return self._map_portfolio(row)

    def tx_fetch_executions_for_orders(
        self, tx: TxSession, order_ids: Sequence[str]
    ) -> dict[str, list[ExecutionRecord]]:
        if not order_ids:
            return {}
        placeholders = ", ".join(["%s"] * len(order_ids))
        rows = tx.fetchall(
            f"""
            SELECT * FROM executions
            WHERE order_id IN ({placeholders})
            ORDER BY executed_at ASC
            """,
            tuple(order_ids),
        )
        grouped: dict[str, list[ExecutionRecord]] = {}
        for row in rows:
            rec = self._map_execution(row)
            grouped.setdefault(rec.order_id, []).append(rec)
        return grouped

    def tx_get_order_by_idempotency(
        self,
        tx: TxSession,
        user_id: str,
        portfolio_id: str,
        idempotency_key: str,
    ) -> Optional[OrderRecord]:
        if tx.is_postgres and not _is_valid_uuid(portfolio_id):
            return None
        row = tx.fetchone(
            """
            SELECT * FROM orders
            WHERE portfolio_id = %s AND idempotency_key = %s AND user_id = %s
            """,
            (portfolio_id, idempotency_key, user_id),
        )
        if row is None:
            return None
        oid = str(row["id"])
        exec_map = self.tx_fetch_executions_for_orders(tx, [oid])
        return self._map_order(row, exec_map.get(oid, []))

    def tx_get_order(
        self, tx: TxSession, user_id: str, order_id: str, *, lock: bool = False
    ) -> OrderRecord:
        if tx.is_postgres and not _is_valid_uuid(order_id):
            raise NotFoundError(f"Order {order_id} not found.")
        clause = tx.for_update if lock else ""
        row = tx.fetchone(
            f"SELECT * FROM orders WHERE id = %s AND user_id = %s{clause}",
            (order_id, user_id),
        )
        if row is None:
            raise NotFoundError(f"Order {order_id} not found.")
        oid = str(row["id"])
        exec_map = self.tx_fetch_executions_for_orders(tx, [oid])
        return self._map_order(row, exec_map.get(oid, []))

    def tx_list_open_orders(
        self, tx: TxSession, user_id: str, portfolio_id: str, *, lock: bool = False
    ) -> list[OrderRecord]:
        clause = tx.for_update if lock else ""
        rows = tx.fetchall(
            f"""
            SELECT * FROM orders
            WHERE portfolio_id = %s AND user_id = %s AND status IN ('OPEN', 'PARTIAL')
            ORDER BY created_at ASC{clause}
            """,
            (portfolio_id, user_id),
        )
        order_ids = [str(r["id"]) for r in rows]
        exec_map = self.tx_fetch_executions_for_orders(tx, order_ids)
        return [self._map_order(r, exec_map.get(str(r["id"]), [])) for r in rows]

    def tx_get_position(
        self,
        tx: TxSession,
        user_id: str,
        portfolio_id: str,
        symbol: str,
        segment: Segment,
        *,
        exchange: Optional[Exchange] = None,
        lock: bool = False,
    ) -> Optional[dict[str, Any]]:
        clause = tx.for_update if lock else ""
        if exchange is not None:
            row = tx.fetchone(
                f"""
                SELECT * FROM positions
                WHERE portfolio_id = %s AND user_id = %s AND symbol = %s AND exchange = %s AND segment = %s{clause}
                """,
                (portfolio_id, user_id, symbol, exchange.value, segment.value),
            )
        else:
            row = tx.fetchone(
                f"""
                SELECT * FROM positions
                WHERE portfolio_id = %s AND user_id = %s AND symbol = %s AND segment = %s{clause}
                """,
                (portfolio_id, user_id, symbol, segment.value),
            )
        return self._map_position(row) if row is not None else None

    def tx_verify_strategy(
        self, tx: TxSession, user_id: str, strategy_id: str
    ) -> None:
        if tx.is_postgres and not _is_valid_uuid(strategy_id):
            raise DomainValidationError(f"Strategy {strategy_id} not found for user.")
        row = tx.fetchone(
            "SELECT id FROM strategies WHERE id = %s AND user_id = %s",
            (strategy_id, user_id),
        )
        if row is None:
            raise DomainValidationError(f"Strategy {strategy_id} not found for user.")

    def tx_insert_order(
        self,
        tx: TxSession,
        *,
        order_id: str,
        portfolio_id: str,
        user_id: str,
        strategy_id: Optional[str],
        idempotency_key: str,
        symbol: str,
        exchange: Exchange,
        segment: Segment,
        side: OrderSide,
        order_type: OrderType,
        quantity: Decimal,
        filled_quantity: Decimal,
        limit_price: Optional[Decimal],
        stop_price: Optional[Decimal],
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        intended_holding_months: Optional[int] = None,
        slippage_bps: Decimal = Decimal("5.00"),
        max_fill_pct: Decimal = Decimal("100.00"),
        triggered: bool = False,
        validity: str = "DAY",
        order_mode: str = "REGULAR",
        status: OrderStatus,
        rejection_reason: str,
        data_source: str,
        data_freshness: FreshnessTier,
        now_utc: datetime,
    ) -> None:
        tx.execute(
            f"""
            INSERT INTO orders (
                id, portfolio_id, user_id, strategy_id, idempotency_key,
                symbol, exchange, segment, side, order_type,
                quantity, filled_quantity, limit_price, stop_price,
                planned_sl, planned_target, intended_holding_months,
                slippage_bps, max_fill_pct, triggered, validity, order_mode,
                status, rejection_reason, data_source, data_freshness,
                created_at, updated_at
            )
            VALUES (
                %s, %s, %s, %s{tx.uuid_cast}, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s
            )
            """,
            (
                order_id,
                portfolio_id,
                user_id,
                strategy_id,
                idempotency_key,
                symbol,
                exchange.value,
                segment.value,
                side.value,
                order_type.value,
                tx.dec(quantity, "0.0001"),
                tx.dec(filled_quantity, "0.0001"),
                tx.opt_dec(limit_price, "0.0001"),
                tx.opt_dec(stop_price, "0.0001"),
                tx.opt_dec(planned_sl, "0.0001"),
                tx.opt_dec(planned_target, "0.0001"),
                intended_holding_months,
                tx.dec(slippage_bps, "0.01"),
                tx.dec(max_fill_pct, "0.01"),
                tx.boolean(triggered),
                validity,
                order_mode,
                status.value,
                rejection_reason,
                data_source,
                data_freshness.value,
                tx.dt(now_utc),
                tx.dt(now_utc),
            ),
        )

    def tx_update_order_status(
        self,
        tx: TxSession,
        *,
        user_id: str,
        order_id: str,
        filled_quantity: Decimal,
        status: OrderStatus,
        rejection_reason: str,
        now_utc: datetime,
        triggered: Optional[bool] = None,
    ) -> None:
        if triggered is not None:
            tx.execute(
                """
                UPDATE orders
                SET filled_quantity = %s,
                    status = %s,
                    rejection_reason = %s,
                    triggered = %s,
                    updated_at = %s
                WHERE id = %s AND user_id = %s
                """,
                (
                    tx.dec(filled_quantity, "0.0001"),
                    status.value,
                    rejection_reason,
                    tx.boolean(triggered),
                    tx.dt(now_utc),
                    order_id,
                    user_id,
                ),
            )
        else:
            tx.execute(
                """
                UPDATE orders
                SET filled_quantity = %s,
                    status = %s,
                    rejection_reason = %s,
                    updated_at = %s
                WHERE id = %s AND user_id = %s
                """,
                (
                    tx.dec(filled_quantity, "0.0001"),
                    status.value,
                    rejection_reason,
                    tx.dt(now_utc),
                    order_id,
                    user_id,
                ),
            )

    def tx_update_order_fields(
        self,
        tx: TxSession,
        *,
        user_id: str,
        order_id: str,
        quantity: Decimal,
        limit_price: Optional[Decimal],
        stop_price: Optional[Decimal],
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        now_utc: datetime,
    ) -> None:
        tx.execute(
            """
            UPDATE orders
            SET quantity = %s,
                limit_price = %s,
                stop_price = %s,
                planned_sl = %s,
                planned_target = %s,
                updated_at = %s
            WHERE id = %s AND user_id = %s
            """,
            (
                tx.dec(quantity, "0.0001"),
                tx.opt_dec(limit_price, "0.0001"),
                tx.opt_dec(stop_price, "0.0001"),
                tx.opt_dec(planned_sl, "0.0001"),
                tx.opt_dec(planned_target, "0.0001"),
                tx.dt(now_utc),
                order_id,
                user_id,
            ),
        )

    def tx_insert_execution(
        self,
        tx: TxSession,
        *,
        execution_id: str,
        order_id: str,
        portfolio_id: str,
        user_id: str,
        symbol: str,
        side: OrderSide,
        fill_qty: Decimal,
        reference_price: Decimal,
        fill_price: Decimal,
        slippage_cost: Decimal,
        brokerage_fee: Decimal,
        stt_fee: Decimal,
        exchange_fee: Decimal,
        sebi_fee: Decimal,
        stamp_duty: Decimal,
        gst_fee: Decimal,
        total_charges: Decimal,
        realized_gross_pnl: Decimal,
        realized_net_pnl: Decimal,
        data_source: str,
        data_freshness: FreshnessTier,
        executed_at: datetime,
    ) -> None:
        tx.execute(
            """
            INSERT INTO executions (
                id, order_id, portfolio_id, user_id, symbol, side,
                fill_qty, reference_price, fill_price, slippage_cost,
                brokerage_fee, stt_fee, exchange_fee, sebi_fee, stamp_duty, gst_fee,
                total_charges, realized_gross_pnl, realized_net_pnl,
                data_source, data_freshness, executed_at
            )
            VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s
            )
            """,
            (
                execution_id,
                order_id,
                portfolio_id,
                user_id,
                symbol,
                side.value,
                tx.dec(fill_qty, "0.0001"),
                tx.dec(reference_price, "0.0001"),
                tx.dec(fill_price, "0.0001"),
                tx.dec(slippage_cost, "0.0001"),
                tx.dec(brokerage_fee, "0.0001"),
                tx.dec(stt_fee, "0.0001"),
                tx.dec(exchange_fee, "0.0001"),
                tx.dec(sebi_fee, "0.0001"),
                tx.dec(stamp_duty, "0.0001"),
                tx.dec(gst_fee, "0.0001"),
                tx.dec(total_charges, "0.0001"),
                tx.dec(realized_gross_pnl, "0.0001"),
                tx.dec(realized_net_pnl, "0.0001"),
                data_source,
                data_freshness.value,
                tx.dt(executed_at),
            ),
        )

    def tx_insert_position(
        self,
        tx: TxSession,
        *,
        position_id: str,
        portfolio_id: str,
        user_id: str,
        symbol: str,
        exchange: Exchange,
        segment: Segment,
        sector: str,
        quantity: Decimal,
        avg_entry_price: Decimal,
        open_buy_fees: Decimal,
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        intended_holding_months: Optional[int] = None,
        investment_thesis: str = "",
        strategy_id: Optional[str] = None,
        now_utc: datetime,
    ) -> None:
        tx.execute(
            f"""
            INSERT INTO positions (
                id, portfolio_id, user_id, symbol, exchange, segment,
                sector, quantity, avg_entry_price, open_buy_fees,
                planned_sl, planned_target, intended_holding_months,
                investment_thesis, strategy_id, opened_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s{tx.uuid_cast}, %s, %s)
            """,
            (
                position_id,
                portfolio_id,
                user_id,
                symbol,
                exchange.value,
                segment.value,
                sector,
                tx.dec(quantity, "0.0001"),
                tx.dec(avg_entry_price, "0.0001"),
                tx.dec(open_buy_fees, "0.0001"),
                tx.opt_dec(planned_sl, "0.0001"),
                tx.opt_dec(planned_target, "0.0001"),
                intended_holding_months,
                investment_thesis,
                strategy_id,
                tx.dt(now_utc),
                tx.dt(now_utc),
            ),
        )

    def tx_update_position(
        self,
        tx: TxSession,
        *,
        position_id: str,
        user_id: str,
        quantity: Decimal,
        avg_entry_price: Decimal,
        open_buy_fees: Decimal,
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        intended_holding_months: Optional[int] = None,
        investment_thesis: Optional[str] = None,
        strategy_id: Optional[str] = None,
        now_utc: datetime,
    ) -> None:
        set_parts = [
            "quantity = %s",
            "avg_entry_price = %s",
            "open_buy_fees = %s",
            "planned_sl = %s",
            "planned_target = %s",
        ]
        params: list[Any] = [
            tx.dec(quantity, "0.0001"),
            tx.dec(avg_entry_price, "0.0001"),
            tx.dec(open_buy_fees, "0.0001"),
            tx.opt_dec(planned_sl, "0.0001"),
            tx.opt_dec(planned_target, "0.0001"),
        ]
        if intended_holding_months is not None:
            set_parts.append("intended_holding_months = %s")
            params.append(intended_holding_months)
        if investment_thesis is not None and investment_thesis.strip():
            set_parts.append("investment_thesis = %s")
            params.append(investment_thesis.strip())
        if strategy_id is not None:
            set_parts.append(f"strategy_id = %s{tx.uuid_cast}")
            params.append(strategy_id)
        set_parts.append("updated_at = %s")
        params.append(tx.dt(now_utc))
        params.extend([position_id, user_id])
        tx.execute(
            f"""
            UPDATE positions
            SET {", ".join(set_parts)}
            WHERE id = %s AND user_id = %s
            """,
            tuple(params),
        )

    def tx_delete_position(
        self, tx: TxSession, *, position_id: str, user_id: str
    ) -> None:
        tx.execute(
            "DELETE FROM positions WHERE id = %s AND user_id = %s",
            (position_id, user_id),
        )

    def tx_update_portfolio_cash(
        self,
        tx: TxSession,
        *,
        portfolio_id: str,
        user_id: str,
        cash_balance: Decimal,
        now_utc: datetime,
    ) -> None:
        if cash_balance < ZERO_2DP:
            raise InsufficientFundsError("Resulting cash_balance cannot be negative.")
        tx.execute(
            """
            UPDATE portfolios
            SET cash_balance = %s, updated_at = %s
            WHERE id = %s AND user_id = %s
            """,
            (tx.dec(cash_balance, "0.0001"), tx.dt(now_utc), portfolio_id, user_id),
        )

    def tx_insert_ledger_entry(
        self,
        tx: TxSession,
        *,
        ledger_id: str,
        portfolio_id: str,
        user_id: str,
        entry_type: str,
        amount: Decimal,
        balance_after: Decimal,
        reference_id: Optional[str],
        note: str,
        created_at: datetime,
    ) -> None:
        tx.execute(
            f"""
            INSERT INTO funds_ledger (
                id, portfolio_id, user_id, entry_type,
                amount, balance_after, reference_id, note, created_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s{tx.uuid_cast}, %s, %s)
            """,
            (
                ledger_id,
                portfolio_id,
                user_id,
                entry_type,
                tx.dec(amount, "0.0001"),
                tx.dec(balance_after, "0.0001"),
                reference_id,
                note,
                tx.dt(created_at),
            ),
        )

    def tx_insert_journal_entry(
        self,
        tx: TxSession,
        *,
        entry_id: str,
        portfolio_id: str,
        user_id: str,
        order_id: Optional[str],
        strategy_id: Optional[str],
        symbol: str,
        side: OrderSide,
        entry_price: Optional[Decimal],
        exit_price: Optional[Decimal],
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        realized_net_pnl: Optional[Decimal],
        r_multiple: Optional[Decimal],
        intended_holding_months: Optional[int] = None,
        conviction: int,
        thesis: str,
        entry_reason: str = "",
        exit_reason: str = "",
        risk_factors: str = "",
        market_conditions: str = "",
        exit_reflection: str,
        emotional_state: EmotionalState,
        mistake_tags: Sequence[str],
        screenshot_paths: Sequence[str],
        now_utc: datetime,
    ) -> None:
        tx.execute(
            f"""
            INSERT INTO journal_entries (
                id, portfolio_id, user_id, order_id, strategy_id,
                symbol, side, entry_price, exit_price,
                planned_sl, planned_target, realized_net_pnl, r_multiple,
                intended_holding_months, conviction, thesis,
                entry_reason, exit_reason, risk_factors, market_conditions,
                exit_reflection, emotional_state,
                mistake_tags, screenshot_paths, created_at, updated_at
            )
            VALUES (
                %s, %s, %s, %s{tx.uuid_cast}, %s{tx.uuid_cast},
                %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s,
                %s{tx.arr_cast}, %s{tx.arr_cast}, %s, %s
            )
            """,
            (
                entry_id,
                portfolio_id,
                user_id,
                order_id,
                strategy_id,
                symbol,
                side.value,
                tx.opt_dec(entry_price, "0.0001"),
                tx.opt_dec(exit_price, "0.0001"),
                tx.opt_dec(planned_sl, "0.0001"),
                tx.opt_dec(planned_target, "0.0001"),
                tx.opt_dec(realized_net_pnl, "0.0001"),
                tx.opt_dec(r_multiple, "0.01"),
                intended_holding_months,
                conviction,
                thesis,
                entry_reason,
                exit_reason,
                risk_factors,
                market_conditions,
                exit_reflection,
                emotional_state.value,
                tx.arr(mistake_tags),
                tx.arr(screenshot_paths),
                tx.dt(now_utc),
                tx.dt(now_utc),
            ),
        )

    # ------------------------------------------------------------------
    # Read queries for orders, executions, positions
    # ------------------------------------------------------------------
    def get_order_by_idempotency(
        self, user_id: str, portfolio_id: str, idempotency_key: str
    ) -> Optional[OrderRecord]:
        with self.read() as tx:
            return self.tx_get_order_by_idempotency(
                tx, user_id, portfolio_id, idempotency_key
            )

    def get_order(self, user_id: str, order_id: str) -> OrderRecord:
        with self.read() as tx:
            return self.tx_get_order(tx, user_id, order_id, lock=False)

    def list_orders(
        self,
        user_id: str,
        portfolio_id: Optional[str] = None,
        status: Optional[OrderStatus] = None,
    ) -> list[OrderRecord]:
        if self._is_postgres and portfolio_id is not None and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        with self.read() as tx:
            clauses = ["user_id = %s"]
            params: list[Any] = [user_id]
            if portfolio_id is not None:
                p = tx.fetchone(
                    "SELECT id FROM portfolios WHERE id = %s AND user_id = %s",
                    (portfolio_id, user_id),
                )
                if p is None:
                    raise NotFoundError(f"Portfolio {portfolio_id} not found.")
                clauses.append("portfolio_id = %s")
                params.append(portfolio_id)
            if status is not None:
                clauses.append("status = %s")
                params.append(status.value)

            where_sql = " AND ".join(clauses)
            rows = tx.fetchall(
                f"SELECT * FROM orders WHERE {where_sql} ORDER BY created_at DESC",
                tuple(params),
            )
            order_ids = [str(r["id"]) for r in rows]
            exec_map = self.tx_fetch_executions_for_orders(tx, order_ids)
            return [self._map_order(r, exec_map.get(str(r["id"]), [])) for r in rows]

    def list_raw_orders(
        self, user_id: str, portfolio_id: str
    ) -> list[dict[str, Any]]:
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return []
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT * FROM orders
                WHERE portfolio_id = %s AND user_id = %s
                ORDER BY created_at ASC
                """,
                (portfolio_id, user_id),
            )
            return [
                {
                    "id": str(r["id"]),
                    "portfolio_id": str(r["portfolio_id"]),
                    "strategy_id": str(r["strategy_id"]) if r.get("strategy_id") else None,
                    "symbol": str(r["symbol"]),
                    "exchange": str(r["exchange"]),
                    "segment": str(r["segment"]),
                    "side": str(r["side"]),
                    "order_type": str(r["order_type"]),
                    "quantity": _dec(r["quantity"], "0.0001"),
                    "filled_quantity": _dec(r["filled_quantity"], "0.0001"),
                    "planned_sl": _opt_dec(r.get("planned_sl"), "0.0001"),
                    "planned_target": _opt_dec(r.get("planned_target"), "0.0001"),
                    "status": str(r["status"]),
                    "created_at": _dt(r["created_at"]),
                }
                for r in rows
            ]

    def list_executions(
        self, user_id: str, portfolio_id: str
    ) -> list[dict[str, Any]]:
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return []
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT * FROM executions
                WHERE portfolio_id = %s AND user_id = %s
                ORDER BY executed_at ASC
                """,
                (portfolio_id, user_id),
            )
            return [
                {
                    "id": str(r["id"]),
                    "order_id": str(r["order_id"]),
                    "portfolio_id": str(r["portfolio_id"]),
                    "symbol": str(r["symbol"]),
                    "side": OrderSide(str(r["side"])),
                    "fill_qty": _dec(r["fill_qty"], "0.0001"),
                    "reference_price": _dec(r["reference_price"], "0.0001"),
                    "fill_price": _dec(r["fill_price"], "0.0001"),
                    "slippage_cost": _dec(r["slippage_cost"], "0.01"),
                    "total_charges": _dec(r["total_charges"], "0.01"),
                    "realized_gross_pnl": _dec(r["realized_gross_pnl"], "0.01"),
                    "realized_net_pnl": _dec(r["realized_net_pnl"], "0.01"),
                    "data_source": str(r["data_source"]),
                    "data_freshness": FreshnessTier(str(r["data_freshness"])),
                    "executed_at": _dt(r["executed_at"]),
                }
                for r in rows
            ]

    def list_positions(
        self, user_id: str, portfolio_id: str
    ) -> list[dict[str, Any]]:
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return []
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT * FROM positions
                WHERE portfolio_id = %s AND user_id = %s
                ORDER BY symbol ASC, segment ASC
                """,
                (portfolio_id, user_id),
            )
            return [self._map_position(r) for r in rows]

    def update_position_meta(
        self,
        user_id: str,
        portfolio_id: str,
        position_id: str,
        req: PositionUpdateRequest,
    ) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and (not _is_valid_uuid(portfolio_id) or not _is_valid_uuid(position_id)):
            raise NotFoundError("Position not found.")
        now_utc = datetime.now(timezone.utc)
        fields_set = req.model_fields_set
        with self.transaction() as tx:
            pos = tx.fetchone(
                f"SELECT * FROM positions WHERE id = %s AND portfolio_id = %s AND user_id = %s{tx.for_update}",
                (position_id, portfolio_id, user_id),
            )
            if pos is None:
                raise NotFoundError(f"Position {position_id} not found.")
            updates: list[str] = []
            params: list[Any] = []
            if "planned_sl" in fields_set:
                updates.append("planned_sl = %s")
                params.append(tx.opt_dec(req.planned_sl, "0.0001"))
            if "planned_target" in fields_set:
                updates.append("planned_target = %s")
                params.append(tx.opt_dec(req.planned_target, "0.0001"))
            if "intended_holding_months" in fields_set:
                updates.append("intended_holding_months = %s")
                params.append(req.intended_holding_months)
            if "investment_thesis" in fields_set and req.investment_thesis is not None:
                updates.append("investment_thesis = %s")
                params.append(req.investment_thesis.strip())
            if "strategy_id" in fields_set:
                sid = req.strategy_id.strip() if req.strategy_id and req.strategy_id.strip() else None
                if sid is not None:
                    self.tx_verify_strategy(tx, user_id, sid)
                updates.append(f"strategy_id = %s{tx.uuid_cast}")
                params.append(sid)
            if updates:
                updates.append("updated_at = %s")
                params.append(tx.dt(now_utc))
                params.extend([position_id, portfolio_id, user_id])
                tx.execute(
                    f"UPDATE positions SET {', '.join(updates)} WHERE id = %s AND portfolio_id = %s AND user_id = %s",
                    tuple(params),
                )
            updated = tx.fetchone(
                "SELECT * FROM positions WHERE id = %s AND user_id = %s",
                (position_id, user_id),
            )
            assert updated is not None
            return self._map_position(updated)

    # ------------------------------------------------------------------
    # Strategies
    # ------------------------------------------------------------------
    def list_strategies(self, user_id: str) -> list[StrategyRecord]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            rows = tx.fetchall(
                "SELECT * FROM strategies WHERE user_id = %s ORDER BY updated_at DESC",
                (user_id,),
            )
            return [self._map_strategy(r) for r in rows]

    def create_strategy(
        self, user_id: str, req: StrategyCreateRequest
    ) -> StrategyRecord:
        self._require_user_uuid(user_id)
        now_utc = datetime.now(timezone.utc)
        strat_id = str(uuid.uuid4())
        try:
            with self.transaction() as tx:
                tx.execute(
                    """
                    INSERT INTO strategies (
                        id, user_id, name, category, rules_markdown,
                        target_rr, default_timeframe, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        strat_id,
                        user_id,
                        req.name.strip(),
                        req.category,
                        req.rules_markdown,
                        tx.dec(req.target_rr, "0.01"),
                        req.default_timeframe.strip() or "1d",
                        tx.dt(now_utc),
                        tx.dt(now_utc),
                    ),
                )
                row = tx.fetchone(
                    "SELECT * FROM strategies WHERE id = %s", (strat_id,)
                )
                assert row is not None
                return self._map_strategy(row)
        except Exception as exc:
            if _is_integrity_error(exc):
                raise ConflictError(
                    f"Strategy '{req.name.strip()}' already exists."
                ) from exc
            raise

    def update_strategy(
        self, user_id: str, strategy_id: str, req: StrategyUpdateRequest
    ) -> StrategyRecord:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(strategy_id):
            raise NotFoundError(f"Strategy {strategy_id} not found.")
        now_utc = datetime.now(timezone.utc)
        fields_set = req.model_fields_set
        try:
            with self.transaction() as tx:
                row = tx.fetchone(
                    f"SELECT * FROM strategies WHERE id = %s AND user_id = %s{tx.for_update}",
                    (strategy_id, user_id),
                )
                if row is None:
                    raise NotFoundError(f"Strategy {strategy_id} not found.")
                updates: list[str] = []
                params: list[Any] = []
                if "name" in fields_set and req.name is not None:
                    updates.append("name = %s")
                    params.append(req.name.strip())
                if "category" in fields_set and req.category is not None:
                    updates.append("category = %s")
                    params.append(req.category)
                if "rules_markdown" in fields_set and req.rules_markdown is not None:
                    updates.append("rules_markdown = %s")
                    params.append(req.rules_markdown)
                if "target_rr" in fields_set and req.target_rr is not None:
                    updates.append("target_rr = %s")
                    params.append(tx.dec(req.target_rr, "0.01"))
                if "default_timeframe" in fields_set and req.default_timeframe is not None:
                    updates.append("default_timeframe = %s")
                    params.append(req.default_timeframe)
                if updates:
                    updates.append("updated_at = %s")
                    params.append(tx.dt(now_utc))
                    params.extend([strategy_id, user_id])
                    tx.execute(
                        f"UPDATE strategies SET {', '.join(updates)} WHERE id = %s AND user_id = %s",
                        tuple(params),
                    )
                updated = tx.fetchone(
                    "SELECT * FROM strategies WHERE id = %s AND user_id = %s",
                    (strategy_id, user_id),
                )
                assert updated is not None
                return self._map_strategy(updated)
        except Exception as exc:
            if _is_integrity_error(exc):
                raise ConflictError("Strategy name already exists.") from exc
            raise

    def delete_strategy(self, user_id: str, strategy_id: str) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(strategy_id):
            raise NotFoundError(f"Strategy {strategy_id} not found.")
        with self.transaction() as tx:
            deleted = tx.execute(
                "DELETE FROM strategies WHERE id = %s AND user_id = %s",
                (strategy_id, user_id),
            )
            if deleted == 0:
                raise NotFoundError(f"Strategy {strategy_id} not found.")
            return {"deleted": True, "id": strategy_id}

    # ------------------------------------------------------------------
    # Journal Entries
    # ------------------------------------------------------------------
    def list_journal_entries(
        self,
        user_id: str,
        portfolio_id: Optional[str] = None,
        symbol: Optional[str] = None,
        emotional_state: Optional[EmotionalState] = None,
    ) -> list[JournalEntryRecord]:
        if self._is_postgres and portfolio_id is not None and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        with self.read() as tx:
            clauses = ["user_id = %s"]
            params: list[Any] = [user_id]
            if portfolio_id is not None:
                p = tx.fetchone(
                    "SELECT id FROM portfolios WHERE id = %s AND user_id = %s",
                    (portfolio_id, user_id),
                )
                if p is None:
                    raise NotFoundError(f"Portfolio {portfolio_id} not found.")
                clauses.append("portfolio_id = %s")
                params.append(portfolio_id)
            if symbol is not None and symbol.strip():
                clean_sym, _, _ = normalize_symbol(symbol.strip())
                clauses.append("symbol = %s")
                params.append(clean_sym)
            if emotional_state is not None:
                clauses.append("emotional_state = %s")
                params.append(emotional_state.value)

            where_sql = " AND ".join(clauses)
            rows = tx.fetchall(
                f"""
                SELECT * FROM journal_entries
                WHERE {where_sql}
                ORDER BY created_at DESC
                """,
                tuple(params),
            )
            return [self._map_journal(r) for r in rows]

    def create_journal_entry(
        self, user_id: str, req: JournalEntryCreateRequest
    ) -> JournalEntryRecord:
        order_id = req.order_id.strip() if req.order_id and req.order_id.strip() else None
        strategy_id = req.strategy_id.strip() if req.strategy_id and req.strategy_id.strip() else None
        if self._is_postgres and not _is_valid_uuid(req.portfolio_id):
            raise NotFoundError(f"Portfolio {req.portfolio_id} not found.")
        if self._is_postgres and order_id is not None and not _is_valid_uuid(order_id):
            raise DomainValidationError(f"Order {order_id} not found for user.")

        now_utc = datetime.now(timezone.utc)
        entry_id = str(uuid.uuid4())
        clean_symbol, _, _ = normalize_symbol(req.symbol)
        r_multiple: Optional[Decimal] = None
        cleaned_tags = list(dict.fromkeys(t.strip() for t in req.mistake_tags if t.strip()))

        with self.transaction() as tx:
            p = tx.fetchone(
                "SELECT id FROM portfolios WHERE id = %s AND user_id = %s",
                (req.portfolio_id, user_id),
            )
            if p is None:
                raise NotFoundError(f"Portfolio {req.portfolio_id} not found.")

            linked_qty: Optional[Decimal] = None
            if order_id is not None:
                o = tx.fetchone(
                    "SELECT id, portfolio_id, quantity, filled_quantity FROM orders WHERE id = %s AND user_id = %s",
                    (order_id, user_id),
                )
                if o is None:
                    raise DomainValidationError(f"Order {order_id} not found for user.")
                if str(o["portfolio_id"]) != req.portfolio_id:
                    raise DomainValidationError(f"Order {order_id} does not belong to portfolio {req.portfolio_id}.")
                fq = _dec(o["filled_quantity"], "0.0001")
                linked_qty = fq if fq > ZERO_4DP else _dec(o["quantity"], "0.0001")

            if strategy_id is not None:
                self.tx_verify_strategy(tx, user_id, strategy_id)

            if (
                req.realized_net_pnl is not None
                and req.entry_price is not None
                and req.planned_sl is not None
                and linked_qty is not None
                and linked_qty > ZERO_4DP
            ):
                risk_unit = abs(req.entry_price - req.planned_sl)
                if risk_unit > ZERO_4DP:
                    r_multiple = _q2(req.realized_net_pnl / (risk_unit * linked_qty))

            self.tx_insert_journal_entry(
                tx,
                entry_id=entry_id,
                portfolio_id=req.portfolio_id,
                user_id=user_id,
                order_id=order_id,
                strategy_id=strategy_id,
                symbol=clean_symbol,
                side=req.side,
                entry_price=req.entry_price,
                exit_price=req.exit_price,
                planned_sl=req.planned_sl,
                planned_target=req.planned_target,
                realized_net_pnl=req.realized_net_pnl,
                r_multiple=r_multiple,
                intended_holding_months=req.intended_holding_months,
                conviction=req.conviction,
                thesis=req.thesis.strip(),
                entry_reason=req.entry_reason.strip(),
                exit_reason=req.exit_reason.strip(),
                risk_factors=req.risk_factors.strip(),
                market_conditions=req.market_conditions.strip(),
                exit_reflection=req.exit_reflection.strip(),
                emotional_state=req.emotional_state,
                mistake_tags=cleaned_tags,
                screenshot_paths=[s.strip() for s in req.screenshot_paths if s.strip()],
                now_utc=now_utc,
            )
            row = tx.fetchone(
                "SELECT * FROM journal_entries WHERE id = %s", (entry_id,)
            )
            assert row is not None
            return self._map_journal(row)

    def update_journal_entry(
        self, user_id: str, entry_id: str, req: JournalEntryUpdateRequest
    ) -> JournalEntryRecord:
        if self._is_postgres and not _is_valid_uuid(entry_id):
            raise NotFoundError(f"Journal entry {entry_id} not found.")
        now_utc = datetime.now(timezone.utc)
        fields_set = req.model_fields_set

        with self.transaction() as tx:
            existing = tx.fetchone(
                f"SELECT * FROM journal_entries WHERE id = %s AND user_id = %s{tx.for_update}",
                (entry_id, user_id),
            )
            if existing is None:
                raise NotFoundError(f"Journal entry {entry_id} not found.")

            updates: list[str] = []
            params: list[Any] = []

            if "strategy_id" in fields_set:
                sid = req.strategy_id.strip() if req.strategy_id and req.strategy_id.strip() else None
                if sid is not None:
                    self.tx_verify_strategy(tx, user_id, sid)
                updates.append(f"strategy_id = %s{tx.uuid_cast}")
                params.append(sid)

            if "thesis" in fields_set and req.thesis is not None:
                updates.append("thesis = %s")
                params.append(req.thesis.strip())

            if "entry_reason" in fields_set and req.entry_reason is not None:
                updates.append("entry_reason = %s")
                params.append(req.entry_reason.strip())

            if "exit_reason" in fields_set and req.exit_reason is not None:
                updates.append("exit_reason = %s")
                params.append(req.exit_reason.strip())

            if "risk_factors" in fields_set and req.risk_factors is not None:
                updates.append("risk_factors = %s")
                params.append(req.risk_factors.strip())

            if "market_conditions" in fields_set and req.market_conditions is not None:
                updates.append("market_conditions = %s")
                params.append(req.market_conditions.strip())

            if "intended_holding_months" in fields_set:
                updates.append("intended_holding_months = %s")
                params.append(req.intended_holding_months)

            if "planned_sl" in fields_set:
                updates.append("planned_sl = %s")
                params.append(tx.opt_dec(req.planned_sl, "0.0001"))

            if "planned_target" in fields_set:
                updates.append("planned_target = %s")
                params.append(tx.opt_dec(req.planned_target, "0.0001"))

            if "exit_reflection" in fields_set and req.exit_reflection is not None:
                updates.append("exit_reflection = %s")
                params.append(req.exit_reflection.strip())

            if "emotional_state" in fields_set and req.emotional_state is not None:
                updates.append("emotional_state = %s")
                params.append(req.emotional_state.value)

            if "mistake_tags" in fields_set and req.mistake_tags is not None:
                cleaned_tags = list(dict.fromkeys(t.strip() for t in req.mistake_tags if t.strip()))
                updates.append(f"mistake_tags = %s{tx.arr_cast}")
                params.append(tx.arr(cleaned_tags))

            if "conviction" in fields_set and req.conviction is not None:
                updates.append("conviction = %s")
                params.append(int(req.conviction))

            if "screenshot_paths" in fields_set and req.screenshot_paths is not None:
                cleaned_paths = [p.strip() for p in req.screenshot_paths if p.strip()]
                updates.append(f"screenshot_paths = %s{tx.arr_cast}")
                params.append(tx.arr(cleaned_paths))

            updates.append("updated_at = %s")
            params.append(tx.dt(now_utc))
            params.extend([entry_id, user_id])

            set_clause = ", ".join(updates)
            tx.execute(
                f"UPDATE journal_entries SET {set_clause} WHERE id = %s AND user_id = %s",
                tuple(params),
            )
            updated = tx.fetchone(
                "SELECT * FROM journal_entries WHERE id = %s AND user_id = %s",
                (entry_id, user_id),
            )
            assert updated is not None
            return self._map_journal(updated)

    def delete_journal_entry(self, user_id: str, entry_id: str) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(entry_id):
            raise NotFoundError(f"Journal entry {entry_id} not found.")
        with self.transaction() as tx:
            deleted = tx.execute(
                "DELETE FROM journal_entries WHERE id = %s AND user_id = %s",
                (entry_id, user_id),
            )
            if deleted == 0:
                raise NotFoundError(f"Journal entry {entry_id} not found.")
            return {"deleted": True, "id": entry_id}

    # ------------------------------------------------------------------
    # Backtest Runs & Trades
    # ------------------------------------------------------------------
    @staticmethod
    def _serialize_metrics(metrics: BacktestMetricsSummary) -> dict[str, Any]:
        return {
            "total_trades": metrics.total_trades,
            "winning_trades": metrics.winning_trades,
            "losing_trades": metrics.losing_trades,
            "win_rate_pct": str(metrics.win_rate_pct),
            "avg_win": str(metrics.avg_win),
            "avg_loss": str(metrics.avg_loss),
            "profit_factor": str(metrics.profit_factor) if metrics.profit_factor is not None else None,
            "expectancy": str(metrics.expectancy),
            "sharpe_ratio": str(metrics.sharpe_ratio),
            "sortino_ratio": str(metrics.sortino_ratio),
            "max_drawdown_pct": str(metrics.max_drawdown_pct),
            "max_drawdown_inr": str(metrics.max_drawdown_inr),
            "net_return_pct": str(metrics.net_return_pct),
            "final_equity": str(metrics.final_equity),
            "total_costs": str(metrics.total_costs),
        }

    @staticmethod
    def _deserialize_metrics(raw: dict[str, Any]) -> BacktestMetricsSummary:
        return BacktestMetricsSummary(
            total_trades=int(raw.get("total_trades", 0)),
            winning_trades=int(raw.get("winning_trades", 0)),
            losing_trades=int(raw.get("losing_trades", 0)),
            win_rate_pct=_dec(raw.get("win_rate_pct", "0.00"), "0.01"),
            avg_win=_dec(raw.get("avg_win", "0.00"), "0.01"),
            avg_loss=_dec(raw.get("avg_loss", "0.00"), "0.01"),
            profit_factor=_opt_dec(raw.get("profit_factor"), "0.01"),
            expectancy=_dec(raw.get("expectancy", "0.00"), "0.01"),
            sharpe_ratio=_dec(raw.get("sharpe_ratio", "0.0000"), "0.0001"),
            sortino_ratio=_dec(raw.get("sortino_ratio", "0.0000"), "0.0001"),
            max_drawdown_pct=_dec(raw.get("max_drawdown_pct", "0.00"), "0.01"),
            max_drawdown_inr=_dec(raw.get("max_drawdown_inr", "0.00"), "0.01"),
            net_return_pct=_dec(raw.get("net_return_pct", "0.00"), "0.01"),
            final_equity=_dec(raw.get("final_equity", "0.00"), "0.01"),
            total_costs=_dec(raw.get("total_costs", "0.00"), "0.01"),
        )

    def save_backtest_run(
        self,
        user_id: str,
        strategy_id: Optional[str],
        result: BacktestRunResult,
        parameters: dict[str, Any],
    ) -> BacktestRunResult:
        equity_payload = [
            {
                "ts": pt.ts.isoformat(),
                "equity": str(pt.equity),
                "drawdown_pct": str(pt.drawdown_pct),
            }
            for pt in result.equity_curve
        ]
        regime_payload = {
            "regime_breakdown": [
                {
                    "regime": rb.regime,
                    "trades": rb.trades,
                    "win_rate_pct": str(rb.win_rate_pct),
                    "net_pnl": str(rb.net_pnl),
                }
                for rb in result.regime_breakdown
            ],
            "metrics": self._serialize_metrics(result.metrics),
            "in_sample_metrics": self._serialize_metrics(result.in_sample_metrics),
            "out_of_sample_metrics": self._serialize_metrics(result.out_of_sample_metrics),
            "trade_exit_reasons": [t.exit_reason for t in result.trades],
        }

        with self.transaction() as tx:
            if strategy_id is not None:
                self.tx_verify_strategy(tx, user_id, strategy_id)

            tx.execute(
                f"""
                INSERT INTO backtest_runs (
                    id, user_id, strategy_id, run_name, strategy_template,
                    universe_symbols, timeframe, start_date, end_date, in_sample_cutoff,
                    initial_capital, slippage_bps, charge_profile, parameters_json,
                    total_trades, win_rate_pct, profit_factor, expectancy,
                    sharpe_ratio, sortino_ratio, max_drawdown_pct, net_return_pct,
                    final_equity, equity_curve_json, regime_stats_json,
                    universe_caveat, data_source, created_at
                )
                VALUES (
                    %s, %s, %s{tx.uuid_cast}, %s, %s,
                    %s{tx.arr_cast}, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s
                )
                """,
                (
                    result.id,
                    user_id,
                    strategy_id,
                    result.run_name,
                    result.strategy_template,
                    tx.arr(result.symbols),
                    result.timeframe,
                    tx.d(result.start_date),
                    tx.d(result.end_date),
                    tx.opt_d(result.in_sample_cutoff),
                    tx.dec(result.initial_capital, "0.0001"),
                    tx.dec(result.slippage_bps, "0.01"),
                    result.charge_profile.value,
                    tx.jsonb(parameters),
                    result.metrics.total_trades,
                    tx.dec(result.metrics.win_rate_pct, "0.01"),
                    tx.opt_dec(result.metrics.profit_factor, "0.0001"),
                    tx.dec(result.metrics.expectancy, "0.0001"),
                    tx.dec(result.metrics.sharpe_ratio, "0.0001"),
                    tx.dec(result.metrics.sortino_ratio, "0.0001"),
                    tx.dec(result.metrics.max_drawdown_pct, "0.01"),
                    tx.dec(result.metrics.net_return_pct, "0.01"),
                    tx.dec(result.metrics.final_equity, "0.0001"),
                    tx.jsonb(equity_payload),
                    tx.jsonb(regime_payload),
                    result.universe_caveat,
                    result.data_source,
                    tx.dt(result.created_at),
                ),
            )

            trade_rows = [
                (
                    str(uuid.uuid4()),
                    result.id,
                    user_id,
                    t.symbol,
                    t.side,
                    tx.dt(t.entry_ts),
                    tx.dt(t.exit_ts),
                    tx.dec(t.quantity, "0.0001"),
                    tx.dec(t.entry_price, "0.0001"),
                    tx.dec(t.exit_price, "0.0001"),
                    tx.dec(t.gross_pnl, "0.0001"),
                    tx.dec(t.total_costs, "0.0001"),
                    tx.dec(t.net_pnl, "0.0001"),
                    tx.dec(t.r_multiple, "0.01"),
                    t.sample_split,
                    t.regime_label,
                )
                for t in result.trades
            ]
            tx.executemany(
                """
                INSERT INTO backtest_trades (
                    id, run_id, user_id, symbol, side,
                    entry_ts, exit_ts, quantity, entry_price, exit_price,
                    gross_pnl, total_costs, net_pnl, r_multiple,
                    sample_split, regime_label
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s
                )
                """,
                trade_rows,
            )

        return result

    def _map_backtest_run(
        self, row: dict[str, Any], trade_rows: Sequence[dict[str, Any]]
    ) -> BacktestRunResult:
        regime_payload = _json_obj(row.get("regime_stats_json"), {})
        equity_payload = _json_obj(row.get("equity_curve_json"), [])

        if isinstance(regime_payload, dict) and "metrics" in regime_payload:
            metrics = self._deserialize_metrics(regime_payload["metrics"])
            is_metrics = self._deserialize_metrics(
                regime_payload.get("in_sample_metrics", regime_payload["metrics"])
            )
            oos_metrics = self._deserialize_metrics(
                regime_payload.get("out_of_sample_metrics", regime_payload["metrics"])
            )
            raw_breakdown = regime_payload.get("regime_breakdown", [])
            exit_reasons = list(regime_payload.get("trade_exit_reasons", []))
        else:
            metrics = BacktestMetricsSummary(
                total_trades=int(row.get("total_trades", 0)),
                winning_trades=0,
                losing_trades=0,
                win_rate_pct=_dec(row.get("win_rate_pct", "0.00"), "0.01"),
                avg_win=ZERO_2DP,
                avg_loss=ZERO_2DP,
                profit_factor=_opt_dec(row.get("profit_factor"), "0.01"),
                expectancy=_dec(row.get("expectancy", "0.00"), "0.01"),
                sharpe_ratio=_dec(row.get("sharpe_ratio", "0.0000"), "0.0001"),
                sortino_ratio=_dec(row.get("sortino_ratio", "0.0000"), "0.0001"),
                max_drawdown_pct=_dec(row.get("max_drawdown_pct", "0.00"), "0.01"),
                max_drawdown_inr=ZERO_2DP,
                net_return_pct=_dec(row.get("net_return_pct", "0.00"), "0.01"),
                final_equity=_dec(row.get("final_equity", "0.00"), "0.01"),
                total_costs=ZERO_2DP,
            )
            is_metrics = metrics
            oos_metrics = metrics
            raw_breakdown = []
            exit_reasons = []

        regime_breakdown = [
            RegimeBreakdown(
                regime=str(item["regime"]),
                trades=int(item["trades"]),
                win_rate_pct=_dec(item["win_rate_pct"], "0.01"),
                net_pnl=_dec(item["net_pnl"], "0.01"),
            )
            for item in raw_breakdown
        ]

        equity_curve = [
            EquityPoint(
                ts=_dt(pt["ts"]),
                equity=_dec(pt["equity"], "0.01"),
                drawdown_pct=_dec(pt["drawdown_pct"], "0.01"),
            )
            for pt in equity_payload
        ]

        trades = [
            BacktestTradeRecord(
                symbol=str(tr["symbol"]),
                side=str(tr["side"]),
                entry_ts=_dt(tr["entry_ts"]),
                exit_ts=_dt(tr["exit_ts"]),
                quantity=_dec(tr["quantity"], "0.0001"),
                entry_price=_dec(tr["entry_price"], "0.0001"),
                exit_price=_dec(tr["exit_price"], "0.0001"),
                gross_pnl=_dec(tr["gross_pnl"], "0.01"),
                total_costs=_dec(tr["total_costs"], "0.01"),
                net_pnl=_dec(tr["net_pnl"], "0.01"),
                r_multiple=_dec(tr["r_multiple"], "0.01"),
                sample_split=str(tr["sample_split"]),
                regime_label=str(tr["regime_label"]),
                exit_reason=(
                    str(exit_reasons[idx])
                    if idx < len(exit_reasons)
                    else "SIGNAL_EXIT"
                ),
            )
            for idx, tr in enumerate(trade_rows)
        ]

        return BacktestRunResult(
            id=str(row["id"]),
            run_name=str(row["run_name"]),
            strategy_template=str(row["strategy_template"]),
            symbols=_str_list(row["universe_symbols"]),
            timeframe=str(row["timeframe"]),
            start_date=_parse_date(row["start_date"]),
            end_date=_parse_date(row["end_date"]),
            in_sample_cutoff=_opt_date(row.get("in_sample_cutoff")),
            initial_capital=_dec(row["initial_capital"], "0.01"),
            slippage_bps=_dec(row["slippage_bps"], "0.01"),
            charge_profile=ChargeProfile(str(row["charge_profile"])),
            metrics=metrics,
            in_sample_metrics=is_metrics,
            out_of_sample_metrics=oos_metrics,
            regime_breakdown=regime_breakdown,
            equity_curve=equity_curve,
            trades=trades,
            universe_caveat=str(row.get("universe_caveat") or ""),
            data_source=str(row["data_source"]),
            created_at=_dt(row["created_at"]),
        )

    def list_backtest_runs(self, user_id: str) -> list[BacktestRunResult]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            run_rows = tx.fetchall(
                "SELECT * FROM backtest_runs WHERE user_id = %s ORDER BY created_at DESC",
                (user_id,),
            )
            if not run_rows:
                return []
            run_ids = [str(r["id"]) for r in run_rows]
            placeholders = ", ".join(["%s"] * len(run_ids))
            trade_rows = tx.fetchall(
                f"""
                SELECT * FROM backtest_trades
                WHERE run_id IN ({placeholders}) AND user_id = %s
                ORDER BY entry_ts ASC
                """,
                (*run_ids, user_id),
            )
            trades_by_run: dict[str, list[dict[str, Any]]] = {}
            for tr in trade_rows:
                trades_by_run.setdefault(str(tr["run_id"]), []).append(tr)
            return [
                self._map_backtest_run(r, trades_by_run.get(str(r["id"]), []))
                for r in run_rows
            ]

    def get_backtest_run(self, user_id: str, run_id: str) -> BacktestRunResult:
        if self._is_postgres and not _is_valid_uuid(run_id):
            raise NotFoundError(f"Backtest run {run_id} not found.")
        with self.read() as tx:
            row = tx.fetchone(
                "SELECT * FROM backtest_runs WHERE id = %s AND user_id = %s",
                (run_id, user_id),
            )
            if row is None:
                raise NotFoundError(f"Backtest run {run_id} not found.")
            trade_rows = tx.fetchall(
                """
                SELECT * FROM backtest_trades
                WHERE run_id = %s AND user_id = %s
                ORDER BY entry_ts ASC
                """,
                (run_id, user_id),
            )
            return self._map_backtest_run(row, trade_rows)

    def delete_backtest_run(self, user_id: str, run_id: str) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(run_id):
            raise NotFoundError(f"Backtest run {run_id} not found.")
        with self.transaction() as tx:
            deleted = tx.execute(
                "DELETE FROM backtest_runs WHERE id = %s AND user_id = %s",
                (run_id, user_id),
            )
            if deleted == 0:
                raise NotFoundError(f"Backtest run {run_id} not found.")
            return {"deleted": True, "id": run_id}

    # ------------------------------------------------------------------
    # Watchlists & Price Alerts
    # ------------------------------------------------------------------
    def list_watchlists(self, user_id: str) -> list[dict[str, Any]]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            wl_rows = tx.fetchall(
                "SELECT * FROM watchlists WHERE user_id = %s ORDER BY created_at ASC",
                (user_id,),
            )
            if not wl_rows:
                return []
            wl_ids = [str(r["id"]) for r in wl_rows]
            placeholders = ", ".join(["%s"] * len(wl_ids))
            item_rows = tx.fetchall(
                f"""
                SELECT * FROM watchlist_items
                WHERE watchlist_id IN ({placeholders}) AND user_id = %s
                ORDER BY sort_order ASC, added_at ASC
                """,
                (*wl_ids, user_id),
            )
            items_by_wl: dict[str, list[dict[str, Any]]] = {}
            for it in item_rows:
                wid = str(it["watchlist_id"])
                items_by_wl.setdefault(wid, []).append(
                    {
                        "id": str(it["id"]),
                        "watchlist_id": wid,
                        "symbol": str(it["symbol"]),
                        "exchange": str(it["exchange"]),
                        "notes": str(it.get("notes") or ""),
                        "sort_order": int(it.get("sort_order") or 0),
                        "added_at": _dt(it["added_at"]),
                    }
                )
            return [
                {
                    "id": str(w["id"]),
                    "name": str(w["name"]),
                    "created_at": _dt(w["created_at"]),
                    "items": items_by_wl.get(str(w["id"]), []),
                }
                for w in wl_rows
            ]

    def create_watchlist(
        self, user_id: str, req: WatchlistCreateRequest
    ) -> dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        wl_id = str(uuid.uuid4())
        try:
            with self.transaction() as tx:
                tx.execute(
                    """
                    INSERT INTO watchlists (id, user_id, name, created_at)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (wl_id, user_id, req.name.strip(), tx.dt(now_utc)),
                )
                row = tx.fetchone("SELECT * FROM watchlists WHERE id = %s", (wl_id,))
                assert row is not None
                return {
                    "id": str(row["id"]),
                    "name": str(row["name"]),
                    "created_at": _dt(row["created_at"]),
                    "items": [],
                }
        except Exception as exc:
            if _is_integrity_error(exc):
                raise ConflictError(
                    f"Watchlist '{req.name.strip()}' already exists."
                ) from exc
            raise

    def rename_watchlist(
        self, user_id: str, watchlist_id: str, req: WatchlistUpdateRequest
    ) -> dict[str, Any]:
        if self._is_postgres and not _is_valid_uuid(watchlist_id):
            raise NotFoundError(f"Watchlist {watchlist_id} not found.")
        clean_name = req.name.strip()
        try:
            with self.transaction() as tx:
                wl = tx.fetchone(
                    "SELECT * FROM watchlists WHERE id = %s AND user_id = %s",
                    (watchlist_id, user_id),
                )
                if wl is None:
                    raise NotFoundError(f"Watchlist {watchlist_id} not found.")
                tx.execute(
                    "UPDATE watchlists SET name = %s WHERE id = %s AND user_id = %s",
                    (clean_name, watchlist_id, user_id),
                )
        except Exception as exc:
            if _is_integrity_error(exc):
                raise ConflictError(
                    f"Watchlist '{clean_name}' already exists."
                ) from exc
            raise
        for wl in self.list_watchlists(user_id):
            if wl["id"] == watchlist_id:
                return wl
        raise NotFoundError(f"Watchlist {watchlist_id} not found.")

    def delete_watchlist(self, user_id: str, watchlist_id: str) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(watchlist_id):
            raise NotFoundError(f"Watchlist {watchlist_id} not found.")
        with self.transaction() as tx:
            deleted = tx.execute(
                "DELETE FROM watchlists WHERE id = %s AND user_id = %s",
                (watchlist_id, user_id),
            )
            if deleted == 0:
                raise NotFoundError(f"Watchlist {watchlist_id} not found.")
            return {"deleted": True, "id": watchlist_id}

    def reorder_watchlist_items(
        self, user_id: str, watchlist_id: str, req: WatchlistReorderRequest
    ) -> dict[str, Any]:
        if self._is_postgres and not _is_valid_uuid(watchlist_id):
            raise NotFoundError(f"Watchlist {watchlist_id} not found.")
        normalized_order: list[str] = []
        seen: set[str] = set()
        for raw in req.symbols:
            sym, _, _ = normalize_symbol(raw)
            if sym not in seen:
                seen.add(sym)
                normalized_order.append(sym)
        with self.transaction() as tx:
            wl = tx.fetchone(
                "SELECT id FROM watchlists WHERE id = %s AND user_id = %s",
                (watchlist_id, user_id),
            )
            if wl is None:
                raise NotFoundError(f"Watchlist {watchlist_id} not found.")
            rows = tx.fetchall(
                """
                SELECT id, symbol FROM watchlist_items
                WHERE watchlist_id = %s AND user_id = %s
                ORDER BY sort_order ASC, added_at ASC
                """,
                (watchlist_id, user_id),
            )
            existing_symbols = [str(r["symbol"]) for r in rows]
            ordered = [s for s in normalized_order if s in set(existing_symbols)]
            for s in existing_symbols:
                if s not in ordered:
                    ordered.append(s)
            for idx, sym in enumerate(ordered):
                tx.execute(
                    """
                    UPDATE watchlist_items
                    SET sort_order = %s
                    WHERE watchlist_id = %s AND user_id = %s AND symbol = %s
                    """,
                    (idx, watchlist_id, user_id, sym),
                )
        for wl in self.list_watchlists(user_id):
            if wl["id"] == watchlist_id:
                return wl
        raise NotFoundError(f"Watchlist {watchlist_id} not found.")

    def add_watchlist_item(
        self, user_id: str, watchlist_id: str, req: WatchlistAddItemRequest
    ) -> dict[str, Any]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(watchlist_id):
            raise NotFoundError(f"Watchlist {watchlist_id} not found.")
        now_utc = datetime.now(timezone.utc)
        clean_symbol, _, _ = normalize_symbol(req.symbol, req.exchange)
        eff_exch = resolve_exchange(req.symbol, req.exchange)
        item_id = str(uuid.uuid4())

        with self.transaction() as tx:
            wl = tx.fetchone(
                "SELECT id FROM watchlists WHERE id = %s AND user_id = %s",
                (watchlist_id, user_id),
            )
            if wl is None:
                raise NotFoundError(f"Watchlist {watchlist_id} not found.")

            max_row = tx.fetchone(
                "SELECT COALESCE(MAX(sort_order), -1) AS max_order FROM watchlist_items WHERE watchlist_id = %s AND user_id = %s",
                (watchlist_id, user_id),
            )
            next_order = int((max_row or {}).get("max_order", -1)) + 1

            tx.execute(
                """
                INSERT INTO watchlist_items (
                    id, watchlist_id, user_id, symbol, exchange, notes, sort_order, added_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (watchlist_id, symbol, exchange) DO UPDATE SET
                    notes = EXCLUDED.notes
                """,
                (
                    item_id,
                    watchlist_id,
                    user_id,
                    clean_symbol,
                    eff_exch.value,
                    req.notes.strip(),
                    next_order,
                    tx.dt(now_utc),
                ),
            )
            row = tx.fetchone(
                """
                SELECT * FROM watchlist_items
                WHERE watchlist_id = %s AND symbol = %s AND exchange = %s AND user_id = %s
                """,
                (watchlist_id, clean_symbol, eff_exch.value, user_id),
            )
            assert row is not None
            return {
                "id": str(row["id"]),
                "watchlist_id": str(row["watchlist_id"]),
                "symbol": str(row["symbol"]),
                "exchange": str(row["exchange"]),
                "notes": str(row.get("notes") or ""),
                "sort_order": int(row.get("sort_order") or 0),
                "added_at": _dt(row["added_at"]),
            }

    def remove_watchlist_item(
        self,
        user_id: str,
        watchlist_id: str,
        *,
        symbol: Optional[str] = None,
        item_id: Optional[str] = None,
    ) -> dict[str, Any]:
        if self._is_postgres and not _is_valid_uuid(watchlist_id):
            raise NotFoundError(f"Watchlist {watchlist_id} not found.")
        if self._is_postgres and item_id is not None and not _is_valid_uuid(item_id):
            raise NotFoundError("Watchlist item not found.")
        if not symbol and not item_id:
            raise DomainValidationError("Either symbol or item_id is required to remove a watchlist item.")

        with self.transaction() as tx:
            wl = tx.fetchone(
                "SELECT id FROM watchlists WHERE id = %s AND user_id = %s",
                (watchlist_id, user_id),
            )
            if wl is None:
                raise NotFoundError(f"Watchlist {watchlist_id} not found.")

            if item_id:
                deleted = tx.execute(
                    """
                    DELETE FROM watchlist_items
                    WHERE id = %s AND watchlist_id = %s AND user_id = %s
                    """,
                    (item_id, watchlist_id, user_id),
                )
            else:
                assert symbol is not None
                clean_symbol, _, _ = normalize_symbol(symbol)
                deleted = tx.execute(
                    """
                    DELETE FROM watchlist_items
                    WHERE watchlist_id = %s AND symbol = %s AND user_id = %s
                    """,
                    (watchlist_id, clean_symbol, user_id),
                )

            if deleted == 0:
                raise NotFoundError("Watchlist item not found.")

            return {
                "deleted": True,
                "watchlist_id": watchlist_id,
                "symbol": symbol,
                "item_id": item_id,
            }

    def list_alerts(
        self, user_id: str, *, active_only: bool = False
    ) -> list[dict[str, Any]]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            if active_only:
                rows = tx.fetchall(
                    """
                    SELECT * FROM price_alerts
                    WHERE user_id = %s AND is_active = %s
                    ORDER BY created_at DESC
                    """,
                    (user_id, tx.boolean(True)),
                )
            else:
                rows = tx.fetchall(
                    "SELECT * FROM price_alerts WHERE user_id = %s ORDER BY created_at DESC",
                    (user_id,),
                )
            return [self._map_alert(r) for r in rows]

    def create_alert(
        self, user_id: str, req: AlertCreateRequest
    ) -> dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        alert_id = str(uuid.uuid4())
        clean_symbol, _, _ = normalize_symbol(req.symbol, req.exchange)
        eff_exch = resolve_exchange(req.symbol, req.exchange)

        with self.transaction() as tx:
            tx.execute(
                """
                INSERT INTO price_alerts (
                    id, user_id, symbol, exchange, condition,
                    threshold, is_active, triggered_at, created_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, NULL, %s)
                """,
                (
                    alert_id,
                    user_id,
                    clean_symbol,
                    eff_exch.value,
                    req.condition,
                    tx.dec(req.threshold, "0.0001"),
                    tx.boolean(True),
                    tx.dt(now_utc),
                ),
            )
            row = tx.fetchone(
                "SELECT * FROM price_alerts WHERE id = %s", (alert_id,)
            )
            assert row is not None
            return self._map_alert(row)

    def delete_alert(self, user_id: str, alert_id: str) -> dict[str, Any]:
        if self._is_postgres and not _is_valid_uuid(alert_id):
            raise NotFoundError(f"Alert {alert_id} not found.")
        with self.transaction() as tx:
            deleted = tx.execute(
                "DELETE FROM price_alerts WHERE id = %s AND user_id = %s",
                (alert_id, user_id),
            )
            if deleted == 0:
                raise NotFoundError(f"Alert {alert_id} not found.")
            return {"deleted": True, "id": alert_id}

    def mark_alerts_triggered(
        self, user_id: str, alert_ids: Sequence[str], triggered_at: datetime
    ) -> list[dict[str, Any]]:
        if not alert_ids:
            return []
        with self.transaction() as tx:
            placeholders = ", ".join(["%s"] * len(alert_ids))
            tx.execute(
                f"""
                UPDATE price_alerts
                SET is_active = %s, triggered_at = %s
                WHERE user_id = %s AND id IN ({placeholders})
                """,
                (tx.boolean(False), tx.dt(triggered_at), user_id, *alert_ids),
            )
            rows = tx.fetchall(
                f"""
                SELECT * FROM price_alerts
                WHERE user_id = %s AND id IN ({placeholders})
                ORDER BY triggered_at DESC
                """,
                (user_id, *alert_ids),
            )
            return [self._map_alert(r) for r in rows]

    # ------------------------------------------------------------------
    # Multi-User Accounts & Per-User Saved Workspace Settings
    # ------------------------------------------------------------------
    @staticmethod
    def _build_preferences(row: dict[str, Any]) -> UserPreferences:
        raw_prefs = _json_obj(row.get("preferences_json"), {})
        if not isinstance(raw_prefs, dict):
            raw_prefs = {}
        merged = {
            "beginner_explain_mode": bool(row.get("beginner_explain_mode", True)),
            "preferred_market": str(row.get("preferred_market") or "NSE"),
            **raw_prefs,
        }
        return UserPreferences(**merged)

    def get_or_create_auth_secret(self) -> str:
        """Read or lazily initialize a persistent HMAC signing secret in app_meta."""
        with self.read() as tx:
            row = tx.fetchone("SELECT value FROM app_meta WHERE key = %s", ("local_auth_secret",))
            if row is not None and len(str(row["value"])) >= 32:
                return str(row["value"])

        generated = secrets.token_hex(32)
        with self.transaction() as tx:
            tx.execute(
                """
                INSERT INTO app_meta (key, value, updated_at)
                VALUES (%s, %s, %s)
                ON CONFLICT (key) DO NOTHING
                """,
                ("local_auth_secret", generated, tx.dt(datetime.now(timezone.utc))),
            )
            row = tx.fetchone("SELECT value FROM app_meta WHERE key = %s", ("local_auth_secret",))
            return str(row["value"]) if row is not None else generated

    def _get_local_account_row(
        self, tx: TxSession, user_id: str
    ) -> Optional[dict[str, Any]]:
        if not _is_valid_uuid(user_id) and self._is_postgres:
            return None
        return tx.fetchone(
            "SELECT id, username, email, display_name, token_version, created_at FROM local_accounts WHERE id = %s",
            (user_id,),
        )

    def get_local_account_credentials(self, user_id: str) -> Optional[dict[str, Any]]:
        if self._is_postgres and not _is_valid_uuid(user_id):
            return None
        with self.read() as tx:
            return tx.fetchone(
                "SELECT id, username, email, display_name, password_hash, token_version FROM local_accounts WHERE id = %s",
                (user_id,),
            )

    def find_local_account_by_identifier(self, identifier: str) -> Optional[dict[str, Any]]:
        clean_id = identifier.strip()
        with self.read() as tx:
            return tx.fetchone(
                """
                SELECT id, username, email, display_name, password_hash, token_version
                FROM local_accounts
                WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s)
                """,
                (clean_id, clean_id),
            )

    def update_local_password(self, user_id: str, new_password: str) -> int:
        self._require_user_uuid(user_id)
        now_utc = datetime.now(timezone.utc)
        pwd_hash = hash_password(new_password)
        with self.transaction() as tx:
            row = tx.fetchone(
                f"SELECT id, token_version FROM local_accounts WHERE id = %s{tx.for_update}",
                (user_id,),
            )
            if row is None:
                raise NotFoundError("Account not found.")
            next_ver = int(row.get("token_version") or 0) + 1
            tx.execute(
                """
                UPDATE local_accounts
                SET password_hash = %s, token_version = %s, updated_at = %s
                WHERE id = %s
                """,
                (pwd_hash, next_ver, tx.dt(now_utc), user_id),
            )
            return next_ver

    def get_profile_settings(
        self,
        user_id: str,
        *,
        default_email: Optional[str] = None,
        default_username: Optional[str] = None,
        auth_mode: str = "LOCAL_DEV",
    ) -> UserProfileSettingsResponse:
        self._require_user_uuid(user_id)
        now_utc = datetime.now(timezone.utc)
        with self.transaction() as tx:
            row = tx.fetchone("SELECT * FROM profiles WHERE id = %s", (user_id,))
            acct = self._get_local_account_row(tx, user_id)

            if row is None:
                default_name = (
                    (acct["display_name"] if acct else None)
                    or default_username
                    or (default_email.split("@")[0] if default_email and "@" in default_email else None)
                    or "Trader"
                )
                default_prefs = UserPreferences()
                tx.execute(
                    """
                    INSERT INTO profiles (
                        id, display_name, preferred_market, beginner_explain_mode,
                        preferences_json, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        user_id,
                        default_name,
                        default_prefs.preferred_market,
                        tx.boolean(default_prefs.beginner_explain_mode),
                        tx.jsonb(default_prefs.model_dump(mode="json")),
                        tx.dt(now_utc),
                        tx.dt(now_utc),
                    ),
                )
                row = tx.fetchone("SELECT * FROM profiles WHERE id = %s", (user_id,))

            assert row is not None
            prefs = self._build_preferences(row)
            return UserProfileSettingsResponse(
                user_id=str(row["id"]),
                username=str(acct["username"]) if acct else default_username,
                email=str(acct["email"]) if (acct and acct.get("email")) else default_email,
                display_name=str(row.get("display_name") or "Trader"),
                auth_mode=auth_mode,
                preferences=prefs,
                created_at=_dt(row["created_at"]) if row.get("created_at") else None,
                updated_at=_dt(row["updated_at"]),
            )

    def update_profile_settings(
        self,
        user_id: str,
        req: UserProfileSettingsUpdateRequest,
        *,
        default_email: Optional[str] = None,
        default_username: Optional[str] = None,
        auth_mode: str = "LOCAL_DEV",
    ) -> UserProfileSettingsResponse:
        self._require_user_uuid(user_id)
        now_utc = datetime.now(timezone.utc)

        with self.transaction() as tx:
            row = tx.fetchone(f"SELECT * FROM profiles WHERE id = %s{tx.for_update}", (user_id,))
            acct = self._get_local_account_row(tx, user_id)
            if row is None:
                default_name = (
                    (acct["display_name"] if acct else None)
                    or default_username
                    or (default_email.split("@")[0] if default_email and "@" in default_email else None)
                    or "Trader"
                )
                default_prefs = UserPreferences()
                tx.execute(
                    """
                    INSERT INTO profiles (
                        id, display_name, preferred_market, beginner_explain_mode,
                        preferences_json, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (
                        user_id,
                        default_name,
                        default_prefs.preferred_market,
                        tx.boolean(default_prefs.beginner_explain_mode),
                        tx.jsonb(default_prefs.model_dump(mode="json")),
                        tx.dt(now_utc),
                        tx.dt(now_utc),
                    ),
                )
                row = tx.fetchone(f"SELECT * FROM profiles WHERE id = %s{tx.for_update}", (user_id,))

            assert row is not None
            current_prefs = self._build_preferences(row)
            current_display = str(row.get("display_name") or "Trader")
            next_display = req.display_name.strip() if req.display_name is not None else current_display
            next_prefs = req.preferences if req.preferences is not None else current_prefs

            tx.execute(
                """
                UPDATE profiles
                SET display_name = %s,
                    preferred_market = %s,
                    beginner_explain_mode = %s,
                    preferences_json = %s,
                    updated_at = %s
                WHERE id = %s
                """,
                (
                    next_display,
                    next_prefs.preferred_market,
                    tx.boolean(next_prefs.beginner_explain_mode),
                    tx.jsonb(next_prefs.model_dump(mode="json")),
                    tx.dt(now_utc),
                    user_id,
                ),
            )
            tx.execute(
                "UPDATE local_accounts SET display_name = %s, updated_at = %s WHERE id = %s",
                (next_display, tx.dt(now_utc), user_id),
            )
            updated_row = tx.fetchone("SELECT * FROM profiles WHERE id = %s", (user_id,))
            assert updated_row is not None
            return UserProfileSettingsResponse(
                user_id=str(updated_row["id"]),
                username=str(acct["username"]) if acct else default_username,
                email=str(acct["email"]) if (acct and acct.get("email")) else default_email,
                display_name=str(updated_row.get("display_name") or "Trader"),
                auth_mode=auth_mode,
                preferences=self._build_preferences(updated_row),
                created_at=_dt(updated_row["created_at"]) if updated_row.get("created_at") else None,
                updated_at=_dt(updated_row["updated_at"]),
            )

    def create_local_account(
        self, req: AccountRegisterRequest
    ) -> UserProfileSettingsResponse:
        clean_username = req.username.strip()
        clean_display = req.display_name.strip()
        clean_email = req.email.strip().lower() if req.email and req.email.strip() else None
        user_id = str(uuid.uuid4())
        portfolio_id = str(uuid.uuid4())
        now_utc = datetime.now(timezone.utc)
        init_cap = _q2(req.initial_capital)
        market_val = Exchange.BSE if req.preferred_market == "BSE" else Exchange.NSE

        initial_prefs = UserPreferences(
            preferred_market=req.preferred_market,
            default_charge_profile=req.charge_profile,
            default_portfolio_id=portfolio_id,
        )
        pwd_hash = hash_password(req.password)

        with self.transaction() as tx:
            existing_user = tx.fetchone(
                "SELECT id FROM local_accounts WHERE LOWER(username) = LOWER(%s)",
                (clean_username,),
            )
            if existing_user is not None:
                raise ConflictError(
                    f"Username '{clean_username}' is already taken. Choose another."
                )

            if clean_email:
                existing_email = tx.fetchone(
                    "SELECT id FROM local_accounts WHERE LOWER(email) = LOWER(%s)",
                    (clean_email,),
                )
                if existing_email is not None:
                    raise ConflictError(
                        f"An account with email '{clean_email}' already exists."
                    )

            try:
                tx.execute(
                    """
                    INSERT INTO local_accounts (
                        id, username, email, display_name, password_hash, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        user_id,
                        clean_username,
                        clean_email,
                        clean_display,
                        pwd_hash,
                        tx.dt(now_utc),
                        tx.dt(now_utc),
                    ),
                )

                tx.execute(
                    """
                    INSERT INTO profiles (
                        id, display_name, preferred_market, beginner_explain_mode,
                        preferences_json, created_at, updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        user_id,
                        clean_display,
                        initial_prefs.preferred_market,
                        tx.boolean(initial_prefs.beginner_explain_mode),
                        tx.jsonb(initial_prefs.model_dump(mode="json")),
                        tx.dt(now_utc),
                        tx.dt(now_utc),
                    ),
                )
            except Exception as exc:
                if _is_integrity_error(exc):
                    if getattr(exc, "sqlstate", None) == "23503":
                        raise DomainValidationError(
                            "PostgreSQL schema enforces Supabase auth.users foreign keys. Configure SUPABASE_JWT_SECRET + NEXT_PUBLIC_SUPABASE_URL/ANON_KEY for Supabase Auth, or use Neon Postgres for built-in accounts."
                        ) from exc
                    raise ConflictError(
                        "An account with this username or email already exists."
                    ) from exc
                raise

            # Provision dedicated starter virtual portfolio + seed strategies & watchlist
            tx.execute(
                """
                INSERT INTO portfolios (
                    id, user_id, name, market, currency,
                    initial_capital, cash_balance, charge_profile,
                    max_trade_risk_pct, daily_loss_limit_pct, max_sector_exposure_pct,
                    created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, 'INR', %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    portfolio_id,
                    user_id,
                    f"{clean_display}'s Paper Book",
                    market_val.value,
                    tx.dec(init_cap, "0.0001"),
                    tx.dec(init_cap, "0.0001"),
                    req.charge_profile.value,
                    tx.dec(Decimal("1.00"), "0.01"),
                    tx.dec(Decimal("3.00"), "0.01"),
                    tx.dec(Decimal("35.00"), "0.01"),
                    tx.dt(now_utc),
                    tx.dt(now_utc),
                ),
            )
            tx.execute(
                """
                INSERT INTO funds_ledger (
                    id, portfolio_id, user_id, entry_type,
                    amount, balance_after, reference_id, note, created_at
                )
                VALUES (%s, %s, %s, 'INITIAL', %s, %s, NULL, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    portfolio_id,
                    user_id,
                    tx.dec(init_cap, "0.0001"),
                    tx.dec(init_cap, "0.0001"),
                    "Initial dedicated account virtual paper capital",
                    tx.dt(now_utc),
                ),
            )
            self._seed_user_defaults(tx, user_id, now_utc)

        return self.get_profile_settings(
            user_id,
            default_email=clean_email,
            default_username=clean_username,
            auth_mode="LOCAL_MULTIUSER_JWT",
        )

    def authenticate_local_account(
        self, identifier: str, password: str
    ) -> Optional[UserProfileSettingsResponse]:
        clean_id = identifier.strip()
        with self.read() as tx:
            row = tx.fetchone(
                """
                SELECT * FROM local_accounts
                WHERE LOWER(username) = LOWER(%s) OR LOWER(email) = LOWER(%s)
                """,
                (clean_id, clean_id),
            )
        if row is None:
            return None
        if not verify_password(password, str(row["password_hash"])):
            return None
        return self.get_profile_settings(
            str(row["id"]),
            default_email=str(row["email"]) if row.get("email") else None,
            default_username=str(row["username"]),
            auth_mode="LOCAL_MULTIUSER_JWT",
        )

    def list_public_local_accounts(self) -> list[PublicAccountSummary]:
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT id, username, display_name, created_at
                FROM local_accounts
                ORDER BY created_at DESC
                LIMIT 100
                """
            )
        return [
            PublicAccountSummary(
                user_id=str(r["id"]),
                username=str(r["username"]),
                display_name=str(r["display_name"]),
                created_at=_dt(r["created_at"]),
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Permanent Trade History, Non-Destructive Reset, Full User Export
    # ------------------------------------------------------------------
    def get_trade_history_rows(
        self,
        user_id: str,
        portfolio_id: str,
        *,
        symbol: Optional[str] = None,
        exact_symbol: bool = True,
        side: Optional[OrderSide] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        limit: int = 5000,
    ) -> list[dict[str, Any]]:
        self._require_user_uuid(user_id)
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        with self.read() as tx:
            p = tx.fetchone(
                "SELECT id FROM portfolios WHERE id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            if p is None:
                raise NotFoundError(f"Portfolio {portfolio_id} not found.")

            clauses = ["e.portfolio_id = %s", "e.user_id = %s"]
            params: list[Any] = [portfolio_id, user_id]
            if symbol is not None and symbol.strip():
                raw_s = symbol.strip().upper()
                if exact_symbol or "." in raw_s or ":" in raw_s or raw_s.startswith("^"):
                    clean_sym, _, _ = normalize_symbol(raw_s)
                    clauses.append("e.symbol = %s")
                    params.append(clean_sym)
                else:
                    clauses.append("UPPER(e.symbol) LIKE %s")
                    params.append(f"%{raw_s}%")
            if side is not None:
                clauses.append("e.side = %s")
                params.append(side.value)
            if date_from is not None:
                clauses.append("e.executed_at >= %s")
                params.append(tx.dt(date_from))
            if date_to is not None:
                clauses.append("e.executed_at <= %s")
                params.append(tx.dt(date_to))

            where_sql = " AND ".join(clauses)
            rows = tx.fetchall(
                f"""
                SELECT
                    e.*,
                    o.exchange AS order_exchange,
                    o.segment AS order_segment,
                    o.order_type AS order_order_type,
                    o.strategy_id AS order_strategy_id,
                    o.intended_holding_months AS order_intended_holding_months,
                    s.name AS strategy_name
                FROM executions e
                INNER JOIN orders o ON o.id = e.order_id
                LEFT JOIN strategies s ON s.id = o.strategy_id
                WHERE {where_sql}
                ORDER BY e.executed_at DESC
                LIMIT %s
                """,
                (*params, max(1, min(limit, 50000))),
            )
            if not rows:
                return []

            order_ids = list({str(r["order_id"]) for r in rows})
            placeholders = ", ".join(["%s"] * len(order_ids))
            journal_rows = tx.fetchall(
                f"""
                SELECT id, order_id, thesis, entry_reason, exit_reason
                FROM journal_entries
                WHERE user_id = %s AND order_id IN ({placeholders})
                ORDER BY created_at DESC
                """,
                (user_id, *order_ids),
            )
            journal_by_order: dict[str, dict[str, Any]] = {}
            for jr in journal_rows:
                oid = str(jr["order_id"])
                if oid not in journal_by_order:
                    journal_by_order[oid] = jr

            result: list[dict[str, Any]] = []
            for r in rows:
                oid = str(r["order_id"])
                jr = journal_by_order.get(oid)
                note_parts = []
                if jr:
                    for field_key in ("entry_reason", "exit_reason", "thesis"):
                        val = str(jr.get(field_key) or "").strip()
                        if val:
                            note_parts.append(val)
                            break
                result.append(
                    {
                        "trade_id": str(r["id"]),
                        "order_id": oid,
                        "portfolio_id": str(r["portfolio_id"]),
                        "symbol": str(r["symbol"]),
                        "exchange": Exchange(str(r.get("order_exchange") or "NSE")),
                        "segment": Segment(str(r.get("order_segment") or "CNC")),
                        "side": OrderSide(str(r["side"])),
                        "order_type": OrderType(str(r.get("order_order_type") or "MARKET")),
                        "quantity": _dec(r["fill_qty"], "0.0001"),
                        "execution_price": _dec(r["fill_price"], "0.0001"),
                        "reference_price": _dec(r["reference_price"], "0.0001"),
                        "slippage_cost": _dec(r["slippage_cost"], "0.01"),
                        "charges": _dec(r["total_charges"], "0.01"),
                        "realized_gross_pnl": _dec(r["realized_gross_pnl"], "0.01"),
                        "realized_net_pnl": _dec(r["realized_net_pnl"], "0.01"),
                        "strategy_id": (
                            str(r["order_strategy_id"]) if r.get("order_strategy_id") else None
                        ),
                        "strategy_name": (
                            str(r["strategy_name"]) if r.get("strategy_name") else None
                        ),
                        "journal_id": str(jr["id"]) if jr else None,
                        "notes": note_parts[0] if note_parts else "",
                        "intended_holding_months": (
                            int(r["order_intended_holding_months"])
                            if r.get("order_intended_holding_months") is not None
                            else None
                        ),
                        "data_source": str(r["data_source"]),
                        "data_freshness": FreshnessTier(str(r["data_freshness"])),
                        "executed_at": _dt(r["executed_at"]),
                    }
                )
            return result

    def reset_portfolio(
        self,
        user_id: str,
        portfolio_id: str,
        *,
        new_initial_capital: Optional[Decimal] = None,
        clear_open_positions: bool = True,
    ) -> dict[str, Any]:
        """Reset virtual capital & active positions while preserving all historical executions and journal records."""
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            raise NotFoundError(f"Portfolio {portfolio_id} not found.")
        now_utc = datetime.now(timezone.utc)

        with self.transaction() as tx:
            portfolio = self.tx_lock_portfolio(tx, user_id, portfolio_id)
            open_orders = self.tx_list_open_orders(tx, user_id, portfolio_id, lock=True)
            cancelled_orders = 0
            for ord_rec in open_orders:
                next_status = OrderStatus.PARTIAL if ord_rec.filled_quantity > ZERO_4DP else OrderStatus.CANCELLED
                if next_status == OrderStatus.PARTIAL:
                    # Close remaining un-executed qty by setting status CANCELLED so it leaves open queue
                    next_status = OrderStatus.CANCELLED
                self.tx_update_order_status(
                    tx,
                    order_id=ord_rec.id,
                    user_id=user_id,
                    status=next_status,
                    filled_quantity=ord_rec.filled_quantity,
                    rejection_reason="Cancelled on portfolio reset",
                    now_utc=now_utc,
                )
                cancelled_orders += 1

            pos_count_row = tx.fetchone(
                "SELECT COUNT(*) AS cnt FROM positions WHERE portfolio_id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            archived_positions = int((pos_count_row or {}).get("cnt") or 0)
            if clear_open_positions and archived_positions > 0:
                tx.execute(
                    "DELETE FROM positions WHERE portfolio_id = %s AND user_id = %s",
                    (portfolio_id, user_id),
                )

            target_capital = (
                _q2(new_initial_capital)
                if new_initial_capital is not None
                else portfolio["initial_capital"]
            )
            tx.execute(
                """
                UPDATE portfolios
                SET initial_capital = %s,
                    cash_balance = %s,
                    updated_at = %s
                WHERE id = %s AND user_id = %s
                """,
                (
                    tx.dec(target_capital, "0.0001"),
                    tx.dec(target_capital, "0.0001"),
                    tx.dt(now_utc),
                    portfolio_id,
                    user_id,
                ),
            )
            self.tx_insert_ledger_entry(
                tx,
                ledger_id=str(uuid.uuid4()),
                portfolio_id=portfolio_id,
                user_id=user_id,
                entry_type="RESET",
                amount=target_capital,
                balance_after=target_capital,
                reference_id=None,
                note=f"Virtual portfolio reset to INR {target_capital:,.2f} (trade history preserved)",
                created_at=now_utc,
            )
            trade_cnt_row = tx.fetchone(
                "SELECT COUNT(*) AS cnt FROM executions WHERE portfolio_id = %s AND user_id = %s",
                (portfolio_id, user_id),
            )
            preserved_trade_count = int((trade_cnt_row or {}).get("cnt") or 0)

        return {
            "cancelled_orders": cancelled_orders,
            "archived_positions": archived_positions if clear_open_positions else 0,
            "preserved_trade_count": preserved_trade_count,
        }

    def export_user_data(self, user_id: str) -> dict[str, Any]:
        """Return complete portable JSON backup of a user's portfolios, orders, executions, journal, and watchlists."""
        portfolios = self.list_portfolios(user_id)
        portfolio_bundles: list[dict[str, Any]] = []
        for p in portfolios:
            pid = str(p["id"])
            portfolio_bundles.append(
                {
                    "portfolio": p,
                    "positions": self.list_positions(user_id, pid),
                    "orders": self.list_orders(user_id, pid),
                    "executions": self.list_executions(user_id, pid),
                    "ledger": self.list_funds_ledger(user_id, pid, limit=5000),
                    "trade_history": self.get_trade_history_rows(user_id, pid),
                }
            )
        return {
            "exported_at": datetime.now(timezone.utc),
            "portfolios": portfolio_bundles,
            "journal": self.list_journal_entries(user_id),
            "strategies": self.list_strategies(user_id),
            "watchlists": self.list_watchlists(user_id),
            "alerts": self.list_alerts(user_id),
        }

    # ------------------------------------------------------------------
    # Security Audit Logs & System Telemetry
    # ------------------------------------------------------------------
    def record_audit_log(
        self,
        *,
        user_id: Optional[str],
        event_type: str,
        actor_mode: str = "",
        target_id: Optional[str] = None,
        ip_address: str = "",
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        now_utc = datetime.now(timezone.utc)
        uid = user_id if (not self._is_postgres or _is_valid_uuid(user_id)) else None
        try:
            with self.transaction() as tx:
                tx.execute(
                    """
                    INSERT INTO audit_logs (
                        id, user_id, event_type, actor_mode, target_id,
                        ip_address, metadata_json, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(uuid.uuid4()),
                        uid,
                        str(event_type)[:64],
                        str(actor_mode)[:32],
                        str(target_id)[:120] if target_id else None,
                        str(ip_address)[:64],
                        tx.jsonb(metadata or {}),
                        tx.dt(now_utc),
                    ),
                )
        except Exception:
            pass

    def list_audit_logs(self, user_id: str, limit: int = 40) -> list[dict[str, str]]:
        self._require_user_uuid(user_id)
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT event_type, actor_mode, target_id, ip_address, created_at
                FROM audit_logs
                WHERE user_id = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (user_id, max(1, min(limit, 200))),
            )
        return [
            {
                "event_type": str(r["event_type"]),
                "actor_mode": str(r.get("actor_mode") or ""),
                "target_id": str(r.get("target_id") or ""),
                "ip_address": str(r.get("ip_address") or ""),
                "created_at": _dt(r["created_at"]).isoformat(),
            }
            for r in rows
        ]

    def get_reset_timestamps(self, user_id: str, portfolio_id: str) -> list[datetime]:
        """Return ascending timestamps of explicit RESET events in funds_ledger."""
        if self._is_postgres and not _is_valid_uuid(portfolio_id):
            return []
        with self.read() as tx:
            rows = tx.fetchall(
                """
                SELECT created_at FROM funds_ledger
                WHERE portfolio_id = %s AND user_id = %s AND entry_type = 'RESET'
                ORDER BY created_at ASC
                """,
                (portfolio_id, user_id),
            )
        return [_dt(r["created_at"]) for r in rows]

    def get_platform_telemetry(self, user_id: str) -> dict[str, Any]:
        """Collect sanitized user/platform counts & anonymized simulation leaderboard."""
        with self.read() as tx:
            def _count(sql: str, params: Sequence[Any] = ()) -> int:
                row = tx.fetchone(sql, params)
                return int((row or {}).get("cnt") or 0)

            stats = {
                "user_portfolios": _count("SELECT COUNT(*) AS cnt FROM portfolios WHERE user_id = %s", (user_id,)),
                "user_open_orders": _count(
                    "SELECT COUNT(*) AS cnt FROM orders WHERE user_id = %s AND status IN ('OPEN', 'PARTIAL')",
                    (user_id,),
                ),
                "user_executions": _count("SELECT COUNT(*) AS cnt FROM executions WHERE user_id = %s", (user_id,)),
                "user_positions": _count("SELECT COUNT(*) AS cnt FROM positions WHERE user_id = %s", (user_id,)),
                "user_journal_entries": _count("SELECT COUNT(*) AS cnt FROM journal_entries WHERE user_id = %s", (user_id,)),
                "user_backtest_runs": _count("SELECT COUNT(*) AS cnt FROM backtest_runs WHERE user_id = %s", (user_id,)),
                "cached_bar_rows": _count("SELECT COUNT(*) AS cnt FROM market_bars_cache"),
                "total_platform_accounts": _count("SELECT COUNT(*) AS cnt FROM local_accounts"),
            }

            lb_rows = tx.fetchall(
                """
                SELECT
                    p.id AS portfolio_id,
                    p.name AS portfolio_name,
                    p.initial_capital,
                    p.cash_balance,
                    COALESCE(pr.display_name, 'Trader') AS display_name,
                    COALESCE(SUM(CASE WHEN e.side = 'SELL' THEN CAST(e.realized_net_pnl AS NUMERIC) ELSE 0 END), 0) AS realized_pnl,
                    COUNT(e.id) AS trades_count
                FROM portfolios p
                LEFT JOIN profiles pr ON pr.id = p.user_id
                LEFT JOIN executions e ON e.portfolio_id = p.id
                GROUP BY p.id, p.name, p.initial_capital, p.cash_balance, pr.display_name
                ORDER BY realized_pnl DESC
                LIMIT 10
                """
                if self._is_postgres
                else """
                SELECT
                    p.id AS portfolio_id,
                    p.name AS portfolio_name,
                    p.initial_capital,
                    p.cash_balance,
                    COALESCE(pr.display_name, 'Trader') AS display_name,
                    COALESCE(SUM(CASE WHEN e.side = 'SELL' THEN CAST(e.realized_net_pnl AS REAL) ELSE 0 END), 0) AS realized_pnl,
                    COUNT(e.id) AS trades_count
                FROM portfolios p
                LEFT JOIN profiles pr ON pr.id = p.user_id
                LEFT JOIN executions e ON e.portfolio_id = p.id
                GROUP BY p.id, p.name, p.initial_capital, p.cash_balance, pr.display_name
                ORDER BY realized_pnl DESC
                LIMIT 10
                """,
            )

        leaderboard: list[dict[str, Any]] = []
        for idx, r in enumerate(lb_rows, start=1):
            init_c = _dec(r["initial_capital"], "0.01")
            pnl = _dec(r["realized_pnl"], "0.01")
            cash = _dec(r["cash_balance"], "0.01")
            ret_pct = _q2((pnl / init_c) * Decimal("100")) if init_c > ZERO_2DP else ZERO_2DP
            leaderboard.append(
                {
                    "rank": idx,
                    "trader_handle": str(r.get("display_name") or f"Trader #{idx}")[:28],
                    "portfolio_name": str(r["portfolio_name"])[:40],
                    "return_pct": ret_pct,
                    "net_equity": _q2(init_c + pnl if pnl != ZERO_2DP else cash),
                    "realized_pnl": pnl,
                    "trades_count": int(r.get("trades_count") or 0),
                }
            )
        return {
            "stats": stats,
            "recent_audit_events": self.list_audit_logs(user_id, limit=25),
            "leaderboard": leaderboard,
        }

    # ------------------------------------------------------------------
    # Forward log: signal_snapshots
    # ------------------------------------------------------------------
    def upsert_signal_snapshot(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert or update a forward-log signal snapshot (date+symbol+exchange+mode unique)."""
        snapshot_date = _parse_date(record["snapshot_date"])
        symbol = str(record.get("symbol") or "").strip().upper()
        exchange = str(record.get("exchange") or "NSE").strip().upper()
        mode = str(record.get("mode") or "").strip().lower()
        if not symbol:
            raise ValueError("symbol is required")
        if exchange not in {"NSE", "BSE"}:
            raise ValueError("exchange must be NSE or BSE")
        if mode not in {"swing", "positional"}:
            raise ValueError("mode must be swing or positional")
        statuses = {"BUY", "WAIT", "AVOID"}
        core_status = str(record.get("core_status") or "").strip().upper()
        final_status = str(record.get("final_status") or "").strip().upper()
        if core_status not in statuses or final_status not in statuses:
            raise ValueError("core_status and final_status must be BUY, WAIT or AVOID")
        core_confidence = int(record.get("core_confidence") or 0)
        if not 0 <= core_confidence <= 100:
            raise ValueError("core_confidence must be between 0 and 100")
        now = record.get("created_at") or datetime.now(timezone.utc)
        if not isinstance(now, datetime):
            now = datetime.now(timezone.utc)
        flags = record.get("flags") or record.get("flags_json") or []
        if not isinstance(flags, list):
            flags = _str_list(flags)
        payload = {
            "id": str(uuid.uuid4()),
            "snapshot_date": snapshot_date,
            "symbol": symbol,
            "exchange": exchange,
            "mode": mode,
            "core_status": core_status,
            "core_confidence": core_confidence,
            "final_status": final_status,
            "plan_json": record.get("plan_json", record.get("plan")) or {},
            "regime_json": record.get("regime_json", record.get("regime")) or {},
            "events_json": record.get("events_json", record.get("events")) or {},
            "institution_json": record.get("institution_json", record.get("institutions")) or {},
            "mention_counts_json": record.get("mention_counts_json", record.get("mention_counts")) or {},
            "context_decision_json": record.get("context_decision_json", record.get("context_decision")) or {},
            "context_veto": record.get("context_veto"),
            "flags_json": flags,
            "data_timestamp": str(record.get("data_timestamp") or ""),
            "config_hash": str(record.get("config_hash") or ""),
            "created_at": now,
        }
        with self.transaction() as tx:
            tx.execute(
                """
                INSERT INTO signal_snapshots (
                    id, snapshot_date, symbol, exchange, mode,
                    core_status, core_confidence, final_status,
                    plan_json, regime_json, events_json, institution_json,
                    mention_counts_json, context_decision_json, context_veto,
                    flags_json, data_timestamp, config_hash, created_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, %s,
                    %s, %s, %s, %s
                )
                ON CONFLICT (snapshot_date, symbol, exchange, mode) DO UPDATE SET
                    core_status = EXCLUDED.core_status,
                    core_confidence = EXCLUDED.core_confidence,
                    final_status = EXCLUDED.final_status,
                    plan_json = EXCLUDED.plan_json,
                    regime_json = EXCLUDED.regime_json,
                    events_json = EXCLUDED.events_json,
                    institution_json = EXCLUDED.institution_json,
                    mention_counts_json = EXCLUDED.mention_counts_json,
                    context_decision_json = EXCLUDED.context_decision_json,
                    context_veto = EXCLUDED.context_veto,
                    flags_json = EXCLUDED.flags_json,
                    data_timestamp = EXCLUDED.data_timestamp,
                    config_hash = EXCLUDED.config_hash,
                    created_at = EXCLUDED.created_at
                """,
                (
                    payload["id"],
                    tx.d(payload["snapshot_date"]),
                    payload["symbol"],
                    payload["exchange"],
                    payload["mode"],
                    payload["core_status"],
                    payload["core_confidence"],
                    payload["final_status"],
                    tx.jsonb(payload["plan_json"]),
                    tx.jsonb(payload["regime_json"]),
                    tx.jsonb(payload["events_json"]),
                    tx.jsonb(payload["institution_json"]),
                    tx.jsonb(payload["mention_counts_json"]),
                    tx.jsonb(payload["context_decision_json"]),
                    payload["context_veto"],
                    tx.jsonb(payload["flags_json"]),
                    payload["data_timestamp"],
                    payload["config_hash"],
                    tx.dt(payload["created_at"]),
                ),
            )
        with self.read() as tx:
            row = tx.fetchone(
                """
                SELECT * FROM signal_snapshots
                WHERE snapshot_date = %s AND symbol = %s AND exchange = %s AND mode = %s
                """,
                (tx.d(snapshot_date), symbol, exchange, mode),
            )
        return _signal_snapshot_row(row) if row else {}

    def get_signal_snapshot(
        self,
        snapshot_date: date | str,
        symbol: str,
        mode: str,
        exchange: str = "NSE",
    ) -> Optional[dict[str, Any]]:
        sd = _parse_date(snapshot_date)
        with self.read() as tx:
            row = tx.fetchone(
                """
                SELECT * FROM signal_snapshots
                WHERE snapshot_date = %s AND symbol = %s AND exchange = %s AND mode = %s
                """,
                (tx.d(sd), symbol.strip().upper(), exchange.strip().upper(), mode.strip().lower()),
            )
        return _signal_snapshot_row(row) if row else None

    def list_signal_snapshots(
        self,
        *,
        symbol: Optional[str] = None,
        mode: Optional[str] = None,
        exchange: Optional[str] = None,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if symbol:
            clauses.append("symbol = %s")
            params.append(symbol.strip().upper())
        if mode:
            clauses.append("mode = %s")
            params.append(mode.strip().lower())
        if exchange:
            clauses.append("exchange = %s")
            params.append(exchange.strip().upper())
        if start_date:
            clauses.append("snapshot_date >= %s")
            params.append(start_date)
        if end_date:
            clauses.append("snapshot_date <= %s")
            params.append(end_date)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        capped = max(1, min(int(limit), 1000))
        with self.read() as tx:
            rows = tx.fetchall(
                f"SELECT * FROM signal_snapshots {where} ORDER BY snapshot_date DESC, symbol ASC, mode ASC LIMIT %s",
                (*params, capped),
            )
        return [_signal_snapshot_row(r) for r in rows]


    # ------------------------------------------------------------------
    # Nightly precompute snapshot (signal_universe_snapshots)
    # ------------------------------------------------------------------
    def upsert_universe_snapshot(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Persist the latest precompute snapshot keyed by its as-of session."""
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        raw_as_of = payload.get("as_of_session")
        if not raw_as_of:
            raise ValueError("as_of_session is required")
        as_of_session = _parse_date(raw_as_of)
        generated_raw = payload.get("generated_at")
        try:
            generated_at = _dt(generated_raw) if generated_raw else None
        except ValueError:
            generated_at = None
        now = datetime.now(timezone.utc)
        with self.transaction() as tx:
            tx.execute(
                """
                INSERT INTO signal_universe_snapshots (
                    as_of_session, payload_json, generated_at, created_at
                ) VALUES (%s, %s, %s, %s)
                ON CONFLICT (as_of_session) DO UPDATE SET
                    payload_json = EXCLUDED.payload_json,
                    generated_at = EXCLUDED.generated_at,
                    created_at = EXCLUDED.created_at
                """,
                (
                    tx.d(as_of_session),
                    tx.jsonb(payload),
                    tx.opt_dt(generated_at or now),
                    tx.dt(now),
                ),
            )
        return payload

    def get_universe_snapshot(
        self, as_of_session: Optional[date | str] = None
    ) -> Optional[dict[str, Any]]:
        """Return one snapshot payload (exact session or latest by as_of_session)."""
        with self.read() as tx:
            if as_of_session is not None:
                row = tx.fetchone(
                    "SELECT payload_json FROM signal_universe_snapshots WHERE as_of_session = %s",
                    (tx.d(_parse_date(as_of_session)),),
                )
            else:
                row = tx.fetchone(
                    "SELECT payload_json FROM signal_universe_snapshots ORDER BY as_of_session DESC LIMIT 1"
                )
        if not row:
            return None
        payload = _json_obj(row.get("payload_json"), None)
        return payload if isinstance(payload, dict) else None

    def get_latest_universe_snapshot(self) -> Optional[dict[str, Any]]:
        return self.get_universe_snapshot(None)

def _signal_snapshot_row(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["snapshot_date"] = _parse_date(out.get("snapshot_date")) if out.get("snapshot_date") else None
    out["plan_json"] = _json_obj(out.get("plan_json"), {})
    out["regime_json"] = _json_obj(out.get("regime_json"), {})
    out["events_json"] = _json_obj(out.get("events_json"), {})
    out["institution_json"] = _json_obj(out.get("institution_json"), {})
    out["mention_counts_json"] = _json_obj(out.get("mention_counts_json"), {})
    out["context_decision_json"] = _json_obj(out.get("context_decision_json"), {})
    flags = _json_obj(out.get("flags_json"), [])
    out["flags_json"] = flags if isinstance(flags, list) else []
    created = out.get("created_at")
    if isinstance(created, datetime):
        out["created_at"] = created.astimezone(timezone.utc).isoformat() if created.tzinfo else created.replace(tzinfo=timezone.utc).isoformat()
    elif created is not None:
        out["created_at"] = str(created)
    out["core_confidence"] = int(out.get("core_confidence") or 0)
    return out
