# Security & Quantitative QA Audit Checklist — NSE QuantLab

> **Audit Scope:** Static inspection and test-suite authoring across `supabase/migrations/001_initial_schema.sql`, `services/quant/app/`, `apps/web/src/`, and automated verification suites in `services/quant/tests/` and `apps/web/tests/`.
> **Execution Notice:** No test runners (`pytest`, `vitest`, `tsc`, `next build`) were executed in this environment; verify locally or via `.github/workflows/ci.yml` using the exact commands in Section 7.

---

## 1. Supabase PostgreSQL Row-Level Security (RLS) & Storage Audit

Verified in `supabase/migrations/001_initial_schema.sql`:

| # | Table / Resource | RLS / Policy Status | Policy Name(s) | Isolation Rule |
| :- | :--- | :--- | :--- | :--- |
| 1 | `public.profiles` | Enabled | `profiles_self_all` | `auth.uid() = id` |
| 2 | `public.portfolios` | Enabled | `portfolios_owner_all` | `auth.uid() = user_id` |
| 3 | `public.funds_ledger` | Enabled (Append-Only) | `funds_ledger_owner_select`, `funds_ledger_owner_insert` | `auth.uid() = user_id` (no client `UPDATE`/`DELETE`) |
| 4 | `public.strategies` | Enabled | `strategies_owner_all` | `auth.uid() = user_id` |
| 5 | `public.orders` | Enabled | `orders_owner_all` | `auth.uid() = user_id` |
| 6 | `public.executions` | Enabled (Immutable) | `executions_owner_select`, `executions_owner_insert` | `auth.uid() = user_id` (no client `UPDATE`/`DELETE`) |
| 7 | `public.positions` | Enabled | `positions_owner_all` | `auth.uid() = user_id` |
| 8 | `public.journal_entries` | Enabled | `journal_owner_all` | `auth.uid() = user_id` |
| 9 | `public.backtest_runs` | Enabled | `backtest_runs_owner_all` | `auth.uid() = user_id` |
| 10 | `public.backtest_trades` | Enabled | `backtest_trades_owner_all` | `auth.uid() = user_id` |
| 11 | `public.watchlists` | Enabled | `watchlists_owner_all` | `auth.uid() = user_id` |
| 12 | `public.watchlist_items` | Enabled | `watchlist_items_owner_all` | `auth.uid() = user_id` |
| 13 | `public.price_alerts` | Enabled | `price_alerts_owner_all` | `auth.uid() = user_id` |
| 14 | `public.market_bars_cache` | Enabled (Read-Only) | `market_bars_authenticated_read` | `SELECT TO authenticated USING (true)` (writes via server/service role) |
| 15 | Storage bucket `journal-screenshots` | Private (`public = FALSE`) | `journal_screenshots_owner_all` | `(storage.foldername(name))[1] = auth.uid()::text` |

- [x] **All 14 tables** have `ALTER TABLE ... ENABLE ROW LEVEL SECURITY`.
- [x] **Immutable audit tables** (`funds_ledger`, `executions`) restrict client RLS policies to `SELECT` and `INSERT` only.
- [x] **Screenshot Storage path prefix** in `apps/web/src/lib/supabase.ts` (`uploadJournalScreenshot`) formats object keys as `${userId}/${entryId}/${Date.now()}_${safeName}`, matching the `(storage.foldername(name))[1] = auth.uid()::text` RLS folder guard.
- [x] **Trigger safety:** `public.handle_new_user()` uses `SECURITY DEFINER` with explicit `SET search_path = public` and `ON CONFLICT (id) DO NOTHING`.

---

## 2. Authentication, Secrets & Production Fail-Closed Controls

Verified in `services/quant/app/core/config.py`, `services/quant/app/core/auth.py`, `services/quant/app/db/repository.py`, and `.env.example`:

- [x] **Production fail-closed startup:** `get_settings()` raises `RuntimeError` whenever production is detected (`APP_ENV=production` or `VERCEL_ENV=production`) and `DATABASE_URL` is unset, or both `SUPABASE_JWT_SECRET` and `APP_AUTH_SECRET` are unset. `TradingRepository.from_settings()` also raises `RuntimeError` if `DATABASE_URL` is empty when production is active or `ALLOW_LOCAL_DEV_STORE=false`.
- [x] **JWT verification (`get_current_user` / `verify_supabase_jwt`):**
  - Verifies HS256 signature with `SUPABASE_JWT_SECRET` (or Supabase `/auth/v1/user` when secret is omitted in dev), validates `aud == "authenticated"` when present, and derives `AuthenticatedUser.id` strictly from the verified `sub` claim.
  - Rejects missing `Authorization: Bearer <token>`, malformed headers, expired tokens, wrong audiences, and tampered signatures with HTTP `401 Unauthorized`.
- [x] **Sandbox header restriction:** `X-Dev-User-Id` is accepted **only** when `not settings.is_production and settings.allow_local_dev_store and not settings.supabase_jwt_secret.strip()`, and is capped at 128 characters. Setting `SUPABASE_JWT_SECRET` or `APP_ENV=production` immediately disables `X-Dev-User-Id`.
- [x] **Server-side-only broker & AI keys:** `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET`, `UPSTOX_ACCESS_TOKEN`, `TWELVEDATA_API_KEY`, `GEMINI_API_KEY`, `SUPABASE_JWT_SECRET`, and `DATABASE_URL` reside solely in FastAPI `Settings` (`services/quant/app/core/config.py`) and are never prefixed with `NEXT_PUBLIC_`.
- [x] **Cross-user isolation in Repository & API:** Every portfolio, order, execution, position, ledger, strategy, journal, backtest, watchlist, and alert query filters by `user_id` (`AND user_id = %s`) and raises `NotFoundError` (HTTP `404`) when User B queries User A's resource IDs.
- [x] **Operational note for Supabase JWKS upgrades:** `verify_supabase_jwt()` currently decodes with `algorithms=["HS256"]`. Ensure your Supabase project's HS256 JWT secret is populated in `SUPABASE_JWT_SECRET` for production deployments.

---

## 3. Financial Math, Idempotency & Accounting Integrity

Verified in `services/quant/app/quant/charges.py`, `risk.py`, `metrics.py`, `services/execution.py`, `schemas/`, and `apps/web/src/lib/format.ts`:

- [x] **Zero float money math:** All prices, quantities, fees, and P&L use PostgreSQL `NUMERIC(18, 4)` and Python `Decimal` with explicit `ROUND_HALF_UP` quantization (`0.01` for INR cash/fees, `0.0001` for fill prices/quantities).
- [x] **Exact NSE fee regimes (`calculate_order_charges`):**
  - `NSE_CNC` (Delivery): `₹0` brokerage, `0.1%` STT (buy + sell), `0.015%` stamp duty (buy only), `0.00297%` NSE txn fee, `0.0002%` SEBI/IPFT, `18%` GST on `(brokerage + exchange + sebi)`.
  - `NSE_MIS` (Intraday): `min(₹20.00, 0.03%)` brokerage per order, `0.025%` STT (sell only), `0.003%` stamp duty (buy only), `0.00297%` NSE txn fee, `0.0002%` SEBI/IPFT, `18%` GST.
  - `RAW`: `₹0.00` brokerage and statutory taxes (optional modeled slippage tracked transparently).
- [x] **Directional slippage (`apply_slippage`):** Adverse upward price impact on `BUY` (`ref + slip`), adverse downward impact on `SELL` (`max(0.0001, ref - slip)`).
- [x] **Order idempotency & race safety:**
  - `orders` enforces `UNIQUE (portfolio_id, idempotency_key)` in both PostgreSQL and SQLite schemas.
  - `PaperExecutionService.place_order()` checks `tx_get_order_by_idempotency()` inside serialized `BEGIN IMMEDIATE` (SQLite) / `FOR UPDATE` (Postgres) transactions, preventing double fills and double cash debits under concurrent retries.
- [x] **Server-derived financial fields:** Request schemas (`PortfolioCreateRequest`, `OrderPlaceRequest`, `JournalEntryCreateRequest`) do not trust client-supplied `user_id`, `cash_balance`, `total_charges`, or execution `realized_net_pnl` on order placement.
- [x] **Portfolio cash & cost-basis accounting invariant:** Across deposits, withdrawals, scale-in BUYs, partial fills (`max_fill_pct`), partial SELLs, and full exits:
  $$\text{initial\_capital} + \text{deposits} - \text{withdrawals} + \sum \text{realized\_net\_pnl} - \text{open\_cost} - \text{open\_buy\_fees} = \text{cash\_balance}$$
- [x] **Zero-loss & zero-variance metric safety:** `compute_performance_metrics()` returns `profit_factor = None` when `gross_loss == 0 and gross_profit > 0`, `Decimal("0.00")` on zero trades, and `Decimal("0.0000")` for Sharpe/Sortino when fewer than 2 returns exist or standard/downside deviation is zero.
- [x] **Pre-trade risk guards:** `evaluate_pretrade_risk()` and frontend `validateOrderInput()` / `calculateRiskPositionQty()` enforce positive quantities, directional stop-loss/target sanity, daily loss breach alerts, sector concentration alerts, and 3+ consecutive loss tilt alerts.

---

## 4. Market Data Provenance, Look-Ahead & Survivorship Protections

Verified in `services/quant/app/market_data/`, `services/quant/app/quant/backtester.py`, and `services/quant/app/services/assistant.py`:

- [x] **Zero fabricated quotes in runtime code:** `MarketDataService` resolves feeds strictly in priority order (`AngelOneSmartAPIProvider` → `UpstoxProvider` → `TwelveDataProvider` → `YFinanceProvider` → `market_bars_cache` / stale cache). If all providers and caches fail, `MarketDataUnavailableError` triggers HTTP `503` with `{"code": "MARKET_DATA_UNAVAILABLE"}` via `app/main.py` without mutating orders or balances.
- [x] **Explicit test-only fixtures:** `FakeMarketDataService` and `UnavailableMarketDataService` are isolated inside `services/quant/tests/conftest.py` and never imported by `app/`.
- [x] **Strict look-ahead bias prevention (`run_backtest`):**
  - Indicators (`compute_sma`, `compute_ema`, `compute_rsi`, `compute_macd`) are strictly causal.
  - Signal loop iterates `for t in range(len(timeline) - 1)`, passing only `sym_bars[sym][:k + 1]` and `_slice_causal_indicators(..., k + 1)` to `evaluate_strategy_signal()`.
  - Orders signaled at bar `t` execute strictly at `bars[t + 1].open` + slippage + NSE statutory charges; intra-bar stop-loss vs target checks evaluate stop-loss conservatively first.
- [x] **Out-of-sample, regime & survivorship disclosures:** Every `BacktestRunResult` partitions `IN_SAMPLE` vs `OUT_OF_SAMPLE` metrics, computes `BULL` / `BEAR` / `SIDEWAYS` regime breakdowns, and persists `UNIVERSE_CAVEAT` warning users about delisted/suspended ticker survivorship bias.
- [x] **Grounded AI Research Assistant (`GroundedAIAssistant`):** Strictly read-only DB analysis over `orders`, `executions`, `journal_entries`, `strategies`, and `backtest_runs` scoped to `user_id`, returning verified `cited_order_ids` and `cited_journal_ids`.

---

## 5. Open-Source Attribution & Virtual Simulation Boundary

- [x] **Virtual simulation disclaimer:** Displayed in `HealthStatus.disclaimer`, `AppShell` header/footer (`VIRTUAL PAPER TRADING · ₹0 REAL MONEY`), and `Settings` page. No real-money deposits or live broker order-routing endpoints exist.
- [x] **TradingView Lightweight Charts™ (Apache-2.0):** `PriceChart` and `EquityCurveChart` in `apps/web/src/components/LightweightChart.tsx` enable `layout.attributionLogo: true`, `AppShell.tsx` footer retains the clickable TradingView Lightweight Charts™ link, and `apps/web/src/app/settings/page.tsx` (`#licenses`) documents Apache-2.0 copyright notice.

---

## 6. Automated Test Inventory

| Test File | Coverage |
| :--- | :--- |
| `services/quant/tests/conftest.py` | Test-only `FakeMarketDataService`, `UnavailableMarketDataService`, isolated SQLite `TradingRepository`, FastAPI `TestClient` |
| `services/quant/tests/test_financial_math.py` | Exact `Decimal` `NSE_CNC`, `NSE_MIS` (₹20 cap & ₹150–₹200 small tickets), `RAW`, `apply_slippage`, `compute_performance_metrics` hand-calculated & zero-loss/zero-variance fixtures, `risk.py` sizing & tilt/sector/daily-loss alerts |
| `services/quant/tests/test_backtester_lookahead.py` | 120-bar Look-Ahead Bias Sentinel (`T=80` vs post-`T` +80%/-60% shocks), causal signal invariance across all 4 strategy templates, `bars[t+1].open` execution + charges, IS/OOS split, regime breakdown sum, survivorship `universe_caveat` |
| `services/quant/tests/test_execution_security.py` | Sequential & `ThreadPoolExecutor` concurrent idempotency, multi-leg scale-in/partial-fill/partial-sell/full-exit accounting identity, resting `LIMIT` evaluation, cross-user isolation & JSON spoof protection, production fail-closed & JWT `401` enforcement, `503 MARKET_DATA_UNAVAILABLE` provenance |
| `apps/web/tests/order_validation.test.ts` | `toNum`, `formatINR` (`en-IN` grouping), `formatSignedINR`, `formatCompactINR`, `formatPct`, `validateOrderInput`, `calculateRiskPositionQty`, `calculateRiskReward`, `csvEscape`, `generateIdempotencyKey` |

---

## 7. Beginner Verification Steps (Local Windows PowerShell)

Run these commands locally after installing Python 3.12+ and Node.js 20+ to verify all tests and builds pass cleanly:

### A. Backend Financial, Backtester & Security Tests (`pytest`)
```powershell
cd C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader\services\quant
python -m venv .venv_quant
.\.venv_quant\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -v tests/
```
**Expected result:** All tests in `test_financial_math.py`, `test_backtester_lookahead.py`, and `test_execution_security.py` pass with `0` failures and zero network calls.

### B. Frontend Typecheck, Vitest Unit Suite & Production Build
```powershell
cd C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader\apps\web
npm install
npm run typecheck
npm test
npm run build
```
**Expected result:** `tsc --noEmit` exits `0`, `vitest run` passes all cases in `apps/web/tests/order_validation.test.ts`, and `next build` succeeds cleanly.

### C. Manual Live Smoke Check (Optional, Local Sandbox)
1. Start FastAPI: `uvicorn app.main:app --reload --port 8000` (from `services/quant`).
2. Start Next.js: `npm run dev` (from `apps/web`).
3. Visit `http://127.0.0.1:3000/settings` and confirm `Quant Engine Runtime Status` reports `status: ok`, `db_mode: LOCAL_SQLITE`, and active market providers.
4. Before deploying to production, verify `DATABASE_URL` and one of `SUPABASE_JWT_SECRET` or `APP_AUTH_SECRET` are set in the hosting provider, set `ALLOW_LOCAL_DEV_STORE=false`, and execute the applicable Supabase migrations when using Supabase.
