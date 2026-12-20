"""Point-in-time indicator preparation for one symbol and mode."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

import numpy as np
import pandas as pd

from .calendar import ExchangeCalendar
from .config import SignalConfig
from .data import DataUnavailableError, normalize_daily_frame, to_weekly
from .indicators import (
    ema,
    pivot_highs,
    prior_mean,
    rolling_high,
    rolling_high_prior,
    rolling_low,
    wilder_adx,
    wilder_atr,
    wilder_rsi,
)


def _arr(series: pd.Series) -> np.ndarray:
    return series.to_numpy(dtype=float, copy=True)


@dataclass(frozen=True)
class DailyArrays:
    dates: pd.DatetimeIndex
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    ema_fast: np.ndarray
    ema_slow: np.ndarray
    atr: np.ndarray
    rsi: np.ndarray
    adx: np.ndarray
    vol_avg_prior: np.ndarray
    breakout_high: np.ndarray
    stop_low: np.ndarray
    high_lookback: np.ndarray
    pivot_high: np.ndarray


@dataclass(frozen=True)
class WeeklyArrays:
    dates: pd.DatetimeIndex
    available_from: tuple[Optional[date], ...]
    available_ordinal: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    ema_fast: np.ndarray
    ema_slow: np.ndarray
    ema_trail: np.ndarray
    atr: np.ndarray
    stop_low: np.ndarray


@dataclass(frozen=True)
class PreparedSymbol:
    symbol: str
    mode: str
    config: SignalConfig
    calendar: ExchangeCalendar
    daily_frame: pd.DataFrame
    weekly_frame: pd.DataFrame
    d: DailyArrays
    w: WeeklyArrays

    def weekly_pos_for(self, as_of: date) -> int | None:
        """Index of the latest completed weekly bar available by ``as_of``."""
        if len(self.w.available_ordinal) == 0:
            return None
        target = as_of.toordinal() if isinstance(as_of, date) else pd.Timestamp(as_of).date().toordinal()
        idx = int(np.searchsorted(self.w.available_ordinal, target, side="right")) - 1
        if idx < 0:
            return None
        if self.w.available_from[idx] is None or self.w.available_from[idx] > pd.Timestamp(as_of).date():
            return None
        return idx

    def pos_for(self, as_of: date) -> int | None:
        ts = pd.Timestamp(as_of)
        if ts not in self.d.dates:
            return None
        return int(self.d.dates.get_loc(ts))

    def weekly_positions(self) -> np.ndarray:
        """Vectorized equivalent of :meth:`weekly_pos_for` for every daily bar."""
        n = len(self.d.dates)
        if n == 0 or len(self.w.available_ordinal) == 0:
            return np.full(n, -1, dtype=np.int64)
        # date.toordinal() == days since 1970-01-01 + 719163.
        day_ord = np.asarray(self.d.dates.values, dtype="datetime64[D]").astype(np.int64) + 719163
        wpos = np.searchsorted(self.w.available_ordinal, day_ord, side="right") - 1
        valid = wpos >= 0
        clipped = np.where(valid, wpos, 0)
        avail = self.w.available_ordinal[clipped] if valid.any() else np.array([], dtype=np.int64)
        if valid.any():
            valid &= avail >= 0
        return np.where(valid, wpos, -1).astype(np.int64)


def prepare_symbol(
    symbol: str,
    daily: pd.DataFrame,
    mode: str,
    config: SignalConfig,
    calendar: ExchangeCalendar,
) -> PreparedSymbol:
    """Compute every causal daily/weekly indicator for a symbol once."""
    clean = normalize_daily_frame(daily)
    if not clean.empty:
        # Yahoo sometimes emits flat, zero-volume placeholder bars on exchange
        # holidays; only bars on actual trading sessions may enter indicators.
        keep = np.fromiter(
            (calendar.is_trading_day(ts.date()) for ts in clean.index),
            dtype=bool,
            count=len(clean),
        )
        clean = clean.loc[keep]
    if clean.empty:
        raise DataUnavailableError(f"No usable daily bars for {symbol}.", ticker=symbol)
    weekly = to_weekly(clean, calendar)

    high = clean["high"].to_numpy(dtype=float)
    low = clean["low"].to_numpy(dtype=float)
    close = clean["close"].to_numpy(dtype=float)
    open_ = clean["open"].to_numpy(dtype=float)
    volume = clean["volume"].to_numpy(dtype=float)

    if mode == "swing":
        cfg = config.swing
        fast_len, slow_len = cfg.fast_ema_length, cfg.slow_ema_length
        atr_period, rsi_period, adx_period = cfg.atr_period, cfg.rsi_period, cfg.adx_period
        breakout_lookback = cfg.breakout_lookback
        vol_days = cfg.volume_avg_days
        stop_low_series = rolling_low(clean["low"], cfg.stop_lookback)
        high_lb_len = cfg.high_lookback
        weekly_slow_len = cfg.weekly_ema_length
        weekly_fast_len: int | None = None
        weekly_trail_len: int | None = None
        weekly_atr_period: int | None = None
        weekly_stop_low: int | None = None
    elif mode == "positional":
        cfg = config.positional
        fast_len, slow_len = cfg.fast_ema_length, cfg.slow_ema_length
        atr_period, rsi_period, adx_period = cfg.atr_period, cfg.rsi_period, cfg.adx_period
        breakout_lookback = cfg.breakout_lookback
        vol_days = cfg.volume_avg_days
        stop_low_series = rolling_low(clean["low"], config.swing.stop_lookback)  # unused by positional
        high_lb_len = cfg.high_lookback
        weekly_slow_len = cfg.weekly_slow_ema_length
        weekly_fast_len = cfg.weekly_fast_ema_length
        weekly_trail_len = cfg.trail_ema_weeks
        weekly_atr_period = cfg.weekly_atr_period
        weekly_stop_low = cfg.stop_low_weeks
    else:
        raise ValueError(f"Unknown mode: {mode!r}")

    daily_arrays = DailyArrays(
        dates=pd.DatetimeIndex(clean.index),
        open=open_,
        high=high,
        low=low,
        close=close,
        volume=volume,
        ema_fast=_arr(ema(clean["close"], fast_len)),
        ema_slow=_arr(ema(clean["close"], slow_len)),
        atr=_arr(wilder_atr(clean["high"], clean["low"], clean["close"], atr_period)),
        rsi=_arr(wilder_rsi(clean["close"], rsi_period)),
        adx=_arr(wilder_adx(clean["high"], clean["low"], clean["close"], adx_period)),
        vol_avg_prior=_arr(prior_mean(clean["volume"], vol_days)),
        breakout_high=_arr(rolling_high_prior(clean["high"], breakout_lookback)),
        stop_low=_arr(stop_low_series),
        high_lookback=_arr(rolling_high(clean["high"], high_lb_len)),
        pivot_high=pivot_highs(
            clean["high"], config.trade_plan.pivot_left, config.trade_plan.pivot_right
        ).to_numpy(dtype=bool, copy=True),
    )

    n_w = len(weekly)
    if n_w:
        w_close = weekly["close"].astype(float)
        w_avail = tuple(weekly["available_from"].tolist())
        w_ord = weekly["available_ordinal"].to_numpy(dtype=np.int64, copy=True)
        w_high = weekly["high"].to_numpy(dtype=float)
        w_low = weekly["low"].to_numpy(dtype=float)
        w_open = weekly["open"].to_numpy(dtype=float)
        w_vol = weekly["volume"].to_numpy(dtype=float)
        w_ema_slow = _arr(ema(w_close, weekly_slow_len))
        if weekly_fast_len is not None:
            w_ema_fast = _arr(ema(w_close, weekly_fast_len))
        else:
            w_ema_fast = np.full(n_w, np.nan, dtype=float)
        if weekly_trail_len is not None:
            w_ema_trail = _arr(ema(w_close, weekly_trail_len))
        else:
            w_ema_trail = np.full(n_w, np.nan, dtype=float)
        if weekly_atr_period is not None:
            w_atr = _arr(wilder_atr(weekly["high"], weekly["low"], weekly["close"], weekly_atr_period))
        else:
            w_atr = np.full(n_w, np.nan, dtype=float)
        if weekly_stop_low is not None:
            w_stop_low = _arr(rolling_low(weekly["low"], weekly_stop_low))
        else:
            w_stop_low = np.full(n_w, np.nan, dtype=float)
    else:
        w_avail = ()
        w_ord = np.array([], dtype=np.int64)
        w_open = w_high = w_low = w_close = w_vol = np.array([], dtype=float)
        w_ema_fast = w_ema_slow = w_ema_trail = w_atr = w_stop_low = np.array([], dtype=float)

    weekly_arrays = WeeklyArrays(
        dates=pd.DatetimeIndex(weekly.index) if n_w else pd.DatetimeIndex([], name="week_end"),
        available_from=w_avail,
        available_ordinal=w_ord,
        open=np.asarray(w_open, dtype=float),
        high=np.asarray(w_high, dtype=float),
        low=np.asarray(w_low, dtype=float),
        close=np.asarray(w_close, dtype=float) if n_w else np.array([], dtype=float),
        volume=np.asarray(w_vol, dtype=float),
        ema_fast=np.asarray(w_ema_fast, dtype=float),
        ema_slow=np.asarray(w_ema_slow, dtype=float),
        ema_trail=np.asarray(w_ema_trail, dtype=float),
        atr=np.asarray(w_atr, dtype=float),
        stop_low=np.asarray(w_stop_low, dtype=float),
    )
    return PreparedSymbol(
        symbol=str(symbol).upper(),
        mode=mode,
        config=config,
        calendar=calendar,
        daily_frame=clean,
        weekly_frame=weekly,
        d=daily_arrays,
        w=weekly_arrays,
    )
