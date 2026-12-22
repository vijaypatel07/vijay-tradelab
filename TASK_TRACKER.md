# TASK_TRACKER.md — Vijay TradeLab Multi-Agent Tracker

> **Last Updated:** 2026-12-22  
> **Current Phase:** **Milestones 1–8 Implemented on `dev/milestone-2-foundation` (₹0 / month)**

## Milestone Status

| Milestone | Scope | Lead Agents | Status | Cost Impact |
|---|---|---|---|---|
| **M1 — Audit (Phase 0)** | Codebase inspection, `INFRASTRUCTURE_AUDIT.md`, `DATA_SOURCES.md`, `MONTHLY_INFRASTRUCTURE_COST.md`, `TASK_TRACKER.md` | Agent 1 (Architect) | **DONE** | ₹0 |
| **M2 — Foundation** | `SYSTEM_ARCHITECTURE.md`, `API_ARCHITECTURE.md`, `IMPLEMENTATION_ROADMAP.md`, collapsible 18-item left sidebar (`Settings` last, icon-only + tooltips + mobile drawer), Google/Microsoft OAuth + Email OTP in `AuthModal`, CSP headers | Agent 1, Agent 2, Agent 6 | **DONE** | ₹0 |
| **M3 — Market Dashboard** | Backend `intelligence.py` (`GET /market/global-macro`, `/market/fii-dii`, `/market/news` with TTL caching & honest freshness labels), `MoneyFlowAndMovers`, `FollowTheMoney` (`Market → Sectors → Stocks`), `LiveEventsCard` (EOD), `LiveMarketNews`, `GlobalMacroPanel` (Americas/Europe/Asia/Macro + Gold INR), `FiiDiiPanel` | Agent 2, Agent 3, Agent 4 | **DONE** | ₹0 |
| **M4 — Screening** | `CustomScreenBuilder` with AND/OR condition groups, saved presets, CSV export integrated in `/scanner` alongside S&P1 & S&P2 screeners | Agent 2, Agent 5 | **DONE** | ₹0 |
| **M5 — Market Intelligence** | Enhanced `/treemap` (6 universes, search, sector filter, Score/Turnover/Equal sizing, quick drawer) + tabbed `/my-market` interconnected hub (`All Modules`, `FII/DII`, `Global & Macro`, `News`, `Sector Rotation`) | Agent 2, Agent 4 | **DONE** | ₹0 |
| **M6 — Trade Lab** | Standardized ₹5,00,000 default virtual capital in `AuthModal` and `PortfolioCreateModal`, connected to Trade Lab (`/desk`), Holdings, History, Journal, Analytics | Agent 2, Agent 3 | **DONE** | ₹0 |
| **M7 — Strategy Lab** | `/strategy-lab` preserving verified **S&P1** & **S&P2** defaults with editable per-user workspace overrides, reset-to-defaults, and Backtest/Trade Lab links | Agent 2, Agent 5 | **DONE** | ₹0 |
| **M8 — Final QA** | Backend `pytest` (`test_intelligence.py`: 3/3 passed), frontend `tsc --noEmit` (0 errors), `vitest run` (10 files / 57 tests passed), and **`next build`** (`23/23` pages built cleanly) | Agent 7 (QA), Agent 6 (Security) | **DONE** | ₹0 |

## Pending User-Side Configuration (External Dashboards — No Code Changes Required)
- Enable **Google OAuth**, **Microsoft (Azure) OAuth**, and **Email OTP** inside your **Supabase Dashboard** and add redirect URLs.
- Set `DATABASE_URL`, `SUPABASE_JWT_SECRET`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` in Vercel when moving from local dev to cloud production.
- Review and approve merging **`dev/milestone-2-foundation` → `main`** when ready to deploy to Vercel.
