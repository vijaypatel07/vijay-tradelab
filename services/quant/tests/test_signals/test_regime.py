from __future__ import annotations

import numpy as np
import pandas as pd

from signals.config import load_config
from signals.indicators import sma
from signals.regime import evaluate_regime


def _nifty(n: int = 260, rising: bool = True) -> pd.Series:
    dates = pd.bdate_range("2024-01-01", periods=n)
    values = np.linspace(10_000.0, 14_000.0, n) if rising else np.linspace(14_000.0, 10_000.0, n)
    return pd.Series(values, index=dates)


def test_regime_allows_when_nifty_above_ma_and_breadth_above_min() -> None:
    cfg = load_config()
    nifty = _nifty()
    last = nifty.index[-1]
    state = evaluate_regime(
        nifty,
        last,
        cfg,
        breadth_pct=40.0,
        breadth_coverage_pct=90.0,
        breadth_available=True,
        nifty_sma_series=sma(nifty, cfg.regime.nifty_ma_length),
    )
    assert state.allow_new_buy is True
    assert state.nifty_above_sma is True
    assert state.breadth_available is True
    assert "regime_breadth_below_min" not in state.flags


def test_regime_blocks_below_breadth_or_below_nifty_ma() -> None:
    cfg = load_config()
    rising = _nifty()
    last = rising.index[-1]
    ma = sma(rising, cfg.regime.nifty_ma_length)
    low_breadth = evaluate_regime(
        rising, last, cfg, breadth_pct=39.9, breadth_coverage_pct=90.0,
        breadth_available=True, nifty_sma_series=ma,
    )
    assert low_breadth.allow_new_buy is False
    assert "regime_breadth_below_min" in low_breadth.flags

    falling = _nifty(rising=False)
    falling_last = falling.index[-1]
    below = evaluate_regime(
        falling, falling_last, cfg, breadth_pct=80.0, breadth_coverage_pct=90.0,
        breadth_available=True, nifty_sma_series=sma(falling, cfg.regime.nifty_ma_length),
    )
    assert below.nifty_above_sma is False
    assert below.allow_new_buy is False
    assert "regime_nifty_below_ma" in below.flags


def test_regime_missing_breadth_falls_back_to_nifty_only_and_flags() -> None:
    cfg = load_config()
    nifty = _nifty()
    last = nifty.index[-1]
    state = evaluate_regime(
        nifty, last, cfg, breadth_pct=None, breadth_coverage_pct=None,
        breadth_available=False, nifty_sma_series=sma(nifty, cfg.regime.nifty_ma_length),
    )
    assert state.nifty_above_sma is True
    assert state.breadth_available is False
    assert state.allow_new_buy is True
    assert "breadth_unavailable" in state.flags
    assert "breadth unavailable" in state.explanation


def test_regime_insufficient_nifty_data_blocks() -> None:
    cfg = load_config()
    short = _nifty(100)
    last = short.index[-1]
    state = evaluate_regime(
        short, last, cfg, breadth_pct=80.0, breadth_coverage_pct=90.0, breadth_available=True,
    )
    assert state.allow_new_buy is False
    assert "nifty_data_insufficient" in state.flags
