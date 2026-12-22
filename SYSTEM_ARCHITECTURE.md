# SYSTEM_ARCHITECTURE.md — Vijay TradeLab

> **Version:** 1.0 · **Date:** 2026-12-22 · **Focus:** Swing & Positional NSE/BSE Stocks Only · **Budget:** ₹0 preferred

## High-Level Topology

```
┌────────────────────────────────────────────────────────────────────────┐
│                           CLIENT (Browser / PWA)                       │
│  Next.js 15.1.6 · React 19 · Tailwind 3.4 · Lightweight Charts 4.2.1   │
│  Collapsible Left Sidebar · Light / Dark / AMOLED · Responsive 375–1920│
└───────────────────────────────┬────────────────────────────────────────┘
                                │ HTTPS (Vercel Edge Rewrites)
         ┌──────────────────────┴──────────────────────┐
         ▼                                             ▼
┌──────────────────────────────┐        ┌────────────────────────────────┐
│   Frontend Service (Vercel)  │        │   Backend Service (Vercel)     │
│   apps/web/                  │        │   services/quant/app/main.py   │
│   App Router · Static + SSR  │        │   FastAPI · Pydantic v2        │
│   Supabase JS Client (Auth)  │        │   JWT + Local PBKDF2 Auth      │
└──────────────┬───────────────┘        └──────────┬─────────────┬───────┘
               │                                   │             │
               ▼                                   ▼             ▼
┌──────────────────────────────┐  ┌────────────────────┐  ┌──────────────────────┐
│    Supabase Auth (Free)      │  │ Supabase Postgres  │  │ Market Data Providers│
│ Google OAuth · Microsoft     │  │ 19 tables · RLS    │  │ 1. Yahoo Finance     │
│ Email OTP · Password Reset   │  │ Storage (Journal)  │  │ 2. NSE Public (best) │
└──────────────────────────────┘  └────────────────────┘  │ 3. TwelveData (opt)  │
                                                          │ 4. Angel/Upstox (opt)│
                                                          └──────────────────────┘
```

## Architectural Boundaries
1. **Frontend (`apps/web/`):** Pure UI, client-side calculators (`PositionSizeCalculator`), interactive Lightweight Charts, theme/sidebar preferences, auth flows, and typed API client (`src/lib/api.ts`).
2. **Backend API (`services/quant/app/`):** FastAPI router (`/api/v1/*` and `/api/signal/*`), strict auth dependency (`get_current_user`), deterministic paper execution engine (₹5,00,000 default starting capital, no negative cash, charges simulation), market data orchestration with TTL cache.
3. **Standalone Quant Engine (`services/quant/signals/`):** Zero FastAPI/Streamlit imports. Single source of truth (`config.toml`) for S&P2 deterministic swing & positional strategies, backtester, universe CSVs, and exchange holidays.
4. **S&P1 Engine (`services/quant/app/quant/stock_analysis.py` + `sp1_screener.py`):** Multi-factor Swing & Positional scoring engine preserved verbatim.
5. **Legacy Isolation:** Root Streamlit (`app.py`, `core/`, `data/paper_trader.db`) remains untouched for local reference. `render.yaml` remains as an optional backend fallback.

## Multi-User Isolation & Security
- Every private table in PostgreSQL enforces **Row-Level Security (`ENABLE ROW LEVEL SECURITY`)** scoped to `auth.uid()`.
- Backend verifies Supabase JWT (`HS256` / `RS256` / `ES256` JWKS) or built-in PBKDF2-SHA256 session JWTs with `token_version` revocation.
- `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options`, `Referrer-Policy`, and `Permissions-Policy` enforced across frontend and backend.
