-- ============================================================================
-- Vijay TradeLab — Migration 003: Positional Trading, Order Types & Journal
-- ============================================================================
-- Adds non-destructive optional columns for:
--   - Positional holding period tracking (intended_holding_months)
--   - STOP_LIMIT order type support
--   - Rich positional thesis / entry & exit reason / risk / market condition notes
--   - Watchlist sort order for drag-and-drop reordering
-- Safe to run multiple times (`IF NOT EXISTS`).
-- ============================================================================

-- Allow STOP_LIMIT on orders.order_type
ALTER TABLE public.orders
    DROP CONSTRAINT IF EXISTS orders_order_type_check;
ALTER TABLE public.orders
    ADD CONSTRAINT orders_order_type_check
    CHECK (order_type IN ('MARKET', 'LIMIT', 'STOP', 'STOP_LIMIT'));

ALTER TABLE public.orders
    ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER;

ALTER TABLE public.positions
    ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER;

ALTER TABLE public.positions
    ADD COLUMN IF NOT EXISTS investment_thesis TEXT NOT NULL DEFAULT '';

ALTER TABLE public.positions
    ADD COLUMN IF NOT EXISTS strategy_id UUID REFERENCES public.strategies(id) ON DELETE SET NULL;

ALTER TABLE public.journal_entries
    ADD COLUMN IF NOT EXISTS intended_holding_months INTEGER;

ALTER TABLE public.journal_entries
    ADD COLUMN IF NOT EXISTS entry_reason TEXT NOT NULL DEFAULT '';

ALTER TABLE public.journal_entries
    ADD COLUMN IF NOT EXISTS exit_reason TEXT NOT NULL DEFAULT '';

ALTER TABLE public.journal_entries
    ADD COLUMN IF NOT EXISTS risk_factors TEXT NOT NULL DEFAULT '';

ALTER TABLE public.journal_entries
    ADD COLUMN IF NOT EXISTS market_conditions TEXT NOT NULL DEFAULT '';

ALTER TABLE public.watchlist_items
    ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0;

-- Allow 'RESET' entry in funds_ledger for explicit confirmed virtual capital resets
ALTER TABLE public.funds_ledger
    DROP CONSTRAINT IF EXISTS funds_ledger_entry_type_check;
ALTER TABLE public.funds_ledger
    ADD CONSTRAINT funds_ledger_entry_type_check
    CHECK (entry_type IN ('INITIAL', 'DEPOSIT', 'WITHDRAW', 'TRADE_DEBIT', 'TRADE_CREDIT', 'FEE', 'RESET'));
