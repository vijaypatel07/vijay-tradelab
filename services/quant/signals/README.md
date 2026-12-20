# `signals` — Deterministic Swing & Positional Signals (Phases 1–3)

A standalone, pure-Python research package that evaluates NSE equities with a fixed
rule checklist and produces **BUY / WAIT / AVOID** plus a deterministic **rule
confidence** score. It also contains the event-driven backtester used to evaluate the
same rules historically. **No LLM is involved in any decision**, and the package does
not import the FastAPI `app`, `context`, `fastapi`, `pydantic` or `streamlit`.

> Personal use, not investment advice.

## What each mode does

| Mode | Horizon | Trend / strength | Entry setup (daily close) | Risk & targets |
|---|---|---|---|---|
| **Swing** | 2–15 sessions | Weekly close > 30w EMA; close > EMA50; EMA20 > EMA50; ADX14 > 20; 6m return top 30% of Nifty 500 | **A (pullback):** 5-day low within 1 ATR of EMA20/EMA50, RSI14 dipped ≤ 50 then turns up, volume < 1× prior-20d avg, trigger close > prior high. **B (breakout):** close > prior 20d high, volume ≥ 1.5× prior-20d avg | Stop = 10d low − 0.25 ATR14; max risk 2.5 ATR. T1 = +1.5R (book half, move stop to entry); T2 = +3R capped at nearest confirmed pivot resistance. Time-stop: exit at close of holding day 10 (entry day = day 1) |
| **Positional** | Weeks–months | Weekly close > 30w EMA; 30w EMA rising vs 4 weeks ago; 10w EMA > 30w EMA; average 6m & 12m excess-return rank top 25%; within 15% of 52w high | **A (pullback):** same 5-day EMA-proximity test + close > prior high. **B (breakout):** close > prior 55d high, volume ≥ 1.5× prior-20d avg | Stop = 8-week low − 0.5 weekly ATR14; max risk 3.5 weekly ATR. T1 = +2R (book half; initial stop remains); T2 = +4R capped at resistance. Remainder exits at T2 or on the next session open after a completed weekly close below the 10w EMA or the 3×weekly-ATR chandelier, whichever comes first. No time-stop |

**Status rules**

- **AVOID** = primary trend broken:
  - Swing: weekly close < 30w EMA **and** daily close < EMA50.
  - Positional: weekly close < 30w EMA **and** 10w EMA < 30w EMA.
  - (In the downgrade-only `context/` layer, a severe negative event may also force AVOID.)
- **BUY** = all mandatory checklist items pass, including a valid trade plan, the market-regime gate, and (when enabled/near a known result) the results blackout.
- **WAIT** otherwise (setup not ready, trigger not confirmed, regime veto, results blackout, invalid plan, insufficient data).
- **Price levels are emitted only for BUY.** `simulate_symbol` and the report never expose a plan for WAIT/AVOID (`CoreSignal.to_dict()` hides it defensively too).

**Regime gate:** Nifty close > 200-DMA **and** breadth (% of universe above own
50-DMA, with at least the configured coverage) ≥ 40%. If breadth is unavailable the
Nifty rule alone applies and `breadth_unavailable` is flagged. If Nifty history is
short, BUY is blocked and `nifty_data_insufficient` is flagged.

**Rule confidence:** deterministic weighted checklist score in `[0, 100]` with a fixed
per-mode denominator (setup A/B normalized to one setup weight). Missing/unknown inputs
count as not passed; the plan-validity check passes only when a valid plan exists. It
is display-only and **not** a calibrated probability.

## Timing convention (important)

All conditions (including the entry trigger and breakout/prior-high level) are
confirmed on the **completed daily close at day `t`**. Orders are assumed placed after
that close and filled at the **next session's open (`t+1`)**.

- The trade plan's `entry` is the signal-day close (round-trip reference for sizing and
  levels); the UI labels it "next-open reference".
- In the backtest, the next open must be at or above the signal trigger level; otherwise
  the setup is invalid and the entry is skipped (`gap_below_trigger`). The plan is
  revalidated at the actual fill (open + adverse slippage) with the signal day's stop,
  resistance and ATR frozen; if the fill makes risk too wide, resistance < T1, or
  quantity < 1, the trade is skipped (`plan_invalid_at_open:*`).

## Package layout

```text
signals/
  config.toml          # every threshold, cost, weight, capital and path
  config.py            # typed loader + range validation (stdlib tomllib)
  models.py            # ChecklistItem, TradePlan, RegimeState, CoreSignal, flags
  calendar.py          # IST sessions, NSE/BSE holiday CSV, completed-week helpers
  data.py              # swappable MarketDataProvider, YFinanceProvider, SQLite/in-memory
                       # cache, completed weekly resampler, best-effort earnings calendar
  universe.py          # Nifty 500 CSV, breadth & percentile cross-sections, snapshots
  indicators.py        # EMA, Wilder ATR/RSI/ADX, volume, N-day highs, pivots, ranks
  prepared.py          # point-in-time daily/weekly indicator arrays per symbol
  regime.py            # Nifty 200-DMA + breadth gate
  trade_plan.py        # tick rounding, stop/T1/T2/resistance, quantity caps
  confidence.py        # deterministic weighted rule score
  strategies/          # swing.py, positional.py (+ scalar screens and vectorized masks)
  costs.py             # NSE delivery charges + adverse slippage (Decimal)
  reporting.py         # metrics, Markdown/JSON report rendering, atomic artifacts
  backtest.py          # event-driven backtester + CLI (`python -m signals.backtest`)
  precompute.py        # nightly universe snapshot CLI (`python -m signals.precompute`)
  engine.py            # single-symbol evaluation dispatch
  assets/nifty500.csv  # bundled current-constituent snapshot (survivorship caveat)
  assets/exchange_holidays.csv  # NSE/BSE holiday rows, 2016–2026
  reports/             # generated backtest JSON/Markdown (tracked for Phase 3 API)
```

All package/asset/report paths resolve relative to the `signals` directory, so commands
work from `services/quant` regardless of the caller's current directory. Tests live in
`services/quant/tests/test_signals/` (pure engine/backtest) and
`services/quant/tests/test_context/` (context layer, live service, API contract); both are
fully offline.

### Phase 3 sibling packages and live wiring

- `services/quant/context/` — separate downgrade-only layer (`service.py`, `apply.py`,
  `news.py`, `institutions.py`, `social.py`, `models.py`, `forward_log.py`). `signals/`
  never imports `context/`. Rules: severe/negative news classification (Gemini strict JSON
  at temperature 0 with deterministic keyword fallback, source items treated as untrusted),
  positional 2-quarter aggregate FII+DII+MF decline, swing Setup B delivery confirmation,
  social spike + completed-daily euphoria → WAIT, negative buzz flag only. Missing/disabled
  sources are explicit `NO_DATA`/`DISABLED` and never fabricated.
- Optional social dependencies: `pip install -r requirements-context.txt` (adds `pytrends`
  and `praw`; lazily imported). Reddit credentials: `REDDIT_CLIENT_ID`,
  `REDDIT_CLIENT_SECRET`, `REDDIT_USER_AGENT` in `.env` (see `.env.example`). Without
  them Reddit reports "No data".
- API: `GET /api/v1/signal/{symbol}?mode=swing|positional&exchange=NSE|BSE&refresh=false`
  plus alias `GET /api/signal/{symbol}` (`vercel.json` rewrite). Service:
  `app/services/signal_service.py`; schema: `app/schemas/signal.py`; DI:
  `create_app(..., signal_service=...)`. Response cache is keyed by
  symbol/exchange/mode/session (short TTL from `[context].response_cache_ttl_seconds`);
  `refresh=true` bypasses. Structured logs record status, duration, flags and cache hit.
- UI: `apps/web/src/components/StockSignalCard.tsx` on `/chart` (retired old
  `StockAIReport`; legacy `/api/v1/ai/stock-analysis` remains).
- Forward log: `python -m context.forward_log --universe nifty500` snapshots both modes
  after the close (use `--mode swing|positional`, `--symbols`, `--max-symbols`; truncation
  is logged). Rows live in `signal_snapshots` (SQLite locally / PostgreSQL when
  `DATABASE_URL` set; `supabase/migrations/005_signal_forward_log.sql` with RLS). Store
  both core and final decisions; sample comparison queries:
  `SELECT snapshot_date, symbol, mode, core_status, final_status, context_veto, flags_json FROM signal_snapshots WHERE snapshot_date >= CURRENT_DATE - INTERVAL '30 days' ORDER BY snapshot_date DESC;`
  and join later price action by symbol/date externally. API requests upsert the requested
  symbol's row; write failures are non-fatal. On Vercel/serverless local SQLite is
  ephemeral, so durable snapshots require `DATABASE_URL`.
- Nightly schedule: after the 15:45 IST close, run `signals.precompute`, then
  `context.snapshot_store`, then `context.forward_log` (cron/Task Scheduler example weekdays 16:30 IST:
  `30 11 * * 1-5` UTC). Precompute snapshot includes `universe_symbols` for live membership.

## Quick start (from `services/quant`)

```powershell
cd services\quant
.\.venv_quant\Scripts\python.exe -m pytest tests/test_signals -v
.\.venv_quant\Scripts\python.exe -m pytest tests/test_context -v
.\.venv_quant\Scripts\python.exe -m pytest tests -q
```

### Nightly universe precompute

```powershell
.\.venv_quant\Scripts\python.exe -m signals.precompute --universe nifty500
```

Computes, for the latest completed NSE session (or `--as-of YYYY-MM-DD`), the percentage
of Nifty 500 members above their own 50-DMA, 6-month raw-return percentiles (swing
strength) and average 6m/12m excess-return percentiles (positional strength), and writes
an atomic JSON snapshot to `data/signals/precomputed_universe.json` (path configurable,
git-ignored). Logs structured counts/flags; no silent caps. Schedule it after the
15:30 IST close + grace window (e.g., 16:00 IST on trading days) on a machine with
network access; `--offline` uses only the cache. The live API reads this snapshot
(including `universe_symbols`) for membership/breadth/ranks; when missing or stale it
flags `universe_missing`/`precompute_stale` and uses the Nifty-relative fallback. Run it
before `context.forward_log` in the nightly job; `python -m context.snapshot_store`
(safe-upserts on conflict) writes it into `signal_universe_snapshots` when a database is
configured, and the live API falls back to the latest persisted snapshot when the JSON
file is missing or older.

### Backtests

```powershell
.\.venv_quant\Scripts\python.exe -m signals.backtest --mode swing --universe nifty500 --start 2016
.\.venv_quant\Scripts\python.exe -m signals.backtest --mode positional --universe nifty500 --start 2016
```

Options:

| Option | Meaning |
|---|---|
| `--mode swing\|positional` | Strategy to evaluate (required) |
| `--universe nifty500 \| path.csv` | `nifty500` uses `assets/nifty500.csv`; a CSV path is required to exist (clear error otherwise) |
| `--start YYYY[-MM-DD]` | First signal date window start (default `config.backtest.default_start`, 2016-01-01). Warmup years are fetched before it |
| `--end YYYY[-MM-DD]` | Last session date (default: last completed NSE session; capped at the last completed session) |
| `--offline` | Never hit the network; use only cached bars |
| `--refresh` | Ignore cached coverage and refetch history |
| `--config path.toml` | Alternative config file |
| `--out-dir path` | Report output directory (default `signals/reports`) |
| `--no-sensitivity` | Skip the in-sample sensitivity grid |
| `--max-symbols N` | Development cap; recorded prominently as a caveat in the report |

The first run downloads adjusted daily OHLCV for the universe and `^NSEI` via
yfinance (`auto_adjust=True`, daily bars only), chunks requests, and caches bars in
SQLite at `services/quant/data/signals/signals_cache.sqlite` (git-ignored; override with
`SIGNALS_CACHE_PATH` or `data.cache_path`). Subsequent runs fetch only the missing tail
unless `--refresh` is passed. Holiday placeholder rows returned by Yahoo on non-session
dates are dropped so only exchange trading sessions enter indicators; `^NSEI` history
is never fabricated.

#### Backtest model

- **Signal:** evaluated at each completed close using data ≤ `t` only. While a position
  is open (or a bar had one at its start), no new signal is taken for that symbol; one
  position per symbol, no pyramiding. Overlapping positions across symbols are allowed
  and each trade is sized from the configured capital without compounding: this is a
  **trade-level study**, not a capital-constrained portfolio simulation.
- **Entry:** next session's open + adverse slippage, subject to the gap/plan-revalidation
  policy above. No entry ever occurs on the signal bar.
- **Exits:** futures-free daily bar resolution, stop-first when a stop and a target touch
  the same bar (pessimistic); gap opens fill at the worse open. T1 books half (or the
  whole position if quantity is 1) and swings move the stop to entry; T2 exits the
  remainder. Swing time-stop exits any remainder at the close of holding day 10 (entry
  session = day 1). Positional trail is evaluated at each newly completed weekly close
  (using only completed weekly bars and daily highs through that week's last session)
  and exits at the next session's open; the initial stop remains until then. Any
  position still open at the end of the data window is closed at the last close
  (`END_OF_DATA`).
- **Costs:** brokerage flat/percent/cap, STT, exchange, SEBI, stamp duty on buy, GST,
  DP charge on sell and adverse slippage bps applied per leg (including partial exits).
  All rates live in `[backtest.costs]`. Money/tick math uses `Decimal`. Gross and net
  P&L are reported; R and all headline metrics are **net**.
- **In-sample / out-of-sample:** the first 70% of benchmark (Nifty) sessions in the
  window are in-sample; the last 30% are out-of-sample. The split date is fixed from
  the benchmark calendar and printed in the report. Trades are assigned by **signal
  date**, so an in-sample signal may exit after the split date (disclosed in the
  report). Default parameters are frozen; OOS is evaluated once with those defaults and
  never used for selection or tuning.
- **Sensitivity grid:** one-axis-at-a-time variants (configured EMA lengths, stop ATR
  buffer, max risk ATR) are run on **data truncated at the split date** (no OOS bars are
  passed in; positions still open at the split-date close are closed there and a signal
  on the last truncated bar is skipped, so the default grid row can differ slightly from
  the headline in-sample block) and reported alongside the default row; no auto-selection.
- **Metrics per mode and split:** trade count/sample size, win rate (net P&L > 0),
  average R, expectancy in R and INR, profit factor (gross profit / gross loss; `N/A`
  when no losses), max drawdown on the cumulative net-R curve ordered by trade exit date
  (in R, a trade-sequence measure — **not** a capital-feasible portfolio drawdown),
  total R, net P&L/charges, average holding days, top-5 profit share (against total net
  profit, `N/A` when total ≤ 0; also against gross profit), and a year-by-year table
  keyed by exit year.

#### Artifacts

`signals/reports/backtest_{mode}_latest.json` and `.md` plus timestamped copies
(`backtest_{mode}_YYYYMMDD_HHMMSS.*`). The latest JSON/Markdown are intended to be
tracked in git (so the deployed Phase 3 API can serve `backtest_stats`); regenerate them
after any config or data change. The JSON includes config hash, generated timestamp,
universe file/hash context, data coverage, skipped-entry counters, results-calendar
coverage, warnings, caveats and run metadata.

#### Caveats and known limitations

- **Survivorship bias:** the bundled Nifty 500 CSV is today's membership applied to all
  history; free yfinance data has no reliable delisted/removed names, so historical
  results are biased optimistic.
- **Results calendar:** default `data.results_calendar = "unknown"` flags
  `results_calendar_unknown` and does not block entries. An optional best-effort
  `YFinanceEarningsCalendar` adapter exists (`data.results_calendar = "yfinance"`) but
  coverage is partial/unreliable and is reported honestly; the results blackout is
  enforced only for known dates.
- **Holiday calendar:** `assets/exchange_holidays.csv` covers 2016–2026 for NSE and BSE.
  It was validated against stock participation: four days missing from Yahoo's `^NSEI`
  (2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01) were confirmed as trading sessions
  and removed from the holiday list, and 2026-01-15 (zero-volume placeholder stock rows)
  is treated as a holiday. Rare special weekend sessions (e.g., weekend Budget days)
  are not modeled. Extend the CSV before each new year; a missing exchange/year falls
  back to weekends-only and flags `holiday_calendar_partial`.
- **Yahoo stock placeholders:** some symbols receive flat, zero-volume rows on holidays;
  these are dropped from indicators and backtests. Occasional missing stock bars for
  individual symbols are not forward-filled; that symbol simply has no bar that day.
- **Adjusted prices:** yfinance retroactively adjusts OHLC for splits/dividends, so the
  latest bar is on the current quote scale but historical bars differ from as-traded
  prices; costs are modeled, not actual fills. Next-open fills are not guaranteed.
- **Trading-day gaps in stock frames:** if a stock has no bar on the immediate next
  exchange session after a signal, the pending entry is skipped
  (`no_next_session_bar`).
- **No intraday, F&O, short-selling or order routing** is implemented here.
- **Phase 3 (implemented):** API routes, the `/chart` UI card, the separate downgrade-only
  `context/` layer (news/institutions/social), forward-log persistence (`signal_snapshots`)
  and persisted precompute snapshots (`signal_universe_snapshots`). See the Phase 3
  section above for commands, credentials and caveats.

## Configuration

`signals/config.toml` is the single source of numbers: capital, tick size, every
indicator/threshold, confidence weights, costs, split fraction, sensitivity grid,
universe/holiday paths and cache settings, plus every Phase 3 `[context]` toggle,
threshold and missing-data policy. Environment overrides: `SIGNALS_CONFIG` (config path)
and `SIGNALS_CACHE_PATH` (SQLite cache path). Invalid/missing keys raise `ConfigError`.

## Refreshing the universe and holiday CSVs

- **Universe:** the bundled `assets/nifty500.csv` (columns `symbol,company_name,
  industry,series,isin`) was produced from NSE's published
  `https://archives.nseindia.com/content/indices/ind_nifty500list.csv` (500 rows).
  To refresh, map the NSE headers (`Symbol`, `Company Name`, `Industry`, `Series`,
  `ISIN Code`) to these columns, drop duplicates/blank symbols, and replace the file.
  Historical rankings remain survivorship-biased regardless.
- **Holidays:** `assets/exchange_holidays.csv` columns `exchange,date,name` with rows
  for both `NSE` and `BSE` for 2016–2026. Add the next year's published exchange
  holiday list (and any special sessions you want modeled) before running live signals
  in that year.

## Tests

`tests/test_signals/` is fully offline (synthetic fixtures and in-memory fake providers):

- `test_indicators.py` — hand-computed EMA/ATR/RSI/ADX, volume, highs, pivots, ranks.
- `test_calendar_data.py` — IST sessions, holidays, complete-week resampling, cache,
  adjusted provider calls, earnings calendar, holiday placeholder filtering.
- `test_trade_plan.py` — tick rounding, stop/T1/T2/resistance edge cases, every quantity
  cap, invalid-plan downgrades.
- `test_regime.py`, `test_universe.py` — regime veto/fallbacks, breadth/rank as-of, snapshots.
- `test_strategies.py` — golden BUY fixtures for all four setups, WAIT/AVOID precedence,
  fallbacks, results blackout, exact confidence values, plan invariants.
- `test_no_lookahead.py` — future-bar mutation invariance, unconfirmed pivots, mid-week
  weekly exclusion, import-boundary check (`signals` never imports app/context/web).
- `test_costs.py`, `test_reporting.py` — charge math and metric/report edge cases.
- `test_backtest.py` — entry-timing/gap policy, stop-first ordering, T1/breakeven,
  time-stop day counting, positional T2 vs weekly trail next-open exit, partial-exit
  costs/R, split assignment, sensitivity IS-only truncation, fast-screen/mask
  equivalence to the full evaluator, precompute snapshot wiring, CLI error handling.

The CI workflow already runs `pytest -v tests/` from `services/quant`, so these tests are
included automatically.
