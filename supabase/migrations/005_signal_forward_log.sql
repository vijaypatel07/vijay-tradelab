-- ============================================================================
-- Vijay TradeLab — Migration 005: Signal Forward Log
-- ============================================================================
-- Stores nightly / on-demand snapshots of deterministic swing & positional
-- signal decisions (core and context-adjusted) so future outcomes can be
-- compared with and without the context layer.
-- Safe to run multiple times (`IF NOT EXISTS`).
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.signal_snapshots (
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
);

CREATE INDEX IF NOT EXISTS idx_signal_snapshots_symbol
    ON public.signal_snapshots(symbol, mode, snapshot_date DESC);
CREATE INDEX IF NOT EXISTS idx_signal_snapshots_date
    ON public.signal_snapshots(snapshot_date DESC);

ALTER TABLE public.signal_snapshots ENABLE ROW LEVEL SECURITY;

-- Nightly precompute snapshot (breadth, percentile ranks, universe symbols) keyed by session.
CREATE TABLE IF NOT EXISTS public.signal_universe_snapshots (
    as_of_session DATE PRIMARY KEY,
    payload_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    generated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_signal_universe_snapshots_created
    ON public.signal_universe_snapshots(created_at DESC);

ALTER TABLE public.signal_universe_snapshots ENABLE ROW LEVEL SECURITY;
