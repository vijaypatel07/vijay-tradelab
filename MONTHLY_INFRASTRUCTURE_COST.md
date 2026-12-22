# MONTHLY_INFRASTRUCTURE_COST.md — Vijay TradeLab

> **Assumptions:** Exchange rate approx. **₹85 / USD** (indicative). Prices reflect published standard cloud tiers and may change. **No paid service may be activated without explicit user approval.**

## Current Monthly Cost (Baseline)

| Component | Provider & Tier | Monthly Cost (INR) | Notes |
|---|---|---|---|
| Frontend + API Hosting | **Vercel Hobby** (multi-service `frontend` + `backend`) | **₹0** | Personal/non-commercial use; ephemeral FS |
| Fallback API Config | **Render Free** (`render.yaml`, optional/unused if on Vercel) | **₹0** | Sleeps after 15m idle |
| Database & Auth | **Supabase Free Tier** (Postgres 500 MB, 50k MAU, 1 GB Storage) | **₹0** | Pauses after 7d inactivity |
| CI / Automated EOD Cron | **GitHub Actions Free Tier** | **₹0** | Unlimited public / 2,000 mins/mo private |
| Charting Library | **TradingView Lightweight Charts™ (Apache-2.0)** | **₹0** | Requires attribution link |
| Market Data | **`yfinance` + bundled NSE CSVs + Google News RSS** | **₹0** | Delayed / EOD only (non-commercial) |
| **TOTAL CURRENT COST** | | **₹0 / month** | |

---

## Projected Monthly Cost by Active Users

> **Important:** The projections below assume **delayed / EOD market data** and **paper trading only**. Adding **licensed real-time NSE/BSE commercial redistribution data** or **paid historical point-in-time fundamentals** adds a separate step-cost (noted at bottom).

| Users (Monthly Active) | Hosting (Vercel) | Database / Auth (Supabase) | Cache / Rate Limit (Upstash Redis) | Transactional Email / OTP (Resend/Brevo) | EOD Scheduled Jobs (GitHub Actions) | Optional AI Summaries (Gemini) | **Est. Total (INR / mo)** |
|---|---|---|---|---|---|---|---|
| **Current (1–10)** | ₹0 (Hobby) | ₹0 (Free) | ₹0 (in-memory) | ₹0 (Supabase built-in) | ₹0 (Free) | ₹0 (Free / keyword fallback) | **₹0** |
| **100 users** | ₹0 (Hobby, personal) or ₹1,700 (Pro if commercial) | ₹0 (Free, keep-alive via EOD job) | ₹0 (Upstash Free) | ₹0 (Resend Free: 3,000/mo) | ₹0 (Free) | ₹0 (Free / keyword fallback) | **₹0 – ₹1,700** |
| **500 users** | ₹1,700 (Vercel Pro, $20) | ₹0 (Free) → ₹2,125 (Pro, $25 if >500 MB or no-pause SLA) | ₹0 (Upstash Free: 10k cmds/day) | ₹0 (Resend Free) | ₹0 (Free) | ₹0 – ₹400 | **₹1,700 – ₹4,225** |
| **1,000 users** | ₹1,700 (Vercel Pro) | ₹2,125 (Supabase Pro, $25) | ₹0 – ₹850 (Upstash Pay-as-you-go) | ₹0 (Resend Free) → ₹1,700 (Pro, $20) | ₹0 (Free) | ₹400 – ₹1,200 | **₹4,225 – ₹7,575** |
| **5,000 users** | ₹1,700 – ₹5,100 (Pro + bandwidth overage) | ₹2,125 – ₹4,500 (Pro + compute/egress) | ₹850 – ₹2,500 (Upstash) | ₹1,700 (Resend Pro) | ₹0 – ₹850 (Dedicated worker/cron) | ₹1,500 – ₹5,000 | **₹7,875 – ₹19,650** |

---

## Optional Paid Data Upgrades (NOT Recommended Until Needed)

| Upgrade | Estimated Monthly Cost (INR) | When It Becomes Necessary |
|---|---|---|
| Retail Broker API (personal live quotes only — non-redistributable) | ₹500 – ₹2,000 / mo | Only if you personally want live intraday quotes in your single workspace. |
| Authorized NSE/BSE Commercial Delayed/Live Redistribution Feed | ₹50,000 – ₹2,00,000+ / mo | Only if offering a commercial multi-user product with redistributed exchange data. |
| Survivorship-Free Historical & Point-in-Time Fundamentals Dataset | ₹15,000 – ₹75,000+ / mo | Only for institutional-grade historical backtests eliminating survivorship bias. |
| Always-on VPS / Dedicated Backend (e.g., Railway / Fly / Hetzner) | ₹500 – ₹2,500 / mo | Only if serverless cold starts or heavy background scanning outgrow Vercel Functions. |

## Cost-Control Principles
1. **Cache aggressively** (`market_bars_cache` in Postgres + TTL cache in FastAPI) so 500 users share 1 daily EOD fetch per stock rather than 500 redundant upstream calls.
2. **Precompute once daily via GitHub Actions** after NSE close (16:00 IST) rather than scanning 500–2,400 stocks per page load.
3. **Keep LLM classification optional** with the deterministic keyword fallback as default.
4. **Stay strictly delayed/EOD** until a commercial revenue model justifies authorized exchange licensing.
