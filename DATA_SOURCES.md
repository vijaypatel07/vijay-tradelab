# DATA_SOURCES.md — Vijay TradeLab Market Data & Compliance Catalog

> **Policy:** Never fabricate live prices or statistics. Never label delayed, cached, or EOD data as "LIVE". Never scrape protected/paywalled endpoints.

| Integration / Source | Data Provided | Free / Paid | Rate Limits & Quotas | Data Delay | Commercial / Redistribution Restrictions | Auth Required | Reliability | Fallback Source |
|---|---|---|---|---|---|---|---|---|
| **Yahoo Finance (`yfinance`)** | NSE/BSE daily/weekly/monthly OHLCV, Global Indices (`^GSPC`, `^IXIC`, `^DJI`, `^FTSE`, `^GDAXI`, `^N225`, `^HSI`), Macro (`DX-Y.NYB`, `USDINR=X`, `GC=F`, `CL=F`, `^TNX`), India VIX (`^INDIAVIX`), best-effort fundamentals & market cap | Free (unofficial) | Unofficial; burst throttling on cloud IPs | 15–20 min delayed (intraday) / EOD | Unofficial library — personal/educational research only; not licensed for commercial redistribution | None | Medium–High for EOD; throttles under heavy parallel scans | `market_bars_cache` (DB) + `NSEIndiaProvider` |
| **NSE Official Public Endpoints (`NSEIndiaProvider`)** | Equity quotes, corporate announcements, provisional FII/DII cash-market EOD, index snapshots | Free (unofficial web JSON) | Aggressive bot/IP throttling (especially AWS/Vercel IPs); requires session cookies & headers | Delayed / EOD provisional | Exchange website ToS restricts automated scraping & redistribution | None (cookie handshake) | Low–Medium from cloud; Medium locally | `YahooFinanceProvider` + cached DB snapshot (clearly flagged `EOD`/`DELAYED`) |
| **NSE Indices CSV Archives (Static Bundled)** | Constituents for Nifty 500, Total Market 750, Smallcap 250, Microcap 250 + Exchange Holidays CSV (2016–2026) | Free | Local files in `services/quant/signals/assets/` | Updated manually/periodically | Public index composition reference; display effective date | None | Very High (offline) | Bundled CSV snapshot |
| **Twelve Data (`TwelveDataProvider`)** | Backup delayed equity quotes & OHLCV | Free tier / Paid plans | Free tier: ~8 req/min, 800 req/day | 15+ min / EOD on free tier | Free tier is non-commercial | `TWELVEDATA_API_KEY` | High | `YahooFinanceProvider` |
| **Angel One SmartAPI (`AngelOneSmartAPIProvider`)** | Optional live NSE/BSE quotes for personal demat account | Free API (brokerage account required) | Broker rate limits (~1–3 req/sec quote endpoints) | Real-time (personal use) | **Personal use only** — redistribution to other users violates exchange rules | `ANGEL_API_KEY`, `ANGEL_CLIENT_CODE`, `ANGEL_PIN`, `ANGEL_TOTP_SECRET` | High (during market hours) | `YahooFinanceProvider` |
| **Upstox API (`UpstoxProvider`)** | Optional live NSE/BSE quotes for personal account | Free/tier per broker | Broker API rate limits | Real-time (personal use) | **Personal use only** — no public redistribution | `UPSTOX_ACCESS_TOKEN` | High | `YahooFinanceProvider` |
| **Google News RSS (`context/news.py`)** | Recent stock & market news headlines, publisher, timestamp, link | Free | Soft RSS throttling | Near-real-time (headline only) | Always link to original publisher; never reproduce full article body | None | Medium–High | NSE/BSE announcements or "No data" |
| **BSE Announcements (Public RSS/JSON)** | Company corporate announcements | Free | Moderate | Near-real-time / EOD | Link back to BSE filing | None | Medium | Google News RSS |
| **Tickertape MMI** | Proprietary Market Mood Index | **Proprietary / No free API** | N/A | N/A | Unauthorized scraping prohibited | N/A | N/A | **Vijay TradeLab deterministic Market Mood Score** (breadth + momentum + VIX + 52W) |
| **TradingView Lightweight Charts™** | Interactive financial charting UI | Free (Apache-2.0) | Client-side rendering | N/A (renders our bars) | Commercial & non-commercial allowed **with attribution link** | None | Very High | N/A |
| **Gemini API (Optional, `GEMINI_API_KEY`)** | Optional news event severity classification (rule/keyword fallback always works) | Free tier / Paid | Free tier RPM/RPD caps | N/A | Provider terms apply | `GEMINI_API_KEY` | High | Deterministic keyword classifier (₹0) |

### Freshness Labeling Standard (Mandatory Across UI)
Every price, index, flow, and signal displayed in Vijay TradeLab must carry one explicit tier:
- **`LIVE`** — Only when fed by an active, authorized real-time broker/exchange feed.
- **`DELAYED`** — Free/secondary feeds (`yfinance`, `TwelveData` free) delayed 15–20+ minutes.
- **`EOD`** / **`PROVISIONAL`** — End-of-day completed bars or NSE provisional FII/DII reports.
- **`UNAVAILABLE`** — When a source fails or is throttled (never substitute invented/dummy numbers).
