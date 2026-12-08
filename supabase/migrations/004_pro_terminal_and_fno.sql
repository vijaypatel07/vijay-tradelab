-- ============================================================================
-- Vijay TradeLab — Migration 004: Cross-Exchange Positions, Order Controls,
-- Audit Logs & Security Hardening (Supabase / PostgreSQL)
-- ============================================================================
-- Safe to run multiple times (`IF NOT EXISTS`).
-- ============================================================================

CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE public.app_meta ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS local_accounts (
    id UUID PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    email TEXT,
    display_name TEXT NOT NULL DEFAULT 'Trader',
    password_hash TEXT NOT NULL,
    token_version INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE public.local_accounts ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_username_lower ON public.local_accounts(LOWER(username));
CREATE UNIQUE INDEX IF NOT EXISTS idx_local_accounts_email_lower ON public.local_accounts(LOWER(email)) WHERE email IS NOT NULL;
ALTER TABLE public.local_accounts ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS audit_logs (
    id UUID PRIMARY KEY,
    user_id UUID,
    event_type TEXT NOT NULL,
    actor_mode TEXT NOT NULL DEFAULT '',
    target_id TEXT,
    ip_address TEXT NOT NULL DEFAULT '',
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_logs_created ON public.audit_logs(created_at DESC);
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Order execution settings, triggered flag, validity & bracket/cover metadata
ALTER TABLE public.orders ADD COLUMN IF NOT EXISTS slippage_bps NUMERIC(8, 2) NOT NULL DEFAULT 5.00;
ALTER TABLE public.orders ADD COLUMN IF NOT EXISTS max_fill_pct NUMERIC(6, 2) NOT NULL DEFAULT 100.00;
ALTER TABLE public.orders ADD COLUMN IF NOT EXISTS triggered BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.orders ADD COLUMN IF NOT EXISTS validity TEXT NOT NULL DEFAULT 'DAY';
ALTER TABLE public.orders ADD COLUMN IF NOT EXISTS order_mode TEXT NOT NULL DEFAULT 'REGULAR';

-- Cross-exchange distinct positions (NSE vs BSE)
ALTER TABLE public.positions DROP CONSTRAINT IF EXISTS positions_portfolio_id_symbol_segment_key;
CREATE UNIQUE INDEX IF NOT EXISTS idx_positions_portfolio_sym_exch_seg
    ON public.positions(portfolio_id, symbol, exchange, segment);

-- Cross-exchange distinct watchlist items
ALTER TABLE public.watchlist_items DROP CONSTRAINT IF EXISTS watchlist_items_watchlist_id_symbol_key;
CREATE UNIQUE INDEX IF NOT EXISTS idx_watchlist_items_wl_sym_exch
    ON public.watchlist_items(watchlist_id, symbol, exchange);
