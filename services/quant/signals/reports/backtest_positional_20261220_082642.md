# POSITIONAL Backtest Report

> **SURVIVORSHIP BIAS WARNING: this backtest applies the current Nifty 500 constituent list to historical dates, and free Yahoo Finance data has no reliable delisted/removed/merged names. Results are therefore biased optimistic; treat them as research, not an expected return.**

- Generated: 2026-12-20T08:26:42.610492+05:30
- Period: 2016-01-01 to 2026-12-18 (IS/OOS split date 2023-09-01, fraction 0.7)
- Config hash: 7406a0d419c0027c
- Universe: nifty500 (499 loaded / 500 requested)
- Data coverage: {"warmup_fetch_start": "2012-12-24", "fetch_end": "2026-12-18", "symbols_loaded": 499, "symbols_failed_or_empty": 1, "failed_examples": {"BAGMANE": "Failed to fetch daily history for BAGMANE.NS: No adjusted daily history returned for BAGMANE.NS."}, "symbols_listed_after_start": 184, "symbols_with_lt_252_sessions_total": 9, "first_session": "2012-12-24", "last_session": "2026-12-18", "benchmark_first": "2012-12-24", "benchmark_last": "2026-12-18", "symbols_tested": 499, "symbols_skipped": 1}
- Skipped entries: {"trail_exit_scheduled": 858, "gap_below_trigger": 58, "plan_invalid_at_open:RISK_TOO_WIDE": 180, "signal_on_last_bar": 1}
- Results calendar coverage: {"provider": "UnknownEarningsCalendar", "symbols_known": 0, "coverage_pct": 0.0}

## Headline metrics (net of costs)

| Metric | All | In-sample | Out-of-sample |
|---|---:|---:|---:|
| Trades (sample size) | 957 | 677 | 280 |
| Win rate % | 38.56 | 40.77 | 33.21 |
| Average R (net) | 0.1992 | 0.2671 | 0.0351 |
| Expectancy R (net) | 0.1992 | 0.2671 | 0.0351 |
| Expectancy INR/trade | 980.82 | 1,316.37 | 169.52 |
| Profit factor | 1.7791 | 2.1182 | 1.1164 |
| Max drawdown (R, trade sequence) | 29.15 | 24.59 | 29.15 |
| Total R (net) | 190.67 | 180.84 | 9.83 |
| Net P&L (INR) | 938,647.87 | 891,181.46 | 47,466.40 |
| Charges (INR) | 73,392.05 | 52,075.86 | 21,316.19 |
| Avg holding days | 44.82 | 48.23 | 36.56 |
| Top-5 / total net profit % | 8.31 | 8.70 | 160.25 |
| Top-5 / gross profit % | 3.64 | 4.59 | 16.70 |

## Year by year (by exit year, all trades)

| Exit year | Trades | Win rate % | Avg R | Net P&L | Profit factor |
|---|---:|---:|---:|---:|---:|
| 2016 | 83 | 34.94 | 0.0945 | 34,628.18 | 1.3238 |
| 2017 | 103 | 45.63 | 0.3343 | 172,112.46 | 2.5820 |
| 2018 | 78 | 38.46 | 0.1680 | 65,350.06 | 1.6851 |
| 2019 | 68 | 14.71 | -0.2629 | -88,158.64 | 0.1836 |
| 2020 | 86 | 40.70 | 0.0694 | 28,876.70 | 1.2655 |
| 2021 | 101 | 57.43 | 0.8179 | 406,198.14 | 5.9102 |
| 2022 | 74 | 22.97 | -0.2055 | -73,330.28 | 0.4254 |
| 2023 | 91 | 52.75 | 0.5881 | 266,356.43 | 4.3955 |
| 2024 | 103 | 43.69 | 0.3612 | 183,156.32 | 2.3782 |
| 2025 | 93 | 20.43 | -0.1758 | -80,370.36 | 0.4281 |
| 2026 | 77 | 40.26 | 0.0705 | 23,828.86 | 1.2076 |

## In-sample parameter sensitivity (grid uses IS data only; OOS untouched)

| Axis | Variant | Trades | Win rate % | Avg R | Profit factor | Max DD R | Total R |
|---|---|---:|---:|---:|---:|---:|---:|
| default | default | 677 | 41.06 | 0.2491 | 2.0476 | 24.59 | 168.62 |
| weekly_fast_ema | weekly_fast_ema=8 | 677 | 41.06 | 0.2491 | 2.0476 | 24.59 | 168.62 |
| weekly_fast_ema | weekly_fast_ema=12 | 677 | 41.06 | 0.2491 | 2.0476 | 24.59 | 168.62 |
| weekly_slow_ema | weekly_slow_ema=25 | 676 | 41.12 | 0.2503 | 2.0550 | 24.59 | 169.20 |
| weekly_slow_ema | weekly_slow_ema=35 | 677 | 41.06 | 0.2491 | 2.0476 | 24.59 | 168.62 |
| stop_atr_buffer | stop_atr_buffer=0.75 | 474 | 40.51 | 0.2361 | 2.0582 | 19.44 | 111.91 |
| max_risk_atr | max_risk_atr=3.0 | 275 | 40.73 | 0.2567 | 2.0167 | 13.52 | 70.58 |
| max_risk_atr | max_risk_atr=4.0 | 1003 | 44.27 | 0.2757 | 2.3287 | 33.90 | 276.52 |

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
  "elapsed_seconds": 727.42,
  "equity_curve": "cumulative net R ordered by exit date",
  "pandas": "3.1.2",
  "python": "3.15.2",
  "sample_size_all": 957,
  "sample_size_in_sample": 677,
  "sample_size_out_of_sample": 280,
  "trade_unit": "one signal-level trade per symbol, one position at a time"
}
```

*Personal use, not investment advice.*
