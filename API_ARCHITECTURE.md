# API_ARCHITECTURE.md — Vijay TradeLab

> **Base Prefix:** `/api/v1` (plus `/api/signal/*` alias router)  
> **Auth:** `Authorization: Bearer <JWT>` (Supabase JWT or Local Account JWT). Local dev sandbox header `X-Dev-User-Id` disabled when `APP_ENV=production`.

## Existing Endpoints (Verified in `services/quant/app/api/routes.py`)

| Domain | Method & Path | Purpose |
|---|---|---|
| **Health** | `GET /api/v1/health`, `GET /api/v1/system/telemetry` | DB, provider, auth posture & latency checks |
| **Market Data** | `GET /api/v1/market/quote/{symbol}` | Normalized quote + freshness tier (`LIVE`/`DELAYED`/`EOD_HISTORICAL`) |
| | `GET /api/v1/market/quotes` | Batch quotes |
| | `GET /api/v1/market/depth/{symbol}` | Simulated depth (labeled simulated) |
| | `GET /api/v1/market/candles/{symbol}` | OHLCV + EMA/SMA/BB/RSI/MACD/VWAP/Supertrend indicators |
| | `GET /api/v1/market/search` | NSE/BSE symbol search |
| | `GET /api/v1/market/status` | IST trading session status |
| | `GET /api/v1/market/overview` | Indices + liquid movers snapshot |
| | `GET /api/v1/market/provider-status` | Provider configuration & freshness diagnostics |
| **Trade Lab** | `GET/POST /api/v1/portfolios`, `GET /portfolios/{id}/summary`, `GET/POST /portfolios/{id}/funds`, `POST /portfolios/{id}/reset` | Virtual books (₹5,00,000 default), cash ledger, reset |
| | `POST /api/v1/orders/preview`, `GET/POST /orders`, `PATCH /orders/{id}`, `POST /orders/{id}/cancel`, `POST /orders/process-resting` | Order validation, brokerage/STT simulation, fill/cancel |
| | `GET /api/v1/trades`, `GET /trades/symbol/{symbol}` | Executed trade history |
| **Workspace** | `GET/POST/PATCH/DELETE /api/v1/watchlists`, `/watchlists/{id}/items` | Per-user multiple watchlists |
| | `GET/POST/DELETE /api/v1/alerts` | Price & indicator alerts |
| | `GET/POST/PATCH/DELETE /api/v1/journal` | Trade notes, tags, reflections, screenshots |
| | `GET/PATCH /api/v1/account/...`, `GET /api/v1/account/export` | Profile, preferences, JSON data export |
| **Quant & Signals** | `POST /api/v1/scanner/run` | Technical filter scanner (RSI, EMA20, RelVol, MACD) |
| | `POST /api/v1/ai/sp1-screener` | **S&P1** multi-universe BUY signal screener |
| | `GET /api/signal/*` | **S&P2** deterministic swing & positional signal + trade plan |
| | `GET/POST/PATCH/DELETE /api/v1/strategies` | Custom strategies CRUD |
| | `POST /api/v1/backtests/run`, `GET/DELETE /backtests` | Historical backtests with costs & slippage |
| | `GET /api/v1/analytics/{portfolio_id}` | Equity curve, win rate, drawdown, profit factor |

## Planned Endpoints (Milestones 3–7, All ₹0 Free-Tier)
- `GET /api/v1/market/fii-dii` — Provisional EOD FII/DII flows (cached in Postgres; honest unavailable state if NSE blocks cloud IP)
- `GET /api/v1/market/global-macro` — Americas/Europe/Asia indices + DXY, USD/INR, Gold, Crude, US 10Y (delayed, via `yfinance`)
- `GET /api/v1/market/news` — Nifty 500 & stock-specific headlines (Google News RSS + NSE announcements, publisher link & timestamp)
- `GET /api/v1/market/events` — EOD crossover, breakout, volume surge & 52W high/low events (explicitly tagged `EOD`)
- `GET /api/v1/market/treemap?universe=...` — Universe-filtered sector/stock tiles with % change & market-cap/turnover weighting
- `GET /api/v1/market/sector-rotation` — `Market → Sectors → Stocks` strength rollup for Follow the Money
- `GET/POST/PATCH/DELETE /api/v1/screens` — Saved Swing/Positional AND/OR condition builder presets

## Error & Response Contract
- Validation errors: `400` (`DomainValidationError` / `ValueError`)
- Auth errors: `401` (`WWW-Authenticate: Bearer`)
- Not found / conflict: `404` / `409`
- Rate limit: `429` (`Retry-After` header)
- Upstream data unavailable: `503` (`MARKET_DATA_UNAVAILABLE`) — secrets stripped via `redact_secrets()`.
