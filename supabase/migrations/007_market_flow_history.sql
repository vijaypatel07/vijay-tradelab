-- ============================================================================
-- Vijay TradeLab — Migration 007: Market Flow Daily History & Sector Mapping
-- ============================================================================
-- Stores EOD market flow snapshots per trading session, sector-stock mapping,
-- and ingestion run audit records for Daily / Weekly / Monthly flow views.
-- Safe to run multiple times (`IF NOT EXISTS`).
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.flow_daily (
    date DATE NOT NULL,
    sector TEXT NOT NULL,
    ticker TEXT NOT NULL,
    gross_turnover_cr NUMERIC(14, 4) NOT NULL DEFAULT 0,
    inflow_est_cr NUMERIC(14, 4) NOT NULL DEFAULT 0,
    outflow_est_cr NUMERIC(14, 4) NOT NULL DEFAULT 0,
    volume NUMERIC(18, 2) NOT NULL DEFAULT 0,
    delivery_qty NUMERIC(18, 2),
    delivery_ratio NUMERIC(8, 6),
    close NUMERIC(14, 4) NOT NULL DEFAULT 0,
    prev_close NUMERIC(14, 4) NOT NULL DEFAULT 0,
    open NUMERIC(14, 4) NOT NULL DEFAULT 0,
    pct_change NUMERIC(10, 4) NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'YAHOO_FINANCE',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (date, sector, ticker)
);

CREATE INDEX IF NOT EXISTS idx_flow_daily_date_desc
    ON public.flow_daily (date DESC);

CREATE INDEX IF NOT EXISTS idx_flow_daily_ticker_date_desc
    ON public.flow_daily (ticker, date DESC);

ALTER TABLE public.flow_daily ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.sector_stock_map (
    ticker TEXT PRIMARY KEY,
    company_name TEXT NOT NULL DEFAULT '',
    sector TEXT NOT NULL,
    exchange TEXT NOT NULL DEFAULT 'NSE',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_sector_stock_map_sector
    ON public.sector_stock_map (sector);

ALTER TABLE public.sector_stock_map ENABLE ROW LEVEL SECURITY;

CREATE TABLE IF NOT EXISTS public.ingestion_runs (
    id UUID PRIMARY KEY,
    run_date DATE NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('OK', 'PARTIAL', 'ERROR')),
    rows_upserted INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT '',
    error_message TEXT,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ingestion_runs_date_desc
    ON public.ingestion_runs (run_date DESC, started_at DESC);

ALTER TABLE public.ingestion_runs ENABLE ROW LEVEL SECURITY;
