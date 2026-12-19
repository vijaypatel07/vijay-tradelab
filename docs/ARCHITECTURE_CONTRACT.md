# Architecture & API Contract — NSE QuantLab

This document defines the strict boundary and data contract shared across all specialist modules so Frontend, Backend, Market Data, Quantitative Research, and QA never drift.

## 1. Confirmed Scope
- **Markets:** Indian Equities (`NSE` default, `BSE` supported; tickers use NSE base symbol e.g. `RELIANCE`, `TCS`, `INFY`, `HDFCBANK`, mapped to `.NS`/broker tokens inside the Market Data layer).
- **Segments:**
  - `CNC` (`NSE_CNC` Equity Delivery / Investing — 0 brokerage in standard discount model, 0.1% STT buy+sell, 0.015% buy stamp, NSE exchange + SEBI + 18% GST)
  - `MIS` (`NSE_MIS` Intraday Equity — `min(₹20, 0.03%)` brokerage per order, 0.025% STT sell only, 0.003% buy stamp, NSE exchange + SEBI + 18% GST)
  - `RAW` (Zero brokerage/fee pure mathematical strategy isolation mode)
- **Market Data Hierarchy (Zero Fabricated Prices):**
  1. **Live Broker Feeds (₹0 API with personal demat):** `AngelOneSmartAPIProvider` (`ANGEL_SMARTAPI`) or `UpstoxProvider` (`UPSTOX_V2`) -> returns freshness `LIVE` when configured & market open.
  2. **Secondary Free API:** `TwelveDataProvider` (`TWELVE_DATA`) -> returns `DELAYED` when `TWELVEDATA_API_KEY` is configured.
  3. **Zero-Key Free NSE Daily Fallback:** `NSEIndiaProvider` (`NSE_INDIA`) -> returns delayed quotes and daily historical candles using NSE's public endpoints; intraday history requires a configured broker or Twelve Data. Responses are cached as OHLCV bars.
  - If all providers fail or rate-limit and no cached bar exists, the API returns structured `503 SERVICE_UNAVAILABLE` (`MARKET_DATA_UNAVAILABLE`) and **never generates synthetic/random prices**.

## 2. Authentication & Security Contract
- Every `/api/v1/*` request requires `Authorization: Bearer <supabase_jwt>` in production.
- FastAPI verifies the HS256/RS256 JWT via `SUPABASE_JWT_SECRET` (or Supabase `/auth/v1/user` fallback) and derives `user_id` strictly from the verified token — **never trusting `user_id`, `cash_balance`, `fees`, or `pnl` from request JSON**.
- When `APP_ENV=development` and `ALLOW_LOCAL_DEV_STORE=true` without `SUPABASE_JWT_SECRET`, local dev requests use header `X-Dev-User-Id` (default deterministic demo UUID) strictly for offline evaluation, visibly flagged in `/api/v1/health`.

## 3. REST API Contract (`/api/v1`)

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/health` | `GET` | Service status, DB mode (`POSTGRES` / `LOCAL_SQLITE`), active data providers, freshness capability |
| `/market/quote/{symbol}` | `GET` | Latest quote with `price`, `prev_close`, `change_pct`, `day_high`, `day_low`, `volume`, `source`, `freshness_tier`, `quote_ts` |
| `/market/candles/{symbol}` | `GET` | OHLCV array (`timeframe`: `5m`, `15m`, `1h`, `1d`; `bars`: `60..1000`), EMA20, RSI14, MACD summary, `source`, `freshness_tier`. NSE-only free fallback provides daily bars; intraday requires an enabled broker or Twelve Data provider. |
| `/market/search` | `GET` | Search NSE catalog symbols + sector tags (`q=`) |
| `/market/provider-status` | `GET` | Shows configured vs unconfigured status of Angel One SmartAPI, Upstox, Twelve Data, and NSE's public feed |
| `/portfolios` | `GET`, `POST` | List/create virtual portfolios (`name`, `initial_capital`, `charge_profile`, `max_trade_risk_pct`, `daily_loss_limit_pct`) |
| `/portfolios/{id}/summary` | `GET` | Portfolio valuation: `cash_balance`, `invested_cost`, `market_value`, `unrealized_pnl`, `realized_pnl`, `equity`, `daily_pnl`, `positions[]`, `open_orders[]`, `risk_alerts[]` |
| `/portfolios/{id}/funds` | `POST`, `GET` | Deposit/withdraw virtual cash + immutable `funds_ledger` |
| `/orders/preview` | `POST` | Exact Decimal fee breakdown (`brokerage`, `stt`, `exchange_fee`, `sebi_fee`, `stamp_duty`, `gst`, `slippage`, `total_charges`), estimated capital needed, and risk-guard warnings |
| `/orders` | `POST`, `GET` | Place idempotent paper order (`idempotency_key` required!). Supports `MARKET`, `LIMIT`, `STOP` + partial fills (`max_fill_pct`) + optional initial journal thesis attachment |
| `/orders/{id}/cancel` | `POST` | Cancel `OPEN` or `PARTIAL` resting order |
| `/orders/process-resting` | `POST` | Evaluate resting `LIMIT`/`STOP` orders against latest verified market bars |
| `/strategies` | `GET`, `POST` | CRUD strategy playbooks |
| `/journal` | `GET`, `POST`, `PATCH` | Trade journal log + pre/post reflection + mistake tags + conviction (`1..5`) + screenshot object keys |
| `/analytics/{portfolio_id}` | `GET` | Win rate, profit factor, expectancy, Sharpe, Sortino, max drawdown, equity curve, R-multiples, sector exposure, AI grounded research summary |
| `/backtests/run` | `POST` | Run look-ahead-free historical backtest (`strategy_template`: `EMA_CROSS` / `RSI_MEAN_REVERSION` / `MACD_TREND` / `ORB_BREAKOUT`), In-Sample vs Out-of-Sample split, NSE fees + slippage, saves to `backtest_runs` + `backtest_trades` |
| `/backtests` & `/backtests/{id}` | `GET` | List past backtest runs & inspect full equity curve + regime breakdown + Strategy A vs B comparison |
| `/scanner/run` | `POST` | Scan NSE universe by RSI, MACD cross, EMA20/50 trend, Relative Volume |
| `/watchlists` & `/alerts` | `GET`, `POST`, `DELETE` | Watchlists & price/RSI alert evaluation |
| `/ai-assistant/query` | `POST` | Read-only grounded research query over user's actual orders, journal mistakes, and backtests (cites DB IDs, zero invented metrics) |
| `/ai/stock-analysis` | `POST` | AI Stock Analyst for NSE/BSE equities: scores daily technicals, Yahoo Finance fundamentals, free news headline sentiment + mood proxies, and returns two suggestions — Swing (3–15 trading days) and Positional (3–12 months) — with verdict (`FAVORABLE`/`WAIT`/`NOT_FAVORABLE`), confidence, entry zone, stop-loss, targets, risk-reward, reasons/risks and sources. Deterministic engine works at ₹0; optional `GEMINI_API_KEY` only polishes narrative summaries grounded in the computed numbers. Rejects index symbols. |
| `/auth/register`, `/auth/login`, `/auth/accounts` | `POST`, `GET` | Dedicated local multi-user account creation (PBKDF2 password hashing + HS256 JWT + starter portfolio), login, and safe non-secret account list (Supabase Auth used in cloud mode) |
| `/profile/settings` | `GET`, `PATCH` | Read & persist per-user saved workspace settings (`tab_order`, `hidden_tabs`, `pinned_symbol_tabs`, `desk_panel_order`, `overview_panel_order`, `nav_layout`, `theme`, trading defaults) |
