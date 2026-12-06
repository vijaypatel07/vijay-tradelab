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

2. **Attach Cloud PostgreSQL (`DATABASE_URL`) — Easiest at ₹0:**
   - In your Vercel Project → **Storage → Create Database → Neon Postgres** (Free Tier).
   - Connect it to `vijay-tradelab` (`Production` and `Preview`). Vercel injects `DATABASE_URL` automatically.
   - *(Optional Production Hardening)* In **Settings → Environment Variables**, also add:
     - `APP_ENV` = `production`
     - `APP_AUTH_SECRET` = any 32+ character random string (used to sign built-in TradeLab account JWT sessions)
   - On first API request, FastAPI automatically creates all required PostgreSQL tables (`local_accounts`, `app_meta`, `profiles`, `portfolios`, `funds_ledger`, `strategies`, `orders`, `executions`, `positions`, `journal_entries`, `backtest_runs`, `backtest_trades`, `market_bars_cache`, `watchlists`, `watchlist_items`, `price_alerts`).

3. **Redeploy:**
   - Trigger a **Redeploy** in Vercel → **Deployments**.
   - Once ready, open your live URL and click **Create Account & Enter Terminal** — your trader profile, starter ₹1,00,000 portfolio, watchlists, and trades persist in PostgreSQL.

---

## 3. Optional Alternative: Supabase Auth + Separate Render Backend
If you prefer Supabase Auth + a dedicated Python host (`render.yaml` at repo root):
1. Create a ₹0 Supabase project and run [`supabase/migrations/001_initial_schema.sql`](../supabase/migrations/001_initial_schema.sql) in the Supabase SQL Editor.
2. Deploy `services/quant` on Render with `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, and `CORS_ORIGINS=https://your-vercel-domain.vercel.app`.
3. Set `NEXT_PUBLIC_QUANT_API_URL`, `NEXT_PUBLIC_SUPABASE_URL`, and `NEXT_PUBLIC_SUPABASE_ANON_KEY` in Vercel.
