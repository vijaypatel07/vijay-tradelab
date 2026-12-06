# Deploying Vijay TradeLab to GitHub, Vercel & Free Cloud Backend (₹0)

Because Vijay TradeLab separates the **Next.js Frontend (`apps/web`)** from the **Python FastAPI Quant Engine (`services/quant`)** and **Supabase PostgreSQL**, deploying cleanly at ₹0 follows three clear steps:

---

## 1. Push Code to GitHub
Run these commands inside `C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader`:

```powershell
git init
git status
git add .
git commit -m "Vijay TradeLab institutional trading platform"
```

Create a new empty repository on GitHub (for example `vijay-tradelab`), then push:

```powershell
git branch -M main
git remote add origin https://github.com/<your-username>/vijay-tradelab.git
git push -u origin main
```

*(Never commit `.env` or `apps/web/.env.local` — both are excluded by `.gitignore`.)*

---

## 2. Deploy the Frontend Live on Vercel (₹0 Hobby Tier)
1. Sign in to [vercel.com](https://vercel.com) with GitHub → **Add New → Project** → import your `vijay-tradelab` repository.
2. **Critical Monorepo Setting:** Set **Root Directory** to `apps/web`.
3. Add **Environment Variables** in Vercel:
   - `NEXT_PUBLIC_QUANT_API_URL` = your deployed FastAPI URL (e.g., `https://vijay-tradelab-quant.onrender.com`)
   - `NEXT_PUBLIC_SUPABASE_URL` = your Supabase Project URL
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY` = your Supabase `anon` key
4. Click **Deploy**.

Alternatively, using the Vercel CLI locally from `apps/web`:
```powershell
cd C:\Users\vijay\teamwork_projects\nse_cloud_paper_trader\apps\web
vercel login
vercel --prod
```

---

## 3. Deploy Database (Supabase Free) + FastAPI Quant Service (Render Free)
1. **Supabase:** Create a ₹0 project at [supabase.com](https://supabase.com), open **SQL Editor**, and run [`supabase/migrations/001_initial_schema.sql`](../supabase/migrations/001_initial_schema.sql).
2. **Render Blueprint:** On [render.com](https://render.com), connect your GitHub repo (`render.yaml` at repo root auto-configures `services/quant`), and set:
   - `DATABASE_URL` (Supabase Postgres connection string)
   - `SUPABASE_URL` & `SUPABASE_JWT_SECRET`
   - `CORS_ORIGINS` = `https://your-vercel-domain.vercel.app` (exact Vercel URL)
3. Visit your live Vercel URL — the top telemetry bar will connect directly to `https://.../api/v1/health`.
