-- ============================================================================
-- NSE QuantLab — Supabase / PostgreSQL Initial Schema (v1.0)
-- Strict Rules:
--   1. Exact NUMERIC(18, 4) for all money, prices, fees, and quantities.
--   2. Strict separation between Paper Portfolios and Historical Backtest Runs.
--   3. Idempotency key uniqueness on orders to prevent duplicate fills.
--   4. Complete Row-Level Security (RLS) on every user table.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ----------------------------------------------------------------------------
-- 1. PROFILES
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    display_name TEXT NOT NULL DEFAULT 'Trader',
    preferred_market TEXT NOT NULL DEFAULT 'NSE' CHECK (preferred_market IN ('NSE', 'BSE', 'BOTH')),
    beginner_explain_mode BOOLEAN NOT NULL DEFAULT TRUE,
    preferences_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS preferences_json JSONB NOT NULL DEFAULT '{}'::jsonb;

-- Automatically create a profile when a new Supabase user signs up
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.profiles (id, display_name)
    VALUES (
        NEW.id,
        COALESCE(NEW.raw_user_meta_data ->> 'display_name', split_part(NEW.email, '@', 1), 'Trader')
    )
    ON CONFLICT (id) DO NOTHING;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- ----------------------------------------------------------------------------
-- 2. PORTFOLIOS (Multiple virtual paper-trading accounts per user)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.portfolios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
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
);

CREATE INDEX IF NOT EXISTS idx_portfolios_user_id ON public.portfolios(user_id);

-- ----------------------------------------------------------------------------
-- 3. FUNDS LEDGER (Immutable audit trail of every virtual rupee)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.funds_ledger (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    entry_type TEXT NOT NULL CHECK (
        entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE')
    ),
    amount NUMERIC(18, 4) NOT NULL,
    balance_after NUMERIC(18, 4) NOT NULL CHECK (balance_after >= 0),
    reference_id UUID,
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_funds_ledger_portfolio ON public.funds_ledger(portfolio_id, created_at DESC);

-- ----------------------------------------------------------------------------
-- 4. STRATEGIES (Playbooks shared across journal tags and backtester)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.strategies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'SWING' CHECK (category IN ('INTRADAY', 'SWING', 'POSITIONAL', 'MEAN_REVERSION', 'MOMENTUM')),
    rules_markdown TEXT NOT NULL DEFAULT '',
    target_rr NUMERIC(6, 2) NOT NULL DEFAULT 2.00 CHECK (target_rr > 0),
    default_timeframe TEXT NOT NULL DEFAULT '1d',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, name)
);

-- ----------------------------------------------------------------------------
-- 5. ORDERS (Idempotent order book: MARKET, LIMIT, STOP)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.orders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    strategy_id UUID REFERENCES public.strategies(id) ON DELETE SET NULL,
    idempotency_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    order_type TEXT NOT NULL CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP')),
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    filled_quantity NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (filled_quantity >= 0 AND filled_quantity <= quantity),
    limit_price NUMERIC(18, 4),
    stop_price NUMERIC(18, 4),
    planned_sl NUMERIC(18, 4),
    planned_target NUMERIC(18, 4),
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'PARTIAL', 'FILLED', 'CANCELLED', 'REJECTED')),
    rejection_reason TEXT NOT NULL DEFAULT '',
    data_source TEXT NOT NULL,
    data_freshness TEXT NOT NULL CHECK (data_freshness IN ('LIVE', 'DELAYED', 'EOD_HISTORICAL')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (portfolio_id, idempotency_key)
);

CREATE INDEX IF NOT EXISTS idx_orders_portfolio_status ON public.orders(portfolio_id, status, created_at DESC);

-- ----------------------------------------------------------------------------
-- 6. EXECUTIONS (Supports partial fills & granular SEBI/NSE charges)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id UUID NOT NULL REFERENCES public.orders(id) ON DELETE CASCADE,
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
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
);

CREATE INDEX IF NOT EXISTS idx_executions_portfolio_time ON public.executions(portfolio_id, executed_at DESC);

-- ----------------------------------------------------------------------------
-- 7. POSITIONS (Current net holdings per portfolio + symbol)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.positions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE' CHECK (exchange IN ('NSE', 'BSE')),
    segment TEXT NOT NULL DEFAULT 'CNC' CHECK (segment IN ('CNC', 'MIS', 'RAW')),
    sector TEXT NOT NULL DEFAULT 'Other',
    quantity NUMERIC(18, 4) NOT NULL CHECK (quantity > 0),
    avg_entry_price NUMERIC(18, 4) NOT NULL CHECK (avg_entry_price > 0),
    open_buy_fees NUMERIC(18, 4) NOT NULL DEFAULT 0 CHECK (open_buy_fees >= 0),
    planned_sl NUMERIC(18, 4),
    planned_target NUMERIC(18, 4),
    opened_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (portfolio_id, symbol, segment)
);

-- ----------------------------------------------------------------------------
-- 8. JOURNAL ENTRIES (Pre-trade thoughts, thesis, screenshots, mistakes)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.journal_entries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    portfolio_id UUID NOT NULL REFERENCES public.portfolios(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    order_id UUID REFERENCES public.orders(id) ON DELETE SET NULL,
    strategy_id UUID REFERENCES public.strategies(id) ON DELETE SET NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    entry_price NUMERIC(18, 4),
    exit_price NUMERIC(18, 4),
    planned_sl NUMERIC(18, 4),
    planned_target NUMERIC(18, 4),
    realized_net_pnl NUMERIC(18, 4),
    r_multiple NUMERIC(8, 2),
    conviction SMALLINT NOT NULL DEFAULT 3 CHECK (conviction BETWEEN 1 AND 5),
    thesis TEXT NOT NULL DEFAULT '',
    exit_reflection TEXT NOT NULL DEFAULT '',
    emotional_state TEXT NOT NULL DEFAULT 'CALM' CHECK (
        emotional_state IN ('CALM', 'CONFIDENT', 'FOMO', 'FEARFUL', 'REVENGE', 'HESITANT')
    ),
    mistake_tags TEXT[] NOT NULL DEFAULT '{}',
    screenshot_paths TEXT[] NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_journal_portfolio_created ON public.journal_entries(portfolio_id, created_at DESC);

-- ----------------------------------------------------------------------------
-- 9. BACKTEST RUNS & TRADES (Strictly isolated from Paper Portfolios)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.backtest_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    strategy_id UUID REFERENCES public.strategies(id) ON DELETE SET NULL,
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
    universe_caveat TEXT NOT NULL DEFAULT 'Historical universe excludes delisted tickers; treat survivorship bias cautiously.',
    data_source TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_backtest_runs_user ON public.backtest_runs(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.backtest_trades (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL REFERENCES public.backtest_runs(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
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
);

CREATE INDEX IF NOT EXISTS idx_backtest_trades_run ON public.backtest_trades(run_id, entry_ts);

-- ----------------------------------------------------------------------------
-- 10. MARKET DATA BAR CACHE (Shared read-only cache with freshness metadata)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.market_bars_cache (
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
);

-- ----------------------------------------------------------------------------
-- 11. WATCHLISTS & PRICE/INDICATOR ALERTS
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.watchlists (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS public.watchlist_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    watchlist_id UUID NOT NULL REFERENCES public.watchlists(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    notes TEXT NOT NULL DEFAULT '',
    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (watchlist_id, symbol)
);

CREATE TABLE IF NOT EXISTS public.price_alerts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    condition TEXT NOT NULL CHECK (condition IN ('ABOVE', 'BELOW', 'RSI_BELOW', 'RSI_ABOVE')),
    threshold NUMERIC(18, 4) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    triggered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ============================================================================
-- ROW LEVEL SECURITY (RLS) POLICIES
-- Guarantees User A can NEVER read or mutate User B's trading records.
-- ============================================================================
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.portfolios ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.funds_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.strategies ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.executions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.positions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.journal_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.backtest_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.backtest_trades ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.watchlists ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.watchlist_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.price_alerts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.market_bars_cache ENABLE ROW LEVEL SECURITY;

CREATE POLICY "profiles_self_all" ON public.profiles
    FOR ALL USING (auth.uid() = id) WITH CHECK (auth.uid() = id);

CREATE POLICY "portfolios_owner_all" ON public.portfolios
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "funds_ledger_owner_select" ON public.funds_ledger
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "funds_ledger_owner_insert" ON public.funds_ledger
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY "strategies_owner_all" ON public.strategies
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "orders_owner_all" ON public.orders
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "executions_owner_select" ON public.executions
    FOR SELECT USING (auth.uid() = user_id);

CREATE POLICY "executions_owner_insert" ON public.executions
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY "positions_owner_all" ON public.positions
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "journal_owner_all" ON public.journal_entries
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "backtest_runs_owner_all" ON public.backtest_runs
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "backtest_trades_owner_all" ON public.backtest_trades
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "watchlists_owner_all" ON public.watchlists
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "watchlist_items_owner_all" ON public.watchlist_items
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE POLICY "price_alerts_owner_all" ON public.price_alerts
    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

-- Shared read-only market bar cache for authenticated users; writes done by service role
CREATE POLICY "market_bars_authenticated_read" ON public.market_bars_cache
    FOR SELECT TO authenticated USING (true);

-- Storage bucket for trade chart screenshots (path prefix must be `<user_id>/...`)
INSERT INTO storage.buckets (id, name, public)
VALUES ('journal-screenshots', 'journal-screenshots', FALSE)
ON CONFLICT (id) DO NOTHING;

CREATE POLICY "journal_screenshots_owner_all" ON storage.objects
    FOR ALL TO authenticated
    USING (bucket_id = 'journal-screenshots' AND (storage.foldername(name))[1] = auth.uid()::text)
    WITH CHECK (bucket_id = 'journal-screenshots' AND (storage.foldername(name))[1] = auth.uid()::text);
