# Deploying Vijay TradeLab to GitHub & Vercel (₹0 Full-Stack Setup)

Vijay TradeLab combines a **Next.js Frontend (`apps/web`)** and a **Python FastAPI Quant Engine (`services/quant`)** in one repository.
You can deploy both together on **Vercel** using **Vercel Services (Beta)** on one domain (`https://your-app.vercel.app`) with **Neon Postgres (Vercel Storage)** at ₹0.

---

## 1. Push Code to GitHub
Run these commands inside `C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader`:

```powershell
git add .
git commit -m "Configure Vercel Services FastAPI + Postgres account persistence"
git push origin main
```

*(Never commit `.env` or `apps/web/.env.local` — both are excluded by `.gitignore`.)*

---

## 2. Configure Vercel for Full-Stack Services (Beta) + Neon Postgres (₹0)

Because `Failed to fetch` happens when only `apps/web` is deployed without the Python `/api/v1/*` backend and a cloud PostgreSQL database:

1. **Switch Vercel Project to Repo Root (`Services` Beta):**
   - Open your **`vijay-tradelab`** project in Vercel → **Settings → Build and Deployment**.
   - Clear **Root Directory** (leave blank / repo root, instead of `apps/web`).
   - Set **Framework Preset** to **Services** (Vercel reads the root [`vercel.json`](../vercel.json), routing `/api/v1/(.*)` to `services/quant` and `/(.*)` to `apps/web`).
   - Leave `NEXT_PUBLIC_QUANT_API_URL` unset so the browser automatically calls `/api/v1/*` on the same Vercel domain.

2. **Attach Cloud PostgreSQL and configure production auth:**
   - In your Vercel Project → **Storage → Create Database → Neon Postgres** (Free Tier).
   - Connect it to `vijay-tradelab` (`Production` and `Preview`) and confirm `DATABASE_URL` is available in each environment.
   - In **Settings → Environment Variables**, configure one production auth secret:
     - `APP_AUTH_SECRET` = a stable, randomly generated secret of at least 32 characters when using built-in TradeLab accounts; or
     - `SUPABASE_JWT_SECRET` when authenticating with Supabase JWTs.
   - `APP_ENV=production` is recommended. Vercel also sets `VERCEL_ENV=production`, which activates the same fail-closed startup checks.
   - Production startup fails if `DATABASE_URL` is missing or if both auth secrets are missing. Do not prefix backend secrets with `NEXT_PUBLIC_`.
   - On first API request, FastAPI automatically creates all required PostgreSQL tables (`local_accounts`, `app_meta`, `profiles`, `portfolios`, `funds_ledger`, `strategies`, `orders`, `executions`, `positions`, `journal_entries`, `backtest_runs`, `backtest_trades`, `market_bars_cache`, `watchlists`, `watchlist_items`, `price_alerts`).

3. **Redeploy:**
   - Trigger a **Redeploy** in Vercel → **Deployments**.
   - Once ready, open your live URL and click **Create Account & Enter Terminal** — your trader profile, starter ₹1,00,000 portfolio, watchlists, and trades persist in PostgreSQL.

### Troubleshooting `ENGINE OFFLINE` / `FUNCTION_INVOCATION_FAILED`

The frontend allows up to 45 seconds for a cold start and retries an unavailable health check. If the function still fails, inspect the failing deployment's **Functions → Logs** in Vercel. FastAPI validates production configuration during startup, so missing `DATABASE_URL` or both auth secrets can prevent initialization and surface as `FUNCTION_INVOCATION_FAILED`. Confirm the required variables are set for the active deployment environment, then redeploy.

If removed navigation items (such as F&O or Admin) are still visible, the domain is serving an older frontend deployment. Check that the Vercel Production deployment is connected to this repository's `main` branch, is using the repository root required by the root `vercel.json`, and has promoted the latest successful deployment.

---

## 3. Optional Alternative: Supabase Auth + Separate Render Backend
If you prefer Supabase Auth + a dedicated Python host (`render.yaml` at repo root):
1. Create a ₹0 Supabase project and run [`supabase/migrations/001_initial_schema.sql`](../supabase/migrations/001_initial_schema.sql) in the Supabase SQL Editor.
2. Deploy `services/quant` on Render with `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, and `CORS_ORIGINS=https://your-vercel-domain.vercel.app`.
3. Set `NEXT_PUBLIC_QUANT_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` in Vercel.
