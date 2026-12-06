"""Pure causal OHLCV technical indicators using Decimal arithmetic."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Sequence

from app.schemas.market import CandleBar, IndicatorPoint

FOUR_DP = Decimal("0.0001")
HUNDRED = Decimal("100")
FIFTY = Decimal("50")
ZERO = Decimal("0")
ONE = Decimal("1")
TWO = Decimal("2")


def _q4(value: Decimal) -> Decimal:
    """Round an indicator value to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _quantize_series(values: Sequence[Optional[Decimal]]) -> list[Optional[Decimal]]:
    """Quantize non-None entries of a Decimal indicator sequence to 4 decimal places."""
    return [_q4(v) if v is not None else None for v in values]


def compute_sma(values: Sequence[Decimal], period: int) -> list[Optional[Decimal]]:
    """Compute a strictly causal Simple Moving Average (SMA) over `values`.

    Returns `None` for the initial `period - 1` positions where fewer than
    `period` observations exist.
    """
    if period <= 0:
        raise ValueError("SMA period must be a positive integer.")
    n = len(values)
    if n == 0:
        return []
    if n < period:
        return [None] * n

    result: list[Optional[Decimal]] = [None] * (period - 1)
    period_d = Decimal(period)
    running_sum = sum(values[:period], ZERO)
    result.append(_q4(running_sum / period_d))

    for idx in range(period, n):
        running_sum += values[idx] - values[idx - period]
        result.append(_q4(running_sum / period_d))

    return result


def _compute_ema_raw(
    values: Sequence[Optional[Decimal]],
    period: int,
) -> list[Optional[Decimal]]:
    """Compute unrounded causal EMA supporting leading None values (for MACD signal)."""
    if period <= 0:
        raise ValueError("EMA period must be a positive integer.")
    n = len(values)
    if n == 0:
        return []

    first_valid = next((i for i, v in enumerate(values) if v is not None), None)
    if first_valid is None or (n - first_valid) < period:
        return [None] * n

    result: list[Optional[Decimal]] = [None] * (first_valid + period - 1)
    seed_slice: list[Decimal] = []
    for v in values[first_valid : first_valid + period]:
        if v is None:
            return [None] * n
        seed_slice.append(v)

    ema = sum(seed_slice, ZERO) / Decimal(period)
    result.append(ema)

    multiplier = TWO / Decimal(period + 1)
    for idx in range(first_valid + period, n):
        val = values[idx]
        if val is None:
            result.append(None)
            continue
        ema = (val - ema) * multiplier + ema
        result.append(ema)

    return result


def compute_ema(
    values: Sequence[Optional[Decimal]],
    period: int,
) -> list[Optional[Decimal]]:
    """Compute a strictly causal Exponential Moving Average (EMA) seeded by SMA.

    Handles short sequences and leading `None` entries cleanly with `None`.
    """
    return _quantize_series(_compute_ema_raw(values, period))


def _rsi_from_averages(avg_gain: Decimal, avg_loss: Decimal) -> Decimal:
    """Convert Wilder average gain and loss into an RSI bounded in [0, 100]."""
    if avg_gain == ZERO and avg_loss == ZERO:
        return FIFTY
    if avg_loss == ZERO:
        return HUNDRED
    if avg_gain == ZERO:
        return ZERO
    rs = avg_gain / avg_loss
    return HUNDRED - (HUNDRED / (ONE + rs))


def compute_rsi(closes: Sequence[Decimal], period: int = 14) -> list[Optional[Decimal]]:
    """Compute Wilder's Relative Strength Index (RSI) over closing prices.

    Requires at least `period + 1` closes to compute the initial `period`
    price changes; earlier positions return `None`.
    """
    if period <= 0:
        raise ValueError("RSI period must be a positive integer.")
    n = len(closes)
    if n <= period:
        return [None] * n

    result: list[Optional[Decimal]] = [None] * period
    gains_sum = ZERO
    losses_sum = ZERO
    for idx in range(1, period + 1):
        delta = closes[idx] - closes[idx - 1]
        if delta > ZERO:
            gains_sum += delta
        elif delta < ZERO:
            losses_sum += -delta

    period_d = Decimal(period)
    period_minus_one = Decimal(period - 1)
    avg_gain = gains_sum / period_d
    avg_loss = losses_sum / period_d
    result.append(_q4(_rsi_from_averages(avg_gain, avg_loss)))

    for idx in range(period + 1, n):
        delta = closes[idx] - closes[idx - 1]
        gain = delta if delta > ZERO else ZERO
        loss = -delta if delta < ZERO else ZERO
        avg_gain = ((avg_gain * period_minus_one) + gain) / period_d
        avg_loss = ((avg_loss * period_minus_one) + loss) / period_d
        result.append(_q4(_rsi_from_averages(avg_gain, avg_loss)))

    return result


def compute_macd(
    closes: Sequence[Decimal],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[Optional[Decimal]], list[Optional[Decimal]], list[Optional[Decimal]]]:
    """Compute MACD(12, 26, 9) returning `(macd_line, signal_line, hist_line)`."""
    if fast <= 0 or slow <= 0 or signal <= 0:
        raise ValueError("MACD periods must be positive integers.")
    if fast >= slow:
        raise ValueError("MACD fast period must be less than slow period.")

    n = len(closes)
    if n == 0:
        return [], [], []

    ema_fast = _compute_ema_raw(closes, fast)
    ema_slow = _compute_ema_raw(closes, slow)

    macd_raw: list[Optional[Decimal]] = [
        (f - s) if (f is not None and s is not None) else None
        for f, s in zip(ema_fast, ema_slow)
    ]
    signal_raw = _compute_ema_raw(macd_raw, signal)
    hist_raw: list[Optional[Decimal]] = [
        (m - sig) if (m is not None and sig is not None) else None
        for m, sig in zip(macd_raw, signal_raw)
    ]

    return (
        _quantize_series(macd_raw),
        _quantize_series(signal_raw),
        _quantize_series(hist_raw),
    )


def compute_atr(bars: Sequence[CandleBar], period: int = 14) -> list[Optional[Decimal]]:
    """Compute Wilder's Average True Range (ATR) over OHLC candle bars."""
    if period <= 0:
        raise ValueError("ATR period must be a positive integer.")
    n = len(bars)
    if n == 0:
        return []

    true_ranges: list[Decimal] = []
    for idx, bar in enumerate(bars):
        hl = bar.high - bar.low
        if idx == 0:
            true_ranges.append(max(ZERO, hl))
        else:
            prev_close = bars[idx - 1].close
            tr = max(hl, abs(bar.high - prev_close), abs(bar.low - prev_close))
            true_ranges.append(max(ZERO, tr))

    if n < period:
        return [None] * n

    result: list[Optional[Decimal]] = [None] * (period - 1)
    period_d = Decimal(period)
    period_minus_one = Decimal(period - 1)

    atr = sum(true_ranges[:period], ZERO) / period_d
    result.append(_q4(atr))

    for idx in range(period, n):
        atr = ((atr * period_minus_one) + true_ranges[idx]) / period_d
        result.append(_q4(atr))

    return result


def compute_relative_volume(
    bars: Sequence[CandleBar],
    period: int = 20,
) -> list[Optional[Decimal]]:
    """Compute volume divided by trailing `period`-bar average volume.

    Returns `None` when fewer than `period` bars are available or when the
    rolling average volume is zero.
    """
    if period <= 0:
        raise ValueError("Relative volume period must be a positive integer.")
    n = len(bars)
    if n == 0:
        return []
    if n < period:
        return [None] * n

    volumes = [Decimal(max(0, bar.volume)) for bar in bars]
    avg_volumes = compute_sma(volumes, period)

    rel_vols: list[Optional[Decimal]] = []
    for idx in range(n):
        avg_v = avg_volumes[idx]
        if avg_v is None or avg_v <= ZERO:
            rel_vols.append(None)
        else:
            rel_vols.append(_q4(volumes[idx] / avg_v))

    return rel_vols


def compute_indicators(bars: Sequence[CandleBar]) -> list[IndicatorPoint]:
    """Compute EMA20, EMA50, RSI14, and MACD(12, 26, 9) for a series of `CandleBar`s."""
    if not bars:
        return []

    closes = [bar.close for bar in bars]
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    rsi14 = compute_rsi(closes, 14)
    macd_line, macd_signal, macd_hist = compute_macd(closes, 12, 26, 9)

    return [
        IndicatorPoint(
            ts=bar.ts,
            ema20=ema20[idx],
            ema50=ema50[idx],
            rsi14=rsi14[idx],
            macd=macd_line[idx],
            macd_signal=macd_signal[idx],
            macd_hist=macd_hist[idx],
        )
        for idx, bar in enumerate(bars)
    ]
