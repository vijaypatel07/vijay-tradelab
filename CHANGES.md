# Changes in this version

## Fixed: "Market Data Unavailable" for stocks
- Root cause: with no broker key set, the only quote source was NSE's public website,
  which blocks scripted requests with HTTP 403. Any stock NSE refused showed an error.
- New `YahooFinanceProvider` (`yfinance`, no key) is the next source after NSE, so every
  NSE/BSE stock now has a fallback. Stocks outside the built-in catalog work too.
- After an NSE 403 the NSE source is paused for 60 seconds instead of retrying every request.
- Invalid symbols return a clear error instead of crashing the request.
- Regression tests: `services/quant/tests/test_yahoo_provider.py`.

## UI
- Home page is now a dashboard: KPI cards (portfolio value, unrealized P&L, breadth,
  available cash), biggest movers, search, sort and filters, stock cards with 30-day
  sparklines and 52-week range, and a detail window. Data comes from your holdings and watchlists.
- A stock whose price fails shows a quiet "Price is temporarily unavailable · Retry" card.
- Error banner says "Live price unavailable right now" instead of technical wording.
- Chart page no longer shows "Loading symbol details..." forever after a failed quote.
- Removed: sidebar "Zero Fake Prices" box, "Drag to sort" option, the unused earnings panel.

## Setup
- `yfinance` added to `services/quant/requirements.txt`.
- Copy `.env.example` to `.env` (your real `.env` is not included in this package).
- Reinstall `apps/web/node_modules` on your own machine (`npm install`); the old copy was built on Windows.
