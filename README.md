# Vijay TradeLab — Quantitative Paper Trading & Strategy Research Platform (₹0 Stack)

A full-stack, strictly **virtual** paper trading, trading journal, risk management, and historical strategy research platform built for **Indian Equities (`NSE / BSE`)** across **Equity Delivery (`CNC`)** and **Intraday (`MIS`)** segments at **₹0 software subscription cost**.

> **Important Boundaries**
> - **100% Virtual Simulation:** No real-money deposits, demat order placement, or payment gateways exist anywhere in this codebase.
> - **Zero Fabricated Prices:** Market quotes and candles come exclusively from live broker feeds (`Angel One SmartAPI`, `Upstox v2`), `Twelve Data`, NSE's public quote/history endpoints, or PostgreSQL bar cache, tagged with `LIVE`, `DELAYED`, or `EOD_HISTORICAL`.
> - **Chart Attribution:** Interactive price & equity charts use [TradingView Lightweight Charts](https://www.tradingview.com/lightweight-charts/) under the Apache-2.0 License with attribution retained.

---

## Architecture Overview (Beginner-Friendly)

```text
nse_cloud_paper_trader/
├── apps/web/                     # Cockpit UI: Next.js 15 + TypeScript + Tailwind + Lightweight Charts
├── services/quant/               # Brain & Vault API: Python + FastAPI + Decimal Quant Engine + Adapters
├── supabase/migrations/          # PostgreSQL Schema + Row-Level Security (RLS) + Storage Policies
├── docs/                         # Architecture Contract & Security/QA Audit Checklist
├── .github/workflows/ci.yml      # Automated CI pipeline (pytest + tsc + vitest + next build)
└── .env.example                  # ₹0 environment configuration template
```

### Why Two Services Instead of One?
1. **`apps/web/` (Next.js + Tailwind):** Delivers an institutional trading desk UX, fast keyboard-friendly order tickets, client UUID idempotency keys, interactive TradingView Lightweight Charts, and dark/light density modes.
2. **`services/quant/` (Python + FastAPI):** Isolates exact `Decimal` NSE brokerage/tax math, sequential non-look-ahead backtesting (`pandas`/`numpy`), Angel One/Upstox/NSE public feed adapters, atomic order execution, and grounded DB analytics behind `pytest` verification.
3. **`supabase/` (PostgreSQL + Auth + Storage):** Single source of truth enforcing `NUMERIC(18, 4)` currency precision and per-user Row-Level Security (`auth.uid() = user_id`), with a local SQLite dev/test fallback (`ALLOW_LOCAL_DEV_STORE=true`) so you can run locally at ₹0 before provisioning Supabase.

---

## Core Modules Implemented

- **Command Center (`/`):** Net equity, free cash reserve, unrealized/realized P&L, daily loss limit guard, active holdings, resting `LIMIT`/`STOP` book, and immutable `funds_ledger` deposits/withdrawals.
- **Paper Trade Desk (`/desk`):** Searchable NSE NIFTY catalog, real-time/delayed `FreshnessBadge`, TradingView Lightweight Chart (`5m`/`15m`/`1h`/`1d` + EMA20/50 + RSI14 + MACD), `CNC`/`MIS`/`RAW` order ticket, Risk Position Sizer, partial fill simulator, pre-trade Charge & R:R preview, and pre-trade Thesis/Conviction/Emotion capture.
- **Trading Journal & Playbook (`/journal`):** Filterable trade journal, reflection drawer (`exit_reflection`, `mistake_tags`, emotional state, chart screenshot metadata/Supabase Storage), Strategy Playbook builder, and CSV export.
- **Strategy Lab & Historical Backtester (`/backtest`):** Run sequential look-ahead-free simulations (`EMA_CROSS`, `RSI_MEAN_REVERSION`, `MACD_TREND`, `BREAKOUT_20D`) over `bars[:t+1]` executed at `bars[t+1].open` + slippage + NSE statutory charges, with In-Sample vs Out-of-Sample split, `BULL`/`BEAR`/`SIDEWAYS` regime breakdown, Strategy A vs B overlay, and explicit survivorship bias caveats.
- **Technical Screener & Alerts (`/scanner`):** Screen NSE stocks by RSI, EMA20 trend, Relative Volume, and MACD cross, plus custom Watchlists and Price/RSI alert rules.
- **Quant Analytics & Grounded AI (`/analytics`):** Profit Factor, Expectancy, Sharpe, Sortino, Max Drawdown, Sector Concentration Guard, Behavioral Mistake Cost table, Printable/CSV Tear Sheet, and a read-only AI Research Assistant citing real database order & journal IDs.
- **Feed & Account Setup (`/settings`):** Live health monitor for `Angel One SmartAPI`, `Upstox v2`, `Twelve Data`, and NSE's free public daily feed, plus Supabase Auth / Local Dev Sandbox switching and Open Source Licenses.

---

## Deterministic Swing & Positional Signals (`services/quant/signals/`)

A standalone, rule-based research platform for NSE equities (Phases 1–3: engine + backtester + live API/UI + downgrade-only context layer). It returns **BUY / WAIT / AVOID** with a deterministic, uncalibrated **rule-confidence %** for two horizons:

- **Swing (2–15 sessions)** and **Positional (weeks–months)**, using adjusted daily/weekly price, volume, relative strength vs Nifty and a Nifty-200-DMA + breadth market-regime gate.
- **Price levels (entry, stop, T1, T2, quantity, risk) appear only for BUY.** WAIT/AVOID return status and reasons only.
- All thresholds, costs, weights, capital and context toggles live in one file: `services/quant/signals/config.toml`.
- No LLM makes or changes a signal decision. The separate `services/quant/context/` package is **downgrade-only** (BUY > WAIT > AVOID): severe negative news/events can force AVOID, other negative events or institutional/social rules can lower to WAIT, and missing/disabled sources show explicit "No data"/disabled statuses. Optional social libraries (`pytrends`, `praw`) live in `services/quant/requirements-context.txt`; Reddit credentials are optional env settings (`REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`).
- **Live API:** `GET /api/v1/signal/{symbol}?mode=swing|positional&exchange=NSE|BSE&refresh=false` (alias `GET /api/signal/{symbol}` via `vercel.json`), auth + rate-limited, wired into `create_app(..., signal_service=...)`. Indices return `INDEX_NOT_SUPPORTED`; unknown NSE symbols `SYMBOL_NOT_FOUND`; provider failures `503 MARKET_DATA_UNAVAILABLE`. Responses include the checklist, regime, `backtest_stats`, adjusted reference close, flags, context and exact disclaimer.
- **UI:** `/chart` mounts `StockSignalCard` with auto-loading Swing/Positional tabs, stale-request abort, per-tab cache, refresh, BUY-only trade plan, regime banner, backtest stats, context sources/links and the deterministic-confidence caption. Index symbols hide the card.

Run from `services/quant`:

```powershell
cd services\quant
.\.venv_quant\Scripts\python.exe -m pytest tests\test_signals -v
.\.venv_quant\Scripts\python.exe -m pytest tests\test_context -v
.\.venv_quant\Scripts\python.exe -m signals.precompute --universe nifty500
.\.venv_quant\Scripts\python.exe -m signals.backtest --mode swing --universe nifty500 --start 2016
.\.venv_quant\Scripts\python.exe -m signals.backtest --mode positional --universe nifty500 --start 2016
.\.venv_quant\Scripts\python.exe -m context.snapshot_store
.\.venv_quant\Scripts\python.exe -m context.forward_log --universe nifty500
```

- **Precompute** writes the latest-session breadth and percentile-rank snapshot (including `universe_symbols`) to `services/quant/data/signals/precomputed_universe.json` (schedule after the 15:45 IST close; cache is SQLite under the git-ignored `services/quant/data/signals/`). Run it nightly, then `context.snapshot_store` (persists the snapshot into `signal_universe_snapshots` when a database is configured) and `context.forward_log`; these are safe cron/Task Scheduler jobs after the close (e.g. weekdays 16:30 IST).
- **Backtests** enter at the next session open after a completed-close signal, apply modeled NSE delivery costs + slippage, hold out the last 30% of sessions as untouched out-of-sample, run sensitivity only on in-sample data, and write `services/quant/signals/reports/backtest_{swing,positional}_latest.{json,md}` (tracked so the API can serve `backtest_stats`).
- **Forward log** snapshots core + final decisions into `signal_snapshots` (SQLite locally, PostgreSQL when `DATABASE_URL` is set; migration `supabase/migrations/005_signal_forward_log.sql` with RLS). API requests for a symbol also upsert its snapshot; writes are non-fatal. On serverless hosts local SQLite is ephemeral, so durable logs need `DATABASE_URL`.
- **Caveats:** results carry survivorship bias (today's Nifty 500 list applied to history), partial results-calendar coverage (blackout flagged, not enforced for unknown dates), modeled costs and retroactively adjusted prices. Context sources are best-effort public endpoints and may return "No data". Historical performance is not a forecast. **Personal use, not investment advice.**
- Full details, formulas, exit rules, config keys, context setup, forward-log queries and test map: [`services/quant/signals/README.md`](services/quant/signals/README.md).

*Personal use, not investment advice.*

---

## Quick Local Setup & Verification (Windows PowerShell)

### Option A — One-Click Windows Launcher (Recommended for Beginners)
Double-click **`launch_quantlab.bat`** inside `C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader` (or run `.\launch_quantlab.bat` in terminal). It automatically sets up `.env`, installs `.venv_quant` + `node_modules`, starts FastAPI (`:8000`) & Next.js (`:3000`), and opens `http://127.0.0.1:3000`.

### Option B — Manual Two-Terminal Setup
#### 1. Prepare Environment Variables
Copy `.env.example` to `.env` at repo root and `apps/web/.env.local.example` to `apps/web/.env.local`. By default (`ALLOW_LOCAL_DEV_STORE=true`), the app runs locally at ₹0 using NSE's public quote and daily-history endpoints with local SQLite. NSE public history is daily only; intraday candles require a configured broker or Twelve Data.

#### 2. Run FastAPI Quant Service & Financial `pytest` Suite
```powershell
cd C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader\services\quant
python -m venv .venv_quant
.\.venv_quant\Scripts\python.exe -m pip install -r requirements.txt
# Optional only if you use Supabase Cloud PostgreSQL or Angel One SmartAPI:
# .\.venv_quant\Scripts\python.exe -m pip install -r requirements-cloud.txt
# .\.venv_quant\Scripts\python.exe -m pip install -r requirements-brokers.txt
.\.venv_quant\Scripts\python.exe -m pytest -v tests/
.\.venv_quant\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

#### 3. Run Next.js Frontend, Typecheck & Vitest
Open a second terminal:
```powershell
cd C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader\apps\web
npm install
npm run typecheck
npm test
npm run build
npm run dev
```
Open `http://127.0.0.1:3000`.

### 4. Upgrading to Supabase Cloud & Live ₹0 Indian Broker Ticks
1. Run `supabase/migrations/001_initial_schema.sql` in your Supabase SQL Editor.
2. Fill `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, and `DATABASE_URL` in `.env` and `apps/web/.env.local`.
3. Optionally configure `ANGEL_API_KEY` + `ANGEL_CLIENT_CODE` + `ANGEL_PIN` + `ANGEL_TOTP_SECRET` (Angel One SmartAPI) or `UPSTOX_ACCESS_TOKEN` (Upstox v2) to upgrade quotes from NSE's free delayed feed to `LIVE` ticks using your own demat credentials.

*(Note: Earlier Streamlit prototype files remain in top-level `app.py`/`core/`/`app_pages/` until you remove them; the rebuilt Next.js + FastAPI + Supabase platform lives in `apps/web/`, `services/quant/`, and `supabase/`.)*
