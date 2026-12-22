# IMPLEMENTATION_ROADMAP.md — Vijay TradeLab

> **Sequence Policy:** Strictly incremental milestones on development branches. Never deploy untested changes directly to `main`. Budget stays **₹0** unless approved.

## Roadmap

1. **Milestone 1 — Audit (Phase 0)** ✅ *Completed 2026-12-22*
   - Deliverables: `INFRASTRUCTURE_AUDIT.md`, `DATA_SOURCES.md`, `MONTHLY_INFRASTRUCTURE_COST.md`, `TASK_TRACKER.md`.
2. **Milestone 2 — Foundation** 🚧 *In Progress (`dev/milestone-2-foundation`)*
   - Architecture docs (`SYSTEM_ARCHITECTURE.md`, `API_ARCHITECTURE.md`, `IMPLEMENTATION_ROADMAP.md`).
   - Collapsible icon-only left sidebar with tooltips, persisted state, mobile drawer, and exact 18-item hierarchy (`Settings` last).
   - `AuthModal` upgrade: **Continue with Google**, **Continue with Microsoft**, **Email OTP verification** (via Supabase Auth free tier) alongside existing email/password login & reset.
   - `Content-Security-Policy` header in `apps/web/next.config.ts`.
   - Initial working routes for `/treemap`, `/strategy-lab`, and `/my-market` (zero dead links).
3. **Milestone 3 — Market Dashboard**
   - Market Pulse expansion (NIFTY 50, BANKNIFTY, SENSEX, INDIA VIX, Gold INR, custom Mood Index).
   - Live Market News module (RSS/NSE announcements with filters, search, source links).
   - Live Updates (EOD crossovers, breakouts, 52W highs/lows with explicit EOD/delayed tags).
   - Animated `Money Flow` & `Fastest Movers` bands (hover-pause + reduced-motion).
   - `Follow the Money` (`Market → Sectors → Stocks`) drilldown.
   - FII/DII Flows + Global Indices & Macro pages.
4. **Milestone 4 — Screening**
   - Dedicated Swing Screener & Positional Screener with custom AND/OR condition groups, saved presets, sorting, pagination/virtualization.
5. **Milestone 5 — Market Intelligence**
   - Full `Treemap` (6 universes: Nifty 500, Total Market 750, Smallcap 250/500, Microcap 250, All NSE EQ, market-cap sizing, timeframe toggle, hover tooltips).
   - Full `My Market` interconnected hub.
6. **Milestone 6 — Trade Lab**
   - Complete ₹5,00,000 paper trading suite with tabs (`Watchlist`, `Open Positions`, `Holdings`, `Orders`, `Closed Trades`, `Funds`, `Reports`) and strict validation + reset confirmation.
7. **Milestone 7 — Strategy Lab**
   - Preserve **S&P1** & **S&P2**, editable override builder, backtesting runner with costs/slippage/metrics, paper-strategy execution link.
8. **Milestone 8 — Final QA & Production Release**
   - Responsive audit (`1920`, `1440`, `1366`, `1024`, `768`, `430`, `375px`), console error sweep, auth/RLS checks, Vercel production build & merge to `main`.
