# QA_SECURITY_REPORT.md — Independent QA & Security Audit

> **Audit Date:** 2026-12-23  
> **Target:** Vijay TradeLab (`main` · https://vjtradelabs.vercel.app)  
> **Scope:** Full backend tests, frontend typecheck/tests/build, live production API & security header smoke tests, Supabase RLS & advisor checks, code security scan, and real bug fixes.  
> **Policy:** No incomplete feature is marked complete.

---

## 1. Executive Test Results

| Suite | Result | Details |
|---|---|---|
| **Backend `pytest tests/`** | **PASS (271 / 271)** | All 28 test files passed in `32.50s` (auth, execution, security, indicators, strategies, no-look-ahead, costs, reporting, intelligence, screener). 1 minor Starlette `httpx` deprecation warning. |
| **Frontend `npx tsc --noEmit`** | **PASS (0 errors)** | Strict TypeScript clean. |
| **Frontend `npx vitest run`** | **PASS (10 / 10 files · 57 / 57 tests)** | Format, validation, popover, workspace prefs, SignalCard, AI report, help tips. |
| **Frontend `npm run build`** | **PASS (23 / 23 pages)** | All App Router static routes compiled cleanly (unused warnings in `holdings/page.tsx` fixed below). |
| **Supabase Security Advisor (`get_advisors`)** | **PASS (1 WARN · 5 INFO)** | 19/19 tables have **RLS enabled**. Zero SQL injection / exposed `SECURITY DEFINER` RPCs. **1 WARN:** `auth_leaked_password_protection` disabled (see Open Items). |
| **Live Production Auth Gate** | **PASS** | `GET /api/v1/portfolios` without Bearer token returned **`401`**. |
| **Live Production Security Headers** | **PASS** | Frontend `/` returns `200`, `CSP=True`, `X-Frame-Options=SAMEORIGIN`, `X-Content-Type-Options=nosniff`. Backend returns `HSTS max-age=63072000; includeSubDomains; preload`, `Permissions-Policy`, `Referrer-Policy`, `X-Frame-Options=DENY`, `X-Content-Type-Options=nosniff`. |
| **Live Market Data & Timestamps** | **PASS** | `bom1` Mumbai Edge hit confirmed (`X-Vercel-Cache: HIT`, `X-Vercel-Id: bom1::bom1`). `/market/global-macro`: `DELAYED`, **15/15 items available**. `/market/fii-dii`: `PROVISIONAL_EOD`, `22-Dec-2026`, `OK`. `/market/news`: `OK`, live RSS items. |
| **Frontend XSS / Code-Exec Scan** | **PASS** | Zero matches for `dangerouslySetInnerHTML`, `eval(`, or `new Function`. |

---

## 2. Real Bugs Found & Fixed During This Audit

1. **Non-equity & dummy placeholder tickers polluting Vercel error logs (`sp1_screener.py`):**
   - *Finding:* `BAGMANE` (`series=RR` REIT) and `DUMMYINXGN` (`DUMMY*` spin-off placeholder) in bundled NSE CSVs caused repeated `yfinance` download errors in production runtime logs.
   - *Fix:* Filtered out `sym.startswith("DUMMY")` and `series == "RR"` inside `_read_index_csv()` in `services/quant/app/quant/sp1_screener.py` without altering original CSV archives.
2. **Missing `Escape` key handler for Full-Screen Chart (`chart/page.tsx`):**
   - *Finding:* Clicking Full-Screen on `/chart` trapped users unless they clicked the `Exit` button.
   - *Fix:* Added a clean `keydown` `Escape` listener when `isFullscreen` is active.
3. **Misleading duplicate `Ctrl K` shortcut badge (`AppShell.tsx`):**
   - *Finding:* Both `GlobalStockSearch` (actual `Ctrl+K` handler) and the sidebar `Search menus…` input showed a `Ctrl K` badge.
   - *Fix:* Removed the misleading badge from the sidebar menu filter so `Ctrl K` unambiguously belongs to global stock search.
4. **External link hardening (`AppShell.tsx`):**
   - *Finding:* TradingView attribution link used `rel="noreferrer"` without `noopener`.
   - *Fix:* Upgraded to `rel="noopener noreferrer"`.
5. **Unused imports / variables (`holdings/page.tsx`):**
   - *Finding:* ESLint reported unused `Target` import and unused `sectorAllocation` destructure.
   - *Fix:* Removed both.

---

## 3. Feature Completeness Matrix (Honest Status — Incomplete NOT Marked Complete)

| Feature | Status | Notes |
|---|---|---|
| Collapsible 18-item sidebar, Light/Dark/AMOLED themes, `Search menus…` | **COMPLETE** | Verified build & live deploy. |
| Market Pulse, Ticker Marquee, Money Flow, Fastest Movers, Follow the Money, Sectors up/down, Market Breadth, Mood Gauge | **COMPLETE (DELAYED/EOD)** | Real data only; loading & retry states wired. Flow values are estimated turnover/pressure (`est.`), **not** Level-2 order flow. |
| FII/DII flows, Global Indices & Macro + Gold INR est., Live News RSS | **COMPLETE (DELAYED/PROVISIONAL_EOD)** | Verified `200 OK` on live production. |
| S&P1 Screener + Postgres snapshot cache reader (`POSTGRES_SNAPSHOT`) | **COMPLETE (needs GitHub Secret)** | Code wired; add `DATABASE_URL` to GitHub Actions Secrets so the daily 16:00 IST cron starts populating Supabase Postgres. |
| S&P2 Rule-Based Signals & Backtesting | **COMPLETE** | Offline suite passes with zero look-ahead bias; survivorship bias disclosed (bundled CSVs only). |
| Paper Trading (Trade Lab, ₹5,00,000 default, charges, partial exits, reset) | **COMPLETE** | Verified in `test_execution_security.py` & `test_positional_and_features.py` (no negative cash, idempotency enforced). |
| Charts (Candles, EMA/SMA/BB/Supertrend/RSI/MACD/ADX, Drawing presets, Fullscreen) | **COMPLETE** | `Escape` exit added; drawing lines currently stored in `localStorage`. |
| Google OAuth / Microsoft OAuth / Email OTP | **PARTIAL (External Setup Required)** | Wired in frontend & Supabase project created (`1` profile confirmed); requires user to confirm Google/Azure Client IDs & Secrets in Supabase Dashboard. |
| Leaked Password Protection (HaveIBeenPwned) | **OPEN (`WARN`)** | Disabled in Supabase Auth settings (enable in Supabase Dashboard if on supported tier). |
| Custom Strategy Lab overrides & AND/OR Scanner presets DB sync | **PARTIAL (`localStorage` only)** | Works per browser; Postgres sync across devices not yet wired. |
| Live Browser Automated Visual Audit (`1920px`→`375px`) | **NOT RUN (Tool Constraint)** | Chrome remote debugging (`DevToolsActivePort`) was unavailable in this environment. Manual visual check across mobile/tablet/desktop recommended. |
| Distributed Rate Limiting | **OPEN (Free-tier constraint)** | In-memory limiter resets per serverless cold start. Use Upstash Redis Free when scaling public traffic. |
| Legacy Neon env vars cleanup in Vercel | **OPEN (User Action)** | Remove unused `NEON_*` / `POSTGRES_*` vars in Vercel once confident on Supabase. |
| Real-time tick-by-tick NSE prices & Level-2 depth | **UNAVAILABLE (₹0 constraint)** | Requires licensed commercial data feed (`₹50,000+/mo`). Current app intentionally stays delayed/EOD. |
