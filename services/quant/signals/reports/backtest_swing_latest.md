# SWING Backtest Report

> **SURVIVORSHIP BIAS WARNING: this backtest applies the current Nifty 500 constituent list to historical dates, and free Yahoo Finance data has no reliable delisted/removed/merged names. Results are therefore biased optimistic; treat them as research, not an expected return.**

- Generated: 2026-12-20T08:08:41.510278+05:30
- Period: 2016-01-01 to 2026-12-18 (IS/OOS split date 2023-09-01, fraction 0.7)
- Config hash: 7406a0d419c0027c
- Universe: nifty500 (499 loaded / 500 requested)
- Data coverage: {"benchmark_first": "2012-12-24", "benchmark_last": "2026-12-18", "failed_examples": {"BAGMANE": "Failed to fetch daily history for BAGMANE.NS: No adjusted daily history returned for BAGMANE.NS."}, "fetch_end": "2026-12-18", "first_session": "2012-12-24", "last_session": "2026-12-18", "symbols_failed_or_empty": 1, "symbols_loaded": 499, "symbols_skipped": 1, "symbols_tested": 499, "warmup_fetch_start": "2012-12-24", "symbols_listed_after_start": 184, "symbols_with_lt_252_sessions_total": 9}
- Skipped entries: {"gap_below_trigger": 41, "plan_invalid_at_open:RESISTANCE_BELOW_T1": 69, "plan_invalid_at_open:RISK_TOO_WIDE": 83, "signal_on_last_bar": 2}
- Results calendar coverage: {"coverage_pct": 0.0, "provider": "UnknownEarningsCalendar", "symbols_known": 0}

## Headline metrics (net of costs)

| Metric | All | In-sample | Out-of-sample |
|---|---:|---:|---:|
| Trades (sample size) | 263 | 168 | 95 |
| Win rate % | 38.40 | 41.67 | 32.63 |
| Average R (net) | -0.1605 | -0.1104 | -0.2492 |
| Expectancy R (net) | -0.1605 | -0.1104 | -0.2492 |
| Expectancy INR/trade | -735.01 | -531.87 | -1,094.24 |
| Profit factor | 0.6942 | 0.7797 | 0.5411 |
| Max drawdown (R, trade sequence) | 48.14 | 29.26 | 25.61 |
| Total R (net) | -42.21 | -18.54 | -23.67 |
| Net P&L (INR) | -193,307.29 | -89,354.33 | -103,952.95 |
| Charges (INR) | 47,820.74 | 30,064.50 | 17,756.24 |
| Avg holding days | 7.78 | 7.83 | 7.67 |
| Top-5 / total net profit % | N/A | N/A | N/A |
| Top-5 / gross profit % | 12.58 | 16.96 | 33.24 |

## Year by year (by exit year, all trades)

| Exit year | Trades | Win rate % | Avg R | Net P&L | Profit factor |
|---|---:|---:|---:|---:|---:|
| 2016 | 12 | 41.67 | -0.4021 | -23,188.31 | 0.2986 |
| 2017 | 32 | 50.00 | 0.1444 | 23,288.52 | 1.5153 |
| 2018 | 8 | 12.50 | -0.9035 | -33,959.41 | 0.0287 |
| 2019 | 7 | 57.14 | 0.0244 | -555.47 | 0.9662 |
| 2020 | 23 | 56.52 | 0.1007 | 12,054.63 | 1.2744 |
| 2021 | 41 | 43.90 | -0.0293 | -5,497.56 | 0.9480 |
| 2022 | 23 | 21.74 | -0.3793 | -44,927.68 | 0.3264 |
| 2023 | 40 | 32.50 | -0.1970 | -35,178.91 | 0.6718 |
| 2024 | 37 | 35.14 | -0.2889 | -54,108.22 | 0.4223 |
| 2025 | 34 | 32.35 | -0.1891 | -24,243.52 | 0.6828 |
| 2026 | 6 | 33.33 | -0.3895 | -6,991.34 | 0.2103 |

## In-sample parameter sensitivity (grid uses IS data only; OOS untouched)

| Axis | Variant | Trades | Win rate % | Avg R | Profit factor | Max DD R | Total R |
|---|---|---:|---:|---:|---:|---:|---:|
| default | default | 168 | 41.67 | -0.1082 | 0.7831 | 29.26 | -18.18 |
| fast_ema | fast_ema=15 | 167 | 41.32 | -0.1167 | 0.7677 | 29.26 | -19.49 |
| fast_ema | fast_ema=25 | 170 | 41.18 | -0.1191 | 0.7636 | 31.33 | -20.25 |
| slow_ema | slow_ema=40 | 144 | 41.67 | -0.1367 | 0.7356 | 29.12 | -19.69 |
| slow_ema | slow_ema=60 | 178 | 41.57 | -0.1188 | 0.7682 | 31.14 | -21.14 |
| stop_atr_buffer | stop_atr_buffer=0.5 | 94 | 38.30 | -0.2444 | 0.5478 | 30.79 | -22.97 |
| max_risk_atr | max_risk_atr=2.0 | 106 | 41.51 | -0.0998 | 0.8011 | 18.89 | -10.58 |
| max_risk_atr | max_risk_atr=3.0 | 388 | 42.01 | -0.1128 | 0.7355 | 57.35 | -43.76 |

## Caveats and assumptions

- Signals are evaluated on the completed daily close and enter at the next session's open; the entry-trigger gap rule can skip a signal.
- When a stop and a target are both touched in one bar, the stop is assumed to trigger first (pessimistic). Gap opens fill at the worse open.
- Overlapping positions across different symbols are allowed and each trade is sized from the configured capital without compounding; this is a trade-sequence study, not a capital-constrained portfolio simulation.
- Max drawdown is measured in R on cumulative net-R ordered by trade exit date, not as a capital-feasible portfolio drawdown.
- Adjusted prices are retroactively adjusted for splits/dividends; costs are modeled from config, not actual fills.
- Trades are assigned to in-sample or out-of-sample by signal date, so an in-sample trade may exit after the split date.
- The in-sample sensitivity grid uses data truncated at the split date (positions open there are closed at the split-date close, and a signal on the last truncated bar is skipped), so its default row can differ slightly from the headline in-sample block; out-of-sample data is evaluated once with the frozen default configuration and is never used for selection.
- Results calendar coverage is 0/499 symbols (UnknownEarningsCalendar); the results blackout may not be enforced for symbols flagged results_calendar_unknown.

## Run metadata

```json
{
  "elapsed_seconds": 516.69,
  "equity_curve": "cumulative net R ordered by exit date",
  "pandas": "3.1.2",
  "python": "3.15.2",
  "sample_size_all": 263,
  "sample_size_in_sample": 168,
  "sample_size_out_of_sample": 95,
  "trade_unit": "one signal-level trade per symbol, one position at a time"
}
```

*Personal use, not investment advice.*
