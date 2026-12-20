from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from signals.indicators import (
    ema,
    excess_return,
    period_return,
    percentile_rank,
    pivot_highs,
    pivot_lows,
    prior_mean,
    rolling_high_prior,
    rolling_low,
    row_percentile_ranks,
    sma,
    wilder_adx,
    wilder_atr,
    wilder_rsi,
)


def test_ema_sma_seed_and_recursion() -> None:
    out = ema(pd.Series([10.0, 11.0, 12.0, 20.0, 18.0]), 3)
    assert math.isnan(out.iloc[0]) and math.isnan(out.iloc[1])
    assert out.iloc[2] == pytest.approx(11.0)
    assert out.iloc[3] == pytest.approx(15.5)
    assert out.iloc[4] == pytest.approx(16.75)
    # linear series: seed at idx2 = 2, then 0.5*4+0.5*2 = 3, steadily catching up
    lin = ema(pd.Series(np.arange(1.0, 11.0)), 3)
    assert lin.iloc[3] == pytest.approx(3.0)
    assert lin.iloc[9] == pytest.approx(9.0)


def test_sma_and_prior_helpers() -> None:
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert sma(s, 2).tolist()[1:] == [1.5, 2.5, 3.5, 4.5]
    assert math.isnan(prior_mean(s, 2).iloc[1])
    assert prior_mean(s, 2).iloc[2] == pytest.approx(1.5)
    assert prior_mean(s, 2).iloc[4] == pytest.approx(3.5)


def test_prior_breakout_high_excludes_current_and_rolling_low_includes() -> None:
    high = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    low = pd.Series([5.0, 4.0, 3.0, 2.0, 1.0])
    bh = rolling_high_prior(high, 3)
    assert math.isnan(bh.iloc[2])
    assert bh.iloc[3] == pytest.approx(3.0)
    assert bh.iloc[4] == pytest.approx(4.0)
    rl = rolling_low(low, 3)
    assert rl.iloc[2] == pytest.approx(3.0)
    assert rl.iloc[3] == pytest.approx(2.0)
    assert rl.iloc[4] == pytest.approx(1.0)


def test_wilder_atr_constant_range() -> None:
    n = 30
    high = pd.Series([10.0] * n)
    low = pd.Series([9.0] * n)
    close = pd.Series([9.5] * n)
    atr = wilder_atr(high, low, close, 14)
    assert atr.iloc[:13].isna().all()
    assert atr.iloc[13] == pytest.approx(1.0)
    assert atr.iloc[-1] == pytest.approx(1.0)


def test_wilder_rsi_monotonic_and_known_mixed_values() -> None:
    up = wilder_rsi(pd.Series(np.arange(1.0, 20.0)), 14)
    assert math.isnan(up.iloc[13])
    assert up.iloc[14] == pytest.approx(100.0)  # first RSI needs 14 changes
    assert up.iloc[-1] == pytest.approx(100.0)
    down = wilder_rsi(pd.Series(np.arange(20.0, 1.0, -1.0)), 14)
    assert down.iloc[14] == pytest.approx(0.0)
    assert down.iloc[-1] == pytest.approx(0.0)
    # period=2 hand calculation: deltas [NA, +1, +1, -1, 0]
    mixed = wilder_rsi(pd.Series([1.0, 2.0, 3.0, 2.0, 2.0]), 2)
    assert math.isnan(mixed.iloc[1])
    assert mixed.iloc[2] == pytest.approx(100.0)
    assert mixed.iloc[3] == pytest.approx(50.0)
    assert mixed.iloc[4] == pytest.approx(50.0)


def test_wilder_adx_trending_and_flat_markets() -> None:
    n = 45
    up_high = pd.Series(np.arange(n) + 2.0)
    up_low = pd.Series(np.arange(n) + 1.0)
    up_close = pd.Series(np.arange(n) + 1.5)
    adx_up = wilder_adx(up_high, up_low, up_close, 14)
    assert adx_up.iloc[:26].isna().all()
    assert adx_up.iloc[26] == pytest.approx(100.0)
    assert adx_up.iloc[-1] == pytest.approx(100.0)

    down_high = pd.Series(np.arange(n, 0, -1) + 2.0)
    down_low = pd.Series(np.arange(n, 0, -1) + 1.0)
    down_close = pd.Series(np.arange(n, 0, -1) + 1.5)
    adx_down = wilder_adx(down_high, down_low, down_close, 14)
    assert adx_down.iloc[26] == pytest.approx(100.0)

    flat_h = pd.Series([2.0] * n)
    flat_l = pd.Series([1.0] * n)
    flat_c = pd.Series([1.5] * n)
    adx_flat = wilder_adx(flat_h, flat_l, flat_c, 14)
    assert adx_flat.iloc[26] == pytest.approx(0.0)
    assert adx_flat.iloc[-1] == pytest.approx(0.0)


def test_pivot_highs_and_lows_strict_windows() -> None:
    high = pd.Series([1.0, 2.0, 5.0, 3.0, 2.0, 4.0, 6.0, 5.0, 3.0])
    marks = pivot_highs(high, left=2, right=2)
    assert marks.tolist() == [False, False, True, False, False, False, True, False, False]
    # idx 6 has only 2 bars to the right (indices 7,8), so it is marked once confirmed.
    low = pd.Series([5.0, 4.0, 1.0, 3.0, 4.0, 2.0, 0.5, 1.0, 3.0])
    lows = pivot_lows(low, left=2, right=2)
    assert lows.tolist() == [False, False, True, False, False, False, True, False, False]


def test_relative_returns_and_excess_returns() -> None:
    idx = pd.bdate_range("2024-01-01", periods=30)
    stock = pd.Series(100.0 * (1.01 ** np.arange(30)), index=idx)
    bench = pd.Series(100.0 * (1.005 ** np.arange(30)), index=idx)
    ret = period_return(stock, 10)
    assert math.isnan(ret.iloc[9])
    assert ret.iloc[10] == pytest.approx(1.01**10 - 1)
    ex = excess_return(stock, bench, 10)
    assert ex.iloc[10] == pytest.approx((1.01**10 - 1) - (1.005**10 - 1))


def test_percentile_rank_and_vectorised_row_ranks() -> None:
    values = [1.0, 2.0, 3.0, 4.0]
    assert percentile_rank(1.0, values) == pytest.approx(0.0)
    assert percentile_rank(2.0, values) == pytest.approx(33.333333, abs=1e-4)
    assert percentile_rank(4.0, values) == pytest.approx(100.0)
    assert percentile_rank(2.5, [1.0, 2.0, 3.0, 4.0]) == pytest.approx(50.0)
    assert math.isnan(percentile_rank(1.0, [1.0]))

    frame = pd.DataFrame(
        {
            "a": [1.0, np.nan, 5.0],
            "b": [2.0, 2.0, 5.0],
            "c": [3.0, 3.0, 5.0],
            "d": [4.0, 4.0, 1.0],
        }
    )
    ranks = row_percentile_ranks(frame)
    assert math.isnan(ranks.iloc[0, 0]) or ranks.iloc[0, 0] == pytest.approx(0.0)
    assert ranks.iloc[0, 3] == pytest.approx(100.0)
    # NaN ignored: row 1 has [2,3,4] => 0, 50, 100
    assert ranks.iloc[1, 1] == pytest.approx(0.0)
    assert ranks.iloc[1, 2] == pytest.approx(50.0)
    assert ranks.iloc[1, 3] == pytest.approx(100.0)
    # Ties at top: 5,5,5 => 1-based average rank 3 of 4 => 66.67; bottom 1 => 0
    assert ranks.iloc[2, 0] == pytest.approx(66.666667, abs=1e-4)
    assert ranks.iloc[2, 1] == pytest.approx(66.666667, abs=1e-4)
    assert ranks.iloc[2, 3] == pytest.approx(0.0)
