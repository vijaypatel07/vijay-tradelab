"""Causal technical indicators used by the Swing and Positional strategies.

Every function returns values aligned to the input index and uses only data up
to each row. Warm-up periods are NaN; callers treat NaN as "not passed".
"""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np
import pandas as pd

SeriesLike = pd.Series | np.ndarray | Iterable[float]


def _series(values: SeriesLike, index: pd.Index | None = None) -> pd.Series:
    if isinstance(values, pd.Series):
        return values.astype(float)
    return pd.Series(np.asarray(list(values), dtype=float), index=index)


def _result(values: np.ndarray, index: pd.Index) -> pd.Series:
    return pd.Series(values, index=index, dtype=float)


def ema(values: SeriesLike, period: int) -> pd.Series:
    """EMA with an SMA seed at the first full window, then alpha = 2/(n+1)."""
    s = _series(values)
    arr = s.to_numpy(dtype=float)
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if period <= 0 or n < period:
        return _result(out, s.index)
    seed_idx = None
    for end in range(period - 1, n):
        window = arr[end - period + 1 : end + 1]
        if np.all(np.isfinite(window)):
            out[end] = float(window.mean())
            seed_idx = end
            break
    if seed_idx is None:
        return _result(out, s.index)
    alpha = 2.0 / (period + 1.0)
    for i in range(seed_idx + 1, n):
        if math.isfinite(arr[i]):
            out[i] = alpha * arr[i] + (1.0 - alpha) * out[i - 1]
    return _result(out, s.index)


def sma(values: SeriesLike, period: int) -> pd.Series:
    s = _series(values)
    if period <= 0:
        return pd.Series(np.nan, index=s.index, dtype=float)
    return s.rolling(period, min_periods=period).mean()


def prior_mean(values: SeriesLike, period: int) -> pd.Series:
    """Mean of the previous ``period`` observations (current row excluded)."""
    return sma(values, period).shift(1)


def rolling_high_prior(high: SeriesLike, period: int) -> pd.Series:
    """Highest high of the previous ``period`` sessions (current excluded)."""
    s = _series(high)
    return s.rolling(period, min_periods=period).max().shift(1)


def rolling_low(values: SeriesLike, period: int) -> pd.Series:
    """Lowest low of the last ``period`` sessions including the current row."""
    s = _series(values)
    return s.rolling(period, min_periods=period).min()


def rolling_high(values: SeriesLike, period: int) -> pd.Series:
    """Highest high of the last ``period`` sessions including the current row."""
    s = _series(values)
    return s.rolling(period, min_periods=period).max()


def period_return(close: SeriesLike, lookback: int) -> pd.Series:
    s = _series(close)
    if lookback <= 0:
        return pd.Series(np.nan, index=s.index, dtype=float)
    return s / s.shift(lookback) - 1.0


def excess_return(
    close: SeriesLike,
    benchmark_close: SeriesLike,
    lookback: int,
) -> pd.Series:
    """Stock total return minus benchmark return over the same date window."""
    stock = _series(close)
    bench = _series(benchmark_close)
    if not isinstance(benchmark_close, pd.Series):
        bench.index = stock.index
    frame = pd.DataFrame({"stock": stock, "bench": bench}).sort_index()
    stock_ret = frame["stock"] / frame["stock"].shift(lookback) - 1.0
    bench_ret = frame["bench"] / frame["bench"].shift(lookback) - 1.0
    return (stock_ret - bench_ret).reindex(stock.index)


def _wilder_from_values(values: np.ndarray, period: int) -> np.ndarray:
    """Wilder average seeded with the mean of the first full period."""
    n = len(values)
    out = np.full(n, np.nan, dtype=float)
    if period <= 0 or n < period:
        return out
    seed = values[:period]
    if not np.all(np.isfinite(seed)):
        # find first finite full window
        start = None
        for end in range(period - 1, n):
            window = values[end - period + 1 : end + 1]
            if np.all(np.isfinite(window)):
                start = end
                out[end] = float(window.mean())
                break
        if start is None:
            return out
        first = start + 1
    else:
        out[period - 1] = float(seed.mean())
        first = period
    for i in range(first, n):
        if math.isfinite(values[i]):
            out[i] = (out[i - 1] * (period - 1) + values[i]) / period
    return out


def true_range(high: SeriesLike, low: SeriesLike, close: SeriesLike) -> pd.Series:
    h = _series(high)
    l = _series(low)
    c = _series(close)
    prev_c = c.shift(1)
    tr = pd.concat(
        [h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1
    ).max(axis=1, skipna=True)
    # First bar has no previous close: TR is just high-low.
    if len(tr):
        tr.iloc[0] = h.iloc[0] - l.iloc[0]
    return tr.astype(float)


def wilder_atr(
    high: SeriesLike,
    low: SeriesLike,
    close: SeriesLike,
    period: int = 14,
) -> pd.Series:
    tr = true_range(high, low, close)
    arr = tr.to_numpy(dtype=float)
    out = _wilder_from_values(arr, period)
    return pd.Series(out, index=tr.index, dtype=float)


def wilder_rsi(close: SeriesLike, period: int = 14) -> pd.Series:
    s = _series(close)
    arr = s.to_numpy(dtype=float)
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if period <= 0 or n <= period:
        return pd.Series(out, index=s.index, dtype=float)
    deltas = np.diff(arr, prepend=np.nan)
    gains = np.where(np.isfinite(deltas), np.maximum(deltas, 0.0), np.nan)
    losses = np.where(np.isfinite(deltas), np.maximum(-deltas, 0.0), np.nan)
    seed_g = gains[1 : period + 1]
    seed_l = losses[1 : period + 1]
    if not (np.all(np.isfinite(seed_g)) and np.all(np.isfinite(seed_l))):
        return pd.Series(out, index=s.index, dtype=float)
    avg_g = float(seed_g.mean())
    avg_l = float(seed_l.mean())

    def _rsi(g: float, l: float) -> float:
        if l == 0.0:
            return 100.0 if g > 0.0 else 50.0
        if g == 0.0:
            return 0.0
        rs = g / l
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _rsi(avg_g, avg_l)
    for i in range(period + 1, n):
        if not (math.isfinite(gains[i]) and math.isfinite(losses[i])):
            continue
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i] = _rsi(avg_g, avg_l)
    return pd.Series(out, index=s.index, dtype=float)


def wilder_adx(
    high: SeriesLike,
    low: SeriesLike,
    close: SeriesLike,
    period: int = 14,
) -> pd.Series:
    """Wilder ADX(period).

    +DI/-DI use Wilder averages seeded at index period-1; DX starts there and
    the first ADX is the mean of the first ``period`` DX values, then smoothed
    with Wilder's method.
    """
    h = _series(high).to_numpy(dtype=float)
    l = _series(low).to_numpy(dtype=float)
    c = _series(close).to_numpy(dtype=float)
    n = len(h)
    idx = _series(high).index
    out = np.full(n, np.nan, dtype=float)
    if period <= 0 or n < 2 * period:
        return pd.Series(out, index=idx, dtype=float)

    tr = np.zeros(n, dtype=float)
    plus_dm = np.zeros(n, dtype=float)
    minus_dm = np.zeros(n, dtype=float)
    tr[0] = h[0] - l[0]
    for i in range(1, n):
        prev_c = c[i - 1]
        tr[i] = max(h[i] - l[i], abs(h[i] - prev_c), abs(l[i] - prev_c))
        up = h[i] - h[i - 1]
        down = l[i - 1] - l[i]
        plus_dm[i] = up if (up > down and up > 0.0) else 0.0
        minus_dm[i] = down if (down > up and down > 0.0) else 0.0

    atr_s = _wilder_from_values(tr, period)
    plus_s = _wilder_from_values(plus_dm, period)
    minus_s = _wilder_from_values(minus_dm, period)

    plus_di = np.full(n, np.nan, dtype=float)
    minus_di = np.full(n, np.nan, dtype=float)
    dx = np.full(n, np.nan, dtype=float)
    for i in range(period - 1, n):
        if not (math.isfinite(atr_s[i]) and math.isfinite(plus_s[i]) and math.isfinite(minus_s[i])):
            continue
        if atr_s[i] <= 0.0:
            pdi = 0.0
            mdi = 0.0
        else:
            pdi = 100.0 * plus_s[i] / atr_s[i]
            mdi = 100.0 * minus_s[i] / atr_s[i]
        plus_di[i] = pdi
        minus_di[i] = mdi
        total = pdi + mdi
        dx[i] = 0.0 if total <= 0.0 else 100.0 * abs(pdi - mdi) / total

    first_dx = period - 1
    last_seed = first_dx + period - 1
    if last_seed >= n:
        return pd.Series(out, index=idx, dtype=float)
    seed = dx[first_dx : last_seed + 1]
    if not np.all(np.isfinite(seed)):
        return pd.Series(out, index=idx, dtype=float)
    out[last_seed] = float(seed.mean())
    for i in range(last_seed + 1, n):
        if math.isfinite(dx[i]):
            out[i] = (out[i - 1] * (period - 1) + dx[i]) / period
    return pd.Series(out, index=idx, dtype=float)


def pivot_highs(
    high: SeriesLike,
    left: int = 5,
    right: int = 5,
) -> pd.Series:
    """Boolean pivot-high marks. A mark at i requires ``right`` later bars to exist."""
    s = _series(high)
    arr = s.to_numpy(dtype=float)
    n = len(arr)
    marks = np.zeros(n, dtype=bool)
    width = left + right + 1
    if left < 1 or right < 1 or n < width:
        return pd.Series(marks, index=s.index, dtype=bool)
    windows = np.lib.stride_tricks.sliding_window_view(arr, width)
    center = windows[:, left]
    left_max = windows[:, :left].max(axis=1)
    right_max = windows[:, left + 1 :].max(axis=1)
    # NaN anywhere makes the maximum NaN and the strict comparison False, which
    # matches the original per-window finite check.
    marks[left : n - right] = (center > left_max) & (center > right_max)
    return pd.Series(marks, index=s.index, dtype=bool)


def pivot_lows(
    low: SeriesLike,
    left: int = 5,
    right: int = 5,
) -> pd.Series:
    s = _series(low)
    arr = s.to_numpy(dtype=float)
    n = len(arr)
    marks = np.zeros(n, dtype=bool)
    width = left + right + 1
    if left < 1 or right < 1 or n < width:
        return pd.Series(marks, index=s.index, dtype=bool)
    windows = np.lib.stride_tricks.sliding_window_view(arr, width)
    center = windows[:, left]
    left_min = windows[:, :left].min(axis=1)
    right_min = windows[:, left + 1 :].min(axis=1)
    marks[left : n - right] = (center < left_min) & (center < right_min)
    return pd.Series(marks, index=s.index, dtype=bool)


def percentile_rank(value: float, population: Iterable[float]) -> float:
    """Rank one value in a population: 0 = lowest, 100 = highest.

    Uses the average rank for ties and ``(rank - 1) / (n - 1) * 100`` so the
    top and bottom of a population map to 100 and 0. Returns NaN when fewer
    than two finite observations exist or value is NaN.
    """
    if value is None or not math.isfinite(value):
        return float("nan")
    clean = np.asarray([x for x in population if x is not None and math.isfinite(float(x))], dtype=float)
    n = len(clean)
    if n < 2:
        return float("nan")
    less = int(np.sum(clean < value))
    equal = int(np.sum(clean == value))
    avg_rank = less + (equal + 1) / 2.0  # 1-based average rank
    return (avg_rank - 1.0) / (n - 1.0) * 100.0


def row_percentile_ranks(df: pd.DataFrame) -> pd.DataFrame:
    """Vectorised row-wise percentile ranks matching ``percentile_rank``."""
    values = df.to_numpy(dtype=float)
    out = np.full(values.shape, np.nan, dtype=float)
    for row_idx in range(values.shape[0]):
        row = values[row_idx]
        mask = np.isfinite(row)
        n = int(mask.sum())
        if n < 2:
            continue
        valid = row[mask]
        order = valid.argsort(kind="mergesort")
        sorted_vals = valid[order]
        ranks = np.empty(n, dtype=float)
        # average ranks for ties (1-based)
        i = 0
        while i < n:
            j = i
            while j + 1 < n and sorted_vals[j + 1] == sorted_vals[i]:
                j += 1
            avg_rank = (i + 1 + j + 1) / 2.0
            ranks[order[i : j + 1]] = avg_rank
            i = j + 1
        pct = (ranks - 1.0) / (n - 1.0) * 100.0
        out[row_idx, mask] = pct
    return pd.DataFrame(out, index=df.index, columns=df.columns)
