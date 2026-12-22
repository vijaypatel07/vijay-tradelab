# FEATURE_API_DB_MAP.md — Vijay TradeLab

> Complete mapping of every **Vijay TradeLab** feature to its live **Frontend Route**, **FastAPI Endpoint**, **Supabase PostgreSQL Table**, **Auth/RLS Posture**, and **Caching Layer**.  
> **Single Production Database & Auth:** Supabase (`ulruhbargcrcmklatibg`, `ap-south-1` Mumbai, PG `17.12`, 19 tables, RLS enabled on 100%).

| Feature | Frontend Route | FastAPI Endpoint(s) | Postgres Table(s) | Auth / RLS | Caching Layer |
|---|---|---|---|---|---|
| **Auth & Single Sign-On** (Google, Microsoft, Email/OTP, Reset) | `AuthModal.tsx` | `/api/v1/auth/*`, `/api/v1/profile/settings` | `auth.users`, `public.profiles`, `local_accounts`, `audit_logs` | Supabase Auth (`GET /auth/v1/user`) or `ACCOUNT_JWT` (PBKDF2-SHA256) | No cache |
| **Per-User Workspace Settings & Theme** | `/settings` | `GET/PATCH /api/v1/profile/settings`, `GET /api/v1/account/export` | `public.profiles` (`preferences_json`) | JWT required · RLS `profiles_self_all` (`auth.uid() = id`) | No cache |
| **Market Pulse & Index Cards** | `/` | `GET /api/v1/market/overview`, `/market/status`, `/market/global-macro` | `market_bars_cache` (optional bar store) | Public read-only (zero user data) | Vercel Edge `s-maxage=60` / `300` + TTL memory |
| **Live Quote & Batch Quotes** | `/`, `/markets`, `/chart`, `/desk` | `GET /api/v1/market/quote/{sym}`, `GET /api/v1/market/quotes` | `market_bars_cache` | Public read-only | Vercel Edge `s-maxage=30` + TTL memory |
| **Interactive Charts** (Candles, EMA/SMA/BB/Supertrend/RSI/MACD/ADX, Drawing lines) | `/chart` | `GET /api/v1/market/candles/{sym}` | `market_bars_cache` (H-lines in `localStorage`) | Public read-only | Vercel Edge `s-maxage=300` |
| **FII / DII Flows** | `/`, `/my-market` | `GET /api/v1/market/fii-dii` | In-memory TTL (NSE `nseindia.in` provisional EOD) | Public read-only | Vercel Edge `s-maxage=900` |
| **Global Indices & Macro + Gold INR** | `/`, `/my-market` | `GET /api/v1/market/global-macro` | In-memory TTL (`yfinance` delayed) | Public read-only | Vercel Edge `s-maxage=300` |
| **Live Market & Stock News** | `/`, `/my-market` | `GET /api/v1/market/news` | In-memory TTL (Google News RSS) | Public read-only | Vercel Edge `s-maxage=300` |
| **Money Flow, Fastest Movers & Follow the Money** | `/`, `/my-market` | Uses `/market/overview` + `/ai/sp1-screener` | `signal_universe_snapshots` | Public read-only | Edge CDN + Postgres EOD snapshot |
| **S&P1 Swing & Positional Screener** | `/sp1`, `/treemap`, `/` | `POST /api/v1/ai/sp1-screener` | `public.signal_universe_snapshots` (daily GitHub Actions cron) | Public read-only · IP rate limited (`60/min`) | **Postgres snapshot (`X-VTL-Cache: POSTGRES_SNAPSHOT`)** + live fallback |
| **S&P2 Deterministic Rule Signals** | `/sp2`, `/chart` | `GET /api/signal/*` | `public.signal_snapshots`, `public.signal_universe_snapshots` | Protected / server-only RLS | Memory + Postgres forward log |
| **Custom Scanner & Saved Screens** | `/scanner` | `POST /api/v1/scanner/run` | `market_bars_cache` (AND/OR presets in `localStorage`) | JWT required | Memory cache |
| **Price & Indicator Alerts** | `/scanner` | `GET/POST/DELETE /api/v1/alerts`, `POST /alerts/evaluate` | `public.price_alerts` | JWT required · RLS `price_alerts_owner_all` | No cache |
| **Watchlists** | `/watchlist`, `/chart` | `GET/POST/PATCH/DELETE /api/v1/watchlists`, `/items`, `/reorder` | `public.watchlists`, `public.watchlist_items` | JWT required · RLS owner-only | No cache |
| **Trade Lab (Paper Trading, ₹5,00,000 Default)** | `/desk`, `/holdings`, `/history` | `/portfolios`, `/funds`, `/orders/preview`, `/orders`, `/orders/{id}/cancel`, `/process-resting`, `/trades`, `/reset` | `public.portfolios`, `public.funds_ledger`, `public.orders`, `public.executions`, `public.positions` | JWT required · RLS owner-only · Idempotency keys · No negative cash (`CHECK >= 0`) | No cache (strict transactional consistency) |
| **Trade Journal & Screenshots** | `/journal` | `GET/POST/PATCH/DELETE /api/v1/journal` | `public.journal_entries` + Storage `journal-screenshots` | JWT required · RLS owner-only | No cache |
| **Strategy Playbooks & Strategy Lab** | `/strategy-lab`, `/journal` | `GET/POST/PATCH/DELETE /api/v1/strategies` | `public.strategies` (override sandbox in `localStorage`) | JWT required · RLS owner-only | No cache |
| **Backtesting & Portfolio Analytics** | `/backtest`, `/analytics` | `POST /api/v1/backtests/run`, `GET/DELETE /backtests`, `GET /analytics/{pid}` | `public.backtest_runs`, `public.backtest_trades`, `executions` | JWT required · RLS owner-only | No cache |
| **Health & Telemetry** | System | `GET /api/v1/health`, `GET /api/v1/system/telemetry` | `SELECT 1` probe + row counts | `/health` public · `/telemetry` JWT | No cache |
