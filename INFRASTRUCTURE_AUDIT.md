# INFRASTRUCTURE_AUDIT.md — Vijay TradeLab (Phase 0)

> **Audit Date:** 2026-12-22  
> **Scope:** Read-only repository inspection (no production code modified).  
> **Security Note:** `.env` values were **never read or printed**. Only variable names are listed.

---

## 1. Frontend Framework & Version
- **Active Cloud Frontend:** `apps/web/` (`@vijay-tradelab/web` v1.0.0)
  - **Next.js:** `^15.1.6` (App Router, React Strict Mode, `images.unoptimized: true`)
  - **React / React DOM:** `^19.0.0`
  - **Styling:** Tailwind CSS `^3.4.17`, PostCSS `^8.5.1`, `clsx`, `tailwind-merge`
  - **Icons:** `lucide-react` `^0.475.0`
  - **Fonts:** `Plus Jakarta Sans`, `JetBrains Mono`, `Instrument Serif` (loaded via Google Fonts)
  - **Themes:** Light, Dark, and local AMOLED Black (`html.amoled` in `globals.css`)
  - **Testing:** Vitest `^2.1.8` + React Testing Library `^16.3.3` + jsdom `^31.3.0` (`10 files / 57 tests` passing)
- **Legacy Local UI (Still Present):** Root Streamlit app (`app.py`, `app_pages/*.py`, `assets/terminal.css`, `requirements.txt` with `streamlit>=1.68.0`, `plotly>=5.22.0`). Not used by Vercel deployment.

## 2. Backend Architecture & Framework
- **Active Cloud Backend:** `services/quant/` (FastAPI `>=0.115.0`)
  - Entrypoint: `services/quant/app/main.py` (`create_app()` factory)
  - Runtime: Python 3.12 (CI), Uvicorn `>=0.32.0`, Pydantic `>=2.10.0`, `pydantic-settings>=2.6.0`, `httpx>=0.27.2`, `pandas>=2.2.0`, `numpy>=2.1.0`, `psycopg[binary]>=3.2.0`, `PyJWT>=2.9.0`, `pyotp>=2.9.0`, `yfinance>=0.2.50`
  - Route Prefix: `/api/v1` (plus `/api/signal/*` alias router) — **55+ endpoints** covering Health/Telemetry, Market Data, Portfolios, Funds, Orders, Trade History, Strategies, Journal, Analytics, Backtests, Scanner, Watchlists, Alerts, S&P1 Screener, S&P2 Signals, Accounts & Preferences, and Export.
  - Standalone Quant/Signals Engine: `services/quant/signals/` (zero Streamlit/FastAPI dependency) with TOML config (`config.toml`), backtester, reporting, exchange holiday calendar, and Nifty universe CSVs.
  - Optional Context Layer: `services/quant/context/` (news/institutional context; `requirements-context.txt` has optional `pytrends`, `praw`).
- **Legacy Local Backend:** Root `core/` (`db.py`, `engine.py`, `market_data.py`, `charges.py`, `ui.py`) for Streamlit.

## 3. Database Provider, Type & Schema
- **Production / Cloud Target:** **Supabase PostgreSQL** (`DATABASE_URL`, connected via `psycopg[binary]>=3.2.0`)
- **Local Dev Fallback:** **SQLite** (`services/quant/data/quantlab_dev.db`), and on Vercel `/tmp/vijay_tradelab_dev.db` when SQLite path is relative.
- **Signals Cache DB:** Separate SQLite cache (`services/quant/data/signals/signals_cache.sqlite`) opened read-only immutable on Vercel serverless.
- **Legacy Streamlit DB:** `data/paper_trader.db` (SQLite, unused by Next.js/FastAPI).
- **Supabase Migrations (`supabase/migrations/`):** 5 SQL files (`001`–`005`), **19 tables**, **RLS enabled on all tables**:
  - `001_initial_schema.sql`: `profiles`, `portfolios`, `funds_ledger`, `strategies`, `orders`, `executions`, `positions`, `journal_entries`, `backtest_runs`, `backtest_trades`, `market_bars_cache`, `watchlists`, `watchlist_items`, `price_alerts`, plus Storage policy `journal_screenshots_owner_all`
  - `002_user_accounts_and_preferences.sql`: user account & JSON preferences extensions
  - `003_positional_trading_and_history.sql`: positional trading & history extensions
  - `004_pro_terminal_and_fno.sql`: `app_meta`, `local_accounts`, `audit_logs` (note: contains legacy F&O schema references — keep out of Swing & Positional UI; do not drop without approval)
  - `005_signal_forward_log.sql`: `signal_snapshots`, `signal_universe_snapshots`

## 4. Authentication Implementation
- **Two supported modes (`services/quant/app/core/auth.py`):**
  1. **Supabase Auth JWT** (active when `SUPABASE_JWT_SECRET` is set): supports `HS256`, asymmetric `RS256`/`ES256` via JWKS (`/.well-known/jwks.json`), and fallback `/auth/v1/user` verification.
  2. **Built-in Multi-User Account JWT** (`ACCOUNT_JWT` / `LOCAL_MULTIUSER`): PBKDF2-HMAC-SHA256 (`200,000` iterations, 16-byte random salt, constant-time compare), `token_version` revocation on password change/reset, signed 14-day HS256 JWTs, 15-min password reset tokens.
  3. **Local Dev Sandbox:** Only when `not is_production` and `ALLOW_LOCAL_DEV_STORE=true` and `SUPABASE_JWT_SECRET` is empty (uses `X-Dev-User-Id` UUID header).
- **Frontend (`apps/web/src/lib/supabase.ts`, `AuthModal.tsx`):**
  - Currently only wires `supabase.auth.signInWithPassword({ email, password })` and password reset helper (`resetSupabasePassword`).
  - **Missing in UI:** **Continue with Google**, **Continue with Microsoft (Azure)**, and **Email OTP verification** (all supported natively by Supabase Auth free tier once configured in Supabase Dashboard).

## 5. Existing APIs & Integrations
- FastAPI REST endpoints in `services/quant/app/api/routes.py`:
  - **Health / System:** `/health`, `/system/telemetry`
  - **Market Data:** `/market/quote/{symbol}`, `/market/depth/{symbol}` (simulated depth), `/market/candles/{symbol}`, `/market/search`, `/market/status`, `/market/overview`, `/market/quotes`, `/market/provider-status`
  - **Trading / Paper Desk:** `/portfolios`, `/portfolios/{id}/summary`, `/portfolios/{id}/funds`, `/portfolios/{id}/reset`, `/orders/preview`, `/orders`, `/orders/{id}/cancel`, `/orders/process-resting`, `/trades`, `/trades/symbol/{symbol}`, `/portfolios/{id}/positions/{pos_id}`
  - **Research / Quant:** `/strategies`, `/journal`, `/analytics/{portfolio_id}`, `/backtests/run`, `/backtests`, `/scanner/run`, S&P1 screener (`/api/v1/ai/sp1-screener`), S&P2 signals (`/api/signal/*`)
  - **Personal Workspace:** `/watchlists`, `/watchlists/{id}/items`, `/alerts`, `/account/export`, profile settings (`PATCH` / `GET`)
- **Existing S&P1 & S&P2 Definitions (MUST BE PRESERVED — NOT INVENTED):**
  - **S&P1 (`services/quant/app/quant/stock_analysis.py`):** Multi-factor deterministic scoring:
    - *Swing:* `technical 0.55`, `news_internet 0.20`, `stock_mood 0.15`, `fundamental 0.10`
    - *Positional:* `fundamental 0.40`, `technical 0.25`, `stock_mood 0.20`, `news_internet 0.15`
  - **S&P2 (`services/quant/signals/config.toml`):** Deterministic rule-based engine:
    - *Regime Gate:* Nifty > 200-DMA & breadth ≥ 40% (min 60% universe coverage)
    - *Swing (2–15d):* 30w EMA, EMA20 > EMA50, ADX14 > 20, 6m RS top 30%, pullback/20d breakout, stop 10d low − 0.25 ATR (max 2.5 ATR), T1 +1.5R / T2 +3R, 10d time stop
    - *Positional (weeks–months):* 10w > 30w EMA rising vs 4w ago, 6m+12m RS top 25%, within 15% of 52w high, pullback/55d breakout, stop 8w low − 0.5 weekly ATR (max 3.5 ATR), T1 +2R / T2 +4R, 10w EMA / 3×ATR trail
    - *Capital & Sizing:* ₹5,00,000 default, 1% risk/trade, 20% max position, 1% ADV cap

## 6. Market Data Sources (Discovered in Code)
- `services/quant/app/market_data/providers.py` implements **5 providers**:
  1. `YahooFinanceProvider` (`yfinance`, free, delayed/EOD, primary fallback)
  2. `NSEIndiaProvider` (unofficial public NSE JSON endpoints, rate-limited/bot-sensitive)
  3. `TwelveDataProvider` (optional key `TWELVEDATA_API_KEY`, free tier limited)
  4. `AngelOneSmartAPIProvider` (optional personal broker account, `smartapi-python`)
  5. `UpstoxProvider` (optional personal broker token)
- **Simulated Market Depth:** `services/quant/app/market_data/depth.py` builds *simulated* order-book depth (not live Level-2).
- **Universe CSV Assets (`services/quant/signals/assets/`):**
  - `nifty500.csv`
  - `nifty_total_market_750.csv`
  - `nifty_smallcap_250.csv`
  - `nifty_microcap_250.csv`
  - `exchange_holidays.csv` (NSE/BSE 2016–2026)
  - *(Note: dedicated `nifty_smallcap_500.csv` is derived by combining/filtering rather than a standalone NSE file; verify effective date in UI.)*

## 7. Existing Charting Libraries
- **TradingView Lightweight Charts™ `^4.2.1`** (`Apache-2.0`, free for commercial & non-commercial use with attribution) in `apps/web/src/components/LightweightChart.tsx` — supports candlesticks, close lines, volume histogram, EMA (20/50/100/200), SMA (20/50/200), Bollinger Bands, RSI, MACD, trade markers, horizontal price lines, crosshair, zoom.
- **Custom Inline SVG Components:** `PortfolioAnalyticsDonuts.tsx`, `MarketMoodGauge.tsx`, `MiniSparkline.tsx` (zero external dependencies).
- **Legacy Streamlit only:** `plotly>=5.22.0`.

## 8. Vercel Deployment Configuration
- Root **`vercel.json`** uses **Vercel Multi-Service (`services`)**:
  - `frontend`: `root: "apps/web"`
  - `backend`: `root: "services/quant"`, `entrypoint: "app/main.py"`
  - Rewrites: `/api/signal/(.*)` & `/api/v1/(.*)` → `backend`; `/(.*)` → `frontend`
  - Security headers: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`
- **`render.yaml`** also exists targeting Render Free Python web service (`plan: free`) for `services/quant` — **dual hosting config** (can be kept as fallback or archived to avoid confusion).
- Notice: `apps/web/vercel.json` also exists alongside root `vercel.json`.

## 9. GitHub Configuration & Deployment Workflow
- **Remote:** `https://github.com/vijaypatel07/vijay-tradelab.git`
- **Branches:** `main` (current, synced with `origin/main` at `62a536c`), `feature/ai-stock-analyst`, `feature/phoenix-screener-ui`
- **CI Pipeline (`.github/workflows/ci.yml`):**
  - Triggers on `push` & `pull_request` to `main`
  - `quant-backend-tests`: Python 3.12, `pip install -r requirements-dev.txt`, `pytest -v tests/`
  - `web-frontend-checks`: Node 20, `npm run typecheck`, `npm test`, `npm run build`

## 10. Environment Variables & External Dependencies (Names Only)
- **Root `.env`:** `APP_ENV`, `LOG_LEVEL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`, `DATABASE_URL`, `ALLOW_LOCAL_DEV_STORE`, `LOCAL_SQLITE_PATH`, `NEXT_PUBLIC_QUANT_API_URL`, `CORS_ORIGINS`, `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET`, `UPSTOX_ACCESS_TOKEN`, `TWELVEDATA_API_KEY`, `GEMINI_API_KEY`
- **Additional in `.env.example`:** `APP_AUTH_SECRET`, `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT`
- **Frontend `apps/web/.env.local`:** `NEXT_PUBLIC_QUANT_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`

## 11. Existing Free-Tier Limitations
- **Vercel Hobby:** Ephemeral read-only filesystem (`/tmp` only), serverless function timeouts, 100 GB bandwidth/mo, non-commercial terms caveat on Hobby plan, 1-hour runtime log retention.
- **Supabase Free Tier:** 500 MB PostgreSQL storage, 50,000 MAUs, 1 GB File Storage, **project pauses after 7 days of inactivity**.
- **Market Data Free Feeds:** `yfinance` is delayed/unofficial; NSE public JSON aggressively throttles cloud IPs; TwelveData free tier has low minute/day quotas.
- **Render Free (if used):** Sleeps after 15 min idle (~30–60s cold start), ephemeral disk.
- **Gemini Free Tier:** Daily/RPM quotas apply if LLM classification is enabled.

## 12. Security Vulnerabilities & Architectural Weaknesses
1. **In-Memory Rate Limiter (`auth.py`):** `SlidingWindowRateLimiter` uses an in-memory `deque` dict. On Vercel serverless, limits reset per cold start and do not coordinate across concurrent instances.
2. **Auth UI Gap:** Google OAuth, Microsoft OAuth, and Email OTP are not wired in `AuthModal.tsx` despite Supabase supporting them.
3. **Dual Config Drift:** Root `vercel.json`, `apps/web/vercel.json`, and `render.yaml` define overlapping deployment topologies.
4. **Legacy Coexistence:** Root Streamlit app (`app.py`, `core/`, `data/paper_trader.db`) and `004_pro_terminal_and_fno.sql` F&O references sit alongside the active Next.js/FastAPI Swing & Positional app.
5. **Local Storage Dev Token:** `nse_quantlab_local_access_token` is stored in `localStorage` (standard for SPA dev/Supabase JS, though HttpOnly cookies are stronger against XSS; mitigate via strict CSP headers).
6. **Missing CSP Header:** `vercel.json` and `next.config.ts` set `nosniff`, `DENY`/`SAMEORIGIN`, and `Referrer-Policy`, but no `Content-Security-Policy` header yet.
7. **Simulated Depth & Unofficial Feeds:** `depth.py` generates simulated depth; `NSEIndiaProvider` depends on undocumented NSE endpoints that can fail in cloud regions.
8. **CI Branch Hygiene:** Direct pushes to `main` are common; enforcing PR checks via branch protection + staging/dev branch flow is recommended.

## 13. Performance & Responsive Design Issues
- **Navigation mismatch:** `AppShell.tsx` currently uses a **top navbar** rather than the requested **collapsible left sidebar** (icon-only mode + tooltips + nested navigation + persistent width/state).
- **Large table virtualization:** `Sp1ScreenerPanel.tsx` and future All-NSE-EQ screener/treemap views need pagination or virtualization for 2,000+ rows.
- **Cold-start latency:** First scan on Vercel serverless without writable SQLite cache falls back to live Yahoo batches (slower than precomputed cache).
- **Bundle & chart resizing:** Need systematic testing across `1920`, `1440`, `1366`, `1024`, `768`, `430`, and `375px` viewports, plus font-size & density controls.
- **Missing dedicated pages/modules requested:** `/treemap`, `/my-market` (or consolidated Market Intelligence tabs), `/strategy-lab` (wrapping S&P1 + S&P2 builder), standalone FII/DII Flows page, Global Indices & Macro page, and full-screen drawing tools on charts.

## 14. Existing Features Ready to Reuse
- `apps/web` design system (Light / Dark / AMOLED themes, `Plus Jakarta Sans` + `JetBrains Mono` + `Instrument Serif`, pure-CSS animations + `prefers-reduced-motion`).
- Dashboard widgets already built in `62a536c`: `MarketMoodGauge`, `MarketStoriesCarousel`, `TickerMarquee`, `SectorHeatmap`, `PositionSizeCalculator`, `StockQuickDrawer`, `GlidingTabs`, `MiniSparkline`, `PortfolioAnalyticsDonuts`.
- Complete FastAPI paper-trading engine (ledger, funds, orders, partial exits, charges simulation, reset, holdings, trade history, journal, analytics).
- Complete **S&P1** (`stock_analysis.py`, `sp1_screener.py`) and **S&P2** (`signals/` engine, backtester, universe CSVs, holiday calendar).
- TradingView Lightweight Charts component (`LightweightChart.tsx`) with EMA/SMA/BB/RSI/MACD/markers.
- Multi-user Supabase PostgreSQL schema with RLS already defined across 19 tables.

## 15. Features Requiring New Backend / Frontend Development
- **Backend:** FII/DII cash-market flow endpoint (best-effort NSE EOD + DB cache + reporting date); Global Indices & Macro endpoint (via `yfinance` index/FX/commodity tickers with clear delayed badge); News feed endpoint (RSS/Google News/NSE announcements with source/link/timestamp); Swing & Positional multi-condition AND/OR saved screener presets API; Sector rotation / Follow-the-Money aggregation endpoint; Treemap universe-filtered endpoint with market-cap weights; Live Events (EOD crossover/breakout/52W high-low) detector; Custom Strategy Lab JSON config persistence for S&P1/S&P2 user overrides; Distributed rate limiting (optional, e.g., Upstash Redis free tier if traffic grows).
- **Frontend:** Collapsible icon-only left sidebar matching exact nav hierarchy (`Home`, `Swing Screener`, `Positional Signals`, `Markets`, `Charts`, `Backtest`, `Trade Lab`, `Watchlist`, `Scanner & Alerts`, `My Holdings`, `Trade History`, `Journal`, `Analytics`, `Treemap`, `Strategy Lab`, `My Market`, `Profile`, `Settings` last); AuthModal upgrade (Google, Microsoft, Email OTP); Dedicated `Treemap`, `Strategy Lab`, `My Market`, `FII/DII`, `Global Indices & Macro` pages; Animated `Money Flow` & `Fastest Movers` hover-pause bands + `Follow the Money` drilldown; Chart drawing tools, Supertrend/ADX overlays & full-screen layout saving; Font-size/density/sidebar-width preferences.

---

## Infrastructure Feasibility Report (A / B / C / D / E Matrix)

**Legend:**
- **A:** Available with existing infrastructure (₹0)
- **B:** Possible using existing free-tier services (₹0)
- **C:** Requires a new free-tier service (₹0)
- **D:** Requires paid infrastructure or licensed data
- **E:** Technically unavailable without an authorized data source

| Feature | Class | Details (For C/D/E: Why, Free Alt, Cost ₹/mo, Postpone?, Without It) |
|---|---|---|
| Collapsible left sidebar, branding, themes (Light/Dark/AMOLED), responsive breakpoints | **A** | Ready in Next.js + Tailwind + `WorkspaceContext`. |
| Paper trading (Trade Lab, ₹5,00,000 start, partial exits, charges, reset) | **A** | Already implemented in FastAPI + PostgreSQL/SQLite; enforce ₹5L default & UI polish. |
| S&P1 & S&P2 screeners & backtesting | **A** | Both engines already exist in repo; wrap in Strategy Lab UI without inventing rules. |
| Watchlists, Holdings, Trade History, Journal, Analytics | **A** | Schema, RLS, API routes, and pages already exist. |
| Market Pulse (NIFTY 50, BANKNIFTY, SENSEX, INDIA VIX, Gold INR) — delayed/EOD | **B** | Supported via `yfinance` (`^NSEI`, `^NSEBANK`, `^BSESN`, `^INDIAVIX`, `GC=F`/INR) + TTL caching. |
| Google OAuth, Microsoft OAuth, Email OTP, Password Reset | **B** | Built into Supabase Auth free tier (requires OAuth app setup in Google/Azure consoles + Supabase Dashboard config). |
| Per-user cloud workspace + RLS + journal screenshots | **B** | Supabase PostgreSQL (500 MB) + Storage (1 GB) free tier already provisioned in migrations `001`–`005`. |
| Sector Heatmap / Treemap (6 NSE universes, EOD % change) | **B** | Existing NSE CSVs + cached daily OHLCV. Note: exact free-float market-cap weights need Yahoo `marketCap` best-effort fetch or equal/turnover weighting fallback. |
| Swing/Positional Screeners (EMA, RSI, MACD, ADX, RS, 52W, Stage analysis) | **A** | Computed locally from OHLCV using `pandas`/`numpy`. |
| Global Indices & Macro (S&P 500, NASDAQ, Dow, FTSE, DAX, Nikkei, Hang Seng, DXY, USD/INR, Crude, Gold, US 10Y) | **B** | `yfinance` tickers delayed 15–20 min; cache 15 min in DB/memory. |
| Market News (Google News RSS + NSE public announcements) | **B** | Already partially built in `services/quant/context/news.py`; strictly cite publisher link & timestamp. |
| FII / DII Cash-Market Flows (EOD provisional) | **B** | Fetch NSE EOD provisional report where reachable + cache in DB; mark clearly as provisional/EOD. **Fallback:** manual CSV import or "Unavailable" badge when NSE throttles cloud IPs. |
| Charts (Candlestick, Line, Volume, EMA, SMA, BB, RSI, MACD, Supertrend, ADX, D/W/M) | **A** | TradingView Lightweight Charts (Apache-2.0); add Supertrend/ADX overlays + local/DB drawing annotations. |
| Distributed API Rate Limiting | **C** | **Why:** Current in-memory limiter resets across serverless instances. **Free alt:** Upstash Redis free tier (10k cmds/day) or Supabase counter table. **Cost:** ₹0 (free tier). **Postpone?** Yes, until public launch. **Without it:** Best-effort in-memory limiting per instance. |
| Automated Daily EOD Precompute (scheduled nifty 500 scan) | **C** | **Why:** Keeps Vercel screener instant & avoids timeouts. **Free alt:** GitHub Actions scheduled cron (`schedule`) committing/pushing snapshot to Supabase Postgres. **Cost:** ₹0 (within 2,000 free CI mins/mo for private repos, unlimited public). **Postpone?** No — high value for Milestone 3/4. **Without it:** On-demand live Yahoo scans (slower). |
| Custom transactional Email OTP deliverability at scale | **C** | **Why:** Supabase built-in SMTP is rate-limited (few emails/hr). **Free alt:** Resend / Brevo free tier (3,000 emails/mo) plugged into Supabase custom SMTP. **Cost:** ₹0. **Postpone?** Yes, during dev/personal use. **Without it:** Supabase default SMTP works for small testing. |
| Official Tickertape Market Mood Index (MMI) API | **E** | **Why:** Tickertape MMI is proprietary with no free public commercial API. **Free alt:** Keep our own deterministic **Market Mood Index** (computed from breadth, index momentum, VIX, and 52W highs/lows — clearly labeled as Vijay TradeLab Score). **Cost:** N/A (custom license). **Postpone?** Yes. **Without it:** Custom deterministic gauge already works. |
| Real-time Tick-by-Tick NSE/BSE Live WebSocket Prices | **D** | **Why:** Free endpoints (`yfinance`, NSE JSON) are delayed/rate-limited. **Free alt:** Personal broker API token (Angel One SmartAPI / Upstox — personal non-redistributable use only). **Cost:** ₹500–₹2,000+/mo (retail broker API) or ₹50,000+/mo (authorized NSE redistribution feed). **Postpone?** Yes — Swing & Positional trading works well on EOD/delayed data. **Without it:** Latest-close / delayed prices with explicit badges. |
| Survivorship-Free Historical Universe & Point-in-Time Fundamentals | **D** | **Why:** Free CSVs reflect current Nifty constituents; Yahoo fundamentals lack historical point-in-time snapshots. **Free alt:** Current NSE CSVs with explicit survivorship-bias warning in backtest reports. **Cost:** ₹15,000–₹75,000+/mo (CMIE/Ace Equity/commercial data). **Postpone?** Yes. **Without it:** Current-constituent backtests with clear disclosure. |
| Licensed Commercial Redistribution of Live News / Exchange Data | **D** | **Why:** Required before monetizing or redistributing real-time data to public users. **Free alt:** Keep platform personal/educational with links to original publishers and delayed/EOD data. **Cost:** Custom enterprise licensing. **Postpone?** Yes, until commercial launch. **Without it:** Personal research workspace works fully. |
| Always-on Backend + Non-Pausing Database (for public 24/7 traffic) | **D** | **Why:** Supabase Free pauses after 7d idle; Vercel Hobby is non-commercial. **Free alt:** Periodic GitHub Actions keep-alive ping (note: check terms) + Supabase Free / Vercel Hobby for personal use. **Cost:** Vercel Pro ~₹1,700/mo ($20) + Supabase Pro ~₹2,100/mo ($25). **Postpone?** Yes, until scaling past personal use. **Without it:** ₹0 personal/small-group deployment works today. |
