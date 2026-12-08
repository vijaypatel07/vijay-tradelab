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


def compute_bollinger(
    closes: Sequence[Decimal],
    period: int = 20,
    std_mult: Decimal = TWO,
) -> tuple[list[Optional[Decimal]], list[Optional[Decimal]], list[Optional[Decimal]]]:
    """Compute strictly causal Bollinger Bands `(upper, middle, lower)`."""
    if period < 2:
        raise ValueError("Bollinger period must be >= 2.")
    n = len(closes)
    if n < period:
        return [None] * n, [None] * n, [None] * n
    upper: list[Optional[Decimal]] = [None] * (period - 1)
    middle: list[Optional[Decimal]] = [None] * (period - 1)
    lower: list[Optional[Decimal]] = [None] * (period - 1)
    period_d = Decimal(period)
    for idx in range(period - 1, n):
        window = closes[idx + 1 - period : idx + 1]
        mean = sum(window, ZERO) / period_d
        variance = sum(((c - mean) ** 2 for c in window), ZERO) / period_d
        stdev = variance.sqrt() if variance > ZERO else ZERO
        middle.append(_q4(mean))
        upper.append(_q4(mean + std_mult * stdev))
        lower.append(_q4(mean - std_mult * stdev))
    return upper, middle, lower


def compute_vwap(bars: Sequence[CandleBar]) -> list[Optional[Decimal]]:
    """Compute cumulative typical-price VWAP resetting cleanly per IST trading date."""
    if not bars:
        return []
    out: list[Optional[Decimal]] = []
    curr_day = None
    cum_pv = ZERO
    cum_vol = ZERO
    three = Decimal("3")
    for bar in bars:
        day = bar.ts.date()
        if curr_day != day:
            curr_day = day
            cum_pv = ZERO
            cum_vol = ZERO
        typical = (bar.high + bar.low + bar.close) / three
        vol = Decimal(max(0, bar.volume))
        cum_pv += typical * vol
        cum_vol += vol
        if cum_vol > ZERO:
            out.append(_q4(cum_pv / cum_vol))
        else:
            out.append(_q4(typical))
    return out


def compute_supertrend(
    bars: Sequence[CandleBar],
    period: int = 10,
    multiplier: Decimal = Decimal("3.0"),
) -> tuple[list[Optional[Decimal]], list[Optional[int]]]:
    """Compute causal Supertrend line and direction (`1` bullish, `-1` bearish)."""
    n = len(bars)
    if n == 0:
        return [], []
    atr = compute_atr(bars, period=period)
    st_line: list[Optional[Decimal]] = [None] * n
    st_dir: list[Optional[int]] = [None] * n
    final_upper: Optional[Decimal] = None
    final_lower: Optional[Decimal] = None
    prev_dir = 1
    for i, bar in enumerate(bars):
        a = atr[i]
        if a is None:
            continue
        hl2 = (bar.high + bar.low) / TWO
        basic_upper = hl2 + multiplier * a
        basic_lower = hl2 - multiplier * a
        prev_close = bars[i - 1].close if i > 0 else bar.close
        if final_upper is None or final_lower is None:
            final_upper = basic_upper
            final_lower = basic_lower
            direction = 1 if bar.close >= final_upper else -1
        else:
            final_upper = (
                basic_upper
                if (basic_upper < final_upper or prev_close > final_upper)
                else final_upper
            )
            final_lower = (
                basic_lower
                if (basic_lower > final_lower or prev_close < final_lower)
                else final_lower
            )
            if prev_dir == 1:
                direction = -1 if bar.close < final_lower else 1
            else:
                direction = 1 if bar.close > final_upper else -1
        prev_dir = direction
        st_dir[i] = direction
        st_line[i] = _q4(final_lower if direction == 1 else final_upper)
    return st_line, st_dir


def compute_relative_volume(
    bars: Sequence[CandleBar],
    period: int = 20,
) -> list[Optional[Decimal]]:
    """Compute current volume divided by trailing `period`-bar completed baseline SMA.

    Excludes the current bar from its own baseline so spikes are never self-diluted.
    """
    if period <= 0:
        raise ValueError("Relative volume period must be a positive integer.")
    n = len(bars)
    if n == 0:
        return []
    if n <= period:
        return [None] * n

    volumes = [Decimal(max(0, bar.volume)) for bar in bars]
    period_d = Decimal(period)
    rel_vols: list[Optional[Decimal]] = [None] * period
    running_sum = sum(volumes[:period], ZERO)

    for idx in range(period, n):
        avg_v = running_sum / period_d
        if avg_v <= ZERO:
            rel_vols.append(None)
        else:
            rel_vols.append(_q4(volumes[idx] / avg_v))
        running_sum += volumes[idx] - volumes[idx - period]

    return rel_vols


def compute_indicators(bars: Sequence[CandleBar]) -> list[IndicatorPoint]:
    """Compute unified causal EMA/SMA/Bollinger/RSI14/MACD/VWAP/Supertrend series."""
    if not bars:
        return []

    closes = [bar.close for bar in bars]
    ema20 = compute_ema(closes, 20)
    ema50 = compute_ema(closes, 50)
    ema100 = compute_ema(closes, 100)
    ema200 = compute_ema(closes, 200)
    sma20 = compute_sma(closes, 20)
    sma50 = compute_sma(closes, 50)
    sma200 = compute_sma(closes, 200)
    bb_upper, bb_middle, bb_lower = compute_bollinger(closes, 20, TWO)
    rsi14 = compute_rsi(closes, 14)
    macd_line, macd_signal, macd_hist = compute_macd(closes, 12, 26, 9)
    vwap = compute_vwap(bars)
    supertrend, supertrend_dir = compute_supertrend(bars, period=10, multiplier=Decimal("3.0"))

    return [
        IndicatorPoint(
            ts=bar.ts,
            ema20=ema20[idx],
            ema50=ema50[idx],
            ema100=ema100[idx],
            ema200=ema200[idx],
            sma20=sma20[idx],
            sma50=sma50[idx],
            sma200=sma200[idx],
            rsi14=rsi14[idx],
            macd=macd_line[idx],
            macd_signal=macd_signal[idx],
            macd_hist=macd_hist[idx],
            bb_upper=bb_upper[idx],
            bb_middle=bb_middle[idx],
            bb_lower=bb_lower[idx],
            vwap=vwap[idx],
            supertrend=supertrend[idx],
            supertrend_dir=supertrend_dir[idx],
        )
        for idx, bar in enumerate(bars)
    ]
