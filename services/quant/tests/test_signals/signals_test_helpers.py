"""Deterministic offline fixtures for the signals test-suite."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pandas as pd

from signals.calendar import ExchangeCalendar
from signals.config import SignalConfig
from signals.engine import evaluate_latest
from signals.models import (
    EARNINGS_UNKNOWN,
    CoreSignal,
    EarningsInfo,
    EvaluationContext,
    RegimeState,
)
from signals.prepared import PreparedSymbol, prepare_symbol
from signals.regime import evaluate_regime

CLEAN_YEARS = frozenset({2022, 2023, 2024, 2025, 2026, 2027})


def clean_calendar() -> ExchangeCalendar:
    return ExchangeCalendar(
        exchange="NSE",
        holidays=frozenset(),
        covered_years=CLEAN_YEARS,
    )


def _frame_from_closes(
    dates: pd.DatetimeIndex,
    close: np.ndarray,
    volume: np.ndarray,
    *,
    wick: float = 0.004,
) -> pd.DataFrame:
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) * (1.0 + wick)
    low = np.minimum(open_, close) * (1.0 - wick)
    frame = pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": volume},
        index=dates,
    )
    frame.index.name = "date"
    return frame


def base_uptrend(
    *,
    seed: int = 3,
    n: int = 420,
    start: str = "2024-01-01",
    drift: float = 0.0015,
    noise: float = 0.003,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range(start, periods=n)
    returns = drift + rng.normal(0.0, noise, n)
    close = 100.0 * np.cumprod(1.0 + returns)
    volume = rng.integers(800_000, 1_200_000, n).astype(float)
    return _frame_from_closes(dates, close, volume)


def _flatten_last(frame: pd.DataFrame, sessions: int, amplitude: float) -> None:
    base = frame["close"].iloc[-sessions - 1]
    n = len(frame)
    for k, j in enumerate(range(-sessions, 0)):
        c = base * (1.0 + amplitude * np.sin(k * 0.5))
        frame.iloc[j, frame.columns.get_loc("close")] = c
        frame.iloc[j, frame.columns.get_loc("open")] = c * (1.0 + 0.0008 * (-1) ** k)
        frame.iloc[j, frame.columns.get_loc("high")] = c * 1.004
        frame.iloc[j, frame.columns.get_loc("low")] = c * 0.996


def _breakout_bar(frame: pd.DataFrame, lookback: int, close_mult: float, vol_mult: float) -> None:
    prev_high = float(frame["high"].iloc[-lookback - 1 : -1].max())
    c = prev_high * close_mult
    frame.iloc[-1, frame.columns.get_loc("close")] = c
    frame.iloc[-1, frame.columns.get_loc("high")] = c * 1.002
    frame.iloc[-1, frame.columns.get_loc("low")] = prev_high * 0.997
    frame.iloc[-1, frame.columns.get_loc("open")] = prev_high * 0.999
    frame.iloc[-1, frame.columns.get_loc("volume")] = (
        float(frame["volume"].iloc[-21:-1].mean()) * vol_mult
    )


def swing_breakout_frame(seed: int = 3) -> pd.DataFrame:
    frame = base_uptrend(seed=seed, n=420)
    _flatten_last(frame, sessions=10, amplitude=0.0004)
    _breakout_bar(frame, lookback=20, close_mult=1.012, vol_mult=2.6)
    return frame


def positional_breakout_frame(seed: int = 1) -> pd.DataFrame:
    frame = base_uptrend(
        seed=seed, n=520, start="2023-06-01", drift=0.0018, noise=0.003
    )
    _flatten_last(frame, sessions=40, amplitude=0.006)
    _breakout_bar(frame, lookback=55, close_mult=1.012, vol_mult=2.6)
    return frame


def _pullback_bars(
    frame: pd.DataFrame,
    *,
    days: int,
    step: float,
    bounce: float,
    signal_vol_ratio: float = 0.6,
) -> pd.DataFrame:
    n = len(frame)
    start = float(frame["close"].iloc[-days - 1])
    for k in range(days):
        j = n - days + k
        if k < days - 1:
            c = start * (1.0 - step * (k + 1))
            frame.iloc[j, frame.columns.get_loc("close")] = c
            frame.iloc[j, frame.columns.get_loc("open")] = c * (1.0 + step * 0.5)
            frame.iloc[j, frame.columns.get_loc("high")] = c * (1.0 + step * 0.8)
            frame.iloc[j, frame.columns.get_loc("low")] = c * (1.0 - step * 0.5)
        else:
            prev_c = float(frame["close"].iloc[j - 1])
            prev_h = float(frame["high"].iloc[j - 1])
            c = max(prev_h * 1.003, prev_c * (1.0 + bounce))
            frame.iloc[j, frame.columns.get_loc("close")] = c
            frame.iloc[j, frame.columns.get_loc("open")] = prev_c * 1.002
            frame.iloc[j, frame.columns.get_loc("high")] = c * 1.002
            frame.iloc[j, frame.columns.get_loc("low")] = min(prev_c * 0.998, prev_h * 1.001)
            frame.iloc[j, frame.columns.get_loc("volume")] = (
                float(frame["volume"].iloc[-21:-1].mean()) * signal_vol_ratio
            )
    return frame


def swing_pullback_frame(seed: int = 1) -> pd.DataFrame:
    frame = base_uptrend(seed=seed, n=420)
    return _pullback_bars(frame, days=4, step=0.008, bounce=0.008, signal_vol_ratio=0.6)


def positional_pullback_frame(seed: int = 1) -> pd.DataFrame:
    frame = base_uptrend(
        seed=seed, n=520, start="2023-06-01", drift=0.0018, noise=0.003
    )
    _flatten_last(frame, sessions=40, amplitude=0.006)
    return _pullback_bars(frame, days=3, step=0.006, bounce=0.008, signal_vol_ratio=0.6)


def nifty_for(dates: pd.DatetimeIndex) -> pd.Series:
    values = np.linspace(10_000.0, 15_000.0, len(dates))
    return pd.Series(values, index=dates, dtype=float)


def make_regime(
    frame: pd.DataFrame,
    cfg: SignalConfig,
    *,
    breadth_pct: float | None = 62.0,
    breadth_coverage_pct: float | None = 90.0,
    breadth_available: bool = True,
) -> RegimeState:
    nifty = nifty_for(pd.DatetimeIndex(frame.index))
    return evaluate_regime(
        nifty,
        frame.index[-1],
        cfg,
        breadth_pct=breadth_pct,
        breadth_coverage_pct=breadth_coverage_pct,
        breadth_available=breadth_available,
        nifty_sma_series=nifty.rolling(cfg.regime.nifty_ma_length).mean(),
    )


def make_context(
    frame: pd.DataFrame,
    cfg: SignalConfig,
    *,
    regime: RegimeState | None = None,
    universe_status: str = "member",
    has_rank: bool = True,
    swing_rs_pct: float | None = 88.0,
    positional_rs_pct: float | None = 88.0,
    fallback_excess_6m: float | None = 0.15,
    earnings: EarningsInfo | None = None,
    flags: tuple[str, ...] = (),
    holiday_calendar_partial: bool = False,
) -> EvaluationContext:
    as_of = frame.index[-1].date()
    return EvaluationContext(
        as_of=as_of,
        exchange="NSE",
        regime=regime if regime is not None else make_regime(frame, cfg),
        universe_status=universe_status,
        universe_has_rank=has_rank,
        swing_rs_pct=swing_rs_pct if has_rank else None,
        positional_rs_pct=positional_rs_pct if has_rank else None,
        fallback_excess_6m=fallback_excess_6m,
        earnings=earnings
        if earnings is not None
        else EarningsInfo(status=EARNINGS_UNKNOWN, source="test"),
        flags=flags,
        holiday_calendar_partial=holiday_calendar_partial,
        data_source="TEST_FIXTURE",
    )


def evaluate_frame(
    frame: pd.DataFrame,
    mode: str,
    cfg: SignalConfig,
    *,
    calendar: ExchangeCalendar | None = None,
    context: EvaluationContext | None = None,
    context_overrides: dict | None = None,
) -> tuple[CoreSignal, PreparedSymbol]:
    cal = calendar or clean_calendar()
    prepared = prepare_symbol("TEST", frame, mode, cfg, cal)
    ctx = context or make_context(frame, cfg)
    if context_overrides:
        ctx = replace(ctx, **context_overrides)
    signal = evaluate_latest(prepared, ctx, cfg)
    return signal, prepared
