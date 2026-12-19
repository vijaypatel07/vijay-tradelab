"""Deterministic multi-factor stock analysis for swing & positional horizons.

Every number in the output is computed from verified OHLCV bars/indicators,
Yahoo Finance fundamentals or fetched news headlines. Missing sources are
reported as unavailable and reduce confidence — nothing is fabricated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional, Sequence

from app.quant.indicators import (
    compute_atr,
    compute_indicators,
    compute_relative_volume,
)
from app.quant.news_sentiment import aggregate_sentiment
from app.schemas.analysis import (
    FactorScore,
    FundamentalsSnapshot,
    HorizonSuggestion,
    NewsItemSchema,
    StockAnalysisResponse,
)
from app.schemas.common import Exchange
from app.schemas.market import CandleBar, IndicatorPoint, QuoteSnapshot

MIN_BARS = 60
TWO_DP = Decimal("0.01")
HUNDRED = Decimal("100")
HALF = Decimal("2")

# Horizon factor weights (each set sums to 1.0). Unavailable factors are
# dropped and the remaining weights are renormalised.
SWING_WEIGHTS: dict[str, float] = {
    "technical": 0.55,
    "news_internet": 0.20,
    "stock_mood": 0.15,
    "fundamental": 0.10,
}
POSITIONAL_WEIGHTS: dict[str, float] = {
    "fundamental": 0.40,
    "technical": 0.25,
    "stock_mood": 0.20,
    "news_internet": 0.15,
}

FACTOR_LABELS: dict[str, str] = {
    "technical": "Technical",
    "fundamental": "Fundamental",
    "news_internet": "News & Internet Mood",
    "stock_mood": "Stock Mood",
}

HORIZON_LABELS: dict[str, str] = {
    "SWING": "Swing · 3–15 trading days",
    "POSITIONAL": "Positional · 3–12 months",
}


# ---------------------------------------------------------------------------
# Small numeric helpers
# ---------------------------------------------------------------------------
def _clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def _clamp_delta(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _f(value: Optional[Decimal]) -> Optional[float]:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _q2(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def _last_non_none(values: Sequence[Optional[Decimal]]) -> Optional[Decimal]:
    for value in reversed(values):
        if value is not None:
            return value
    return None


def _factor_label_text(score: Optional[float]) -> str:
    if score is None:
        return "Unavailable"
    if score >= 70.0:
        return "Strong bullish"
    if score >= 60.0:
        return "Bullish"
    if score >= 50.0:
        return "Neutral-positive"
    if score >= 40.0:
        return "Neutral"
    if score >= 30.0:
        return "Weak"
    return "Bearish"


def verdict_from_score(score: float) -> str:
    """Map a 0–100 composite score to the public verdict vocabulary."""
    if score >= 70.0:
        return "FAVORABLE"
    if score >= 40.0:
        return "WAIT"
    return "NOT_FAVORABLE"


def _inr(value: float) -> str:
    return f"₹{value:,.2f}"


# ---------------------------------------------------------------------------
# Technical context
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class _TechContext:
    price: float
    closes: list[float]
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    ema200: Optional[float] = None
    sma200: Optional[float] = None
    rsi14: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_hist: Optional[float] = None
    prev_macd_hist: Optional[float] = None
    supertrend_dir: Optional[int] = None
    atr14: Optional[float] = None
    atr_pct: Optional[float] = None
    rel_volume: Optional[float] = None
    high20: Optional[float] = None
    low20: Optional[float] = None
    high52: Optional[float] = None
    low52: Optional[float] = None
    return_5d: Optional[float] = None
    return_20d: Optional[float] = None
    return_50d: Optional[float] = None
    up_days_20: int = 0
    up_days_denom: int = 0
    avg_vol_5d: float = 0.0
    avg_vol_50d: float = 0.0
    vol_ratio_5_50: Optional[float] = None
    drawdown_from_high_pct: Optional[float] = None
    trend_score: float = 50.0
    momentum_score: float = 50.0
    volume_score: float = 50.0
    volatility_score: float = 50.0
    breakout_score: float = 50.0
    score: float = 50.0
    metrics: list[str] = field(default_factory=list)


def _return_pct(closes: list[float], price: float, lookback: int) -> Optional[float]:
    if len(closes) <= lookback:
        return None
    base = closes[-lookback - 1]
    if base <= 0:
        return None
    return ((price / base) - 1.0) * 100.0


def _build_tech_context(
    bars: Sequence[CandleBar],
    points: Sequence[IndicatorPoint],
    quote: QuoteSnapshot,
) -> _TechContext:
    closes = [float(bar.close) for bar in bars]
    price = float(quote.last_price) if quote.last_price and quote.last_price > 0 else closes[-1]
    latest = points[-1]
    prev = points[-2] if len(points) >= 2 else None

    ctx = _TechContext(price=price, closes=closes)
    ctx.ema20 = _f(latest.ema20)
    ctx.ema50 = _f(latest.ema50)
    ctx.ema200 = _f(latest.ema200)
    ctx.sma200 = _f(latest.sma200)
    ctx.rsi14 = _f(latest.rsi14)
    ctx.macd = _f(latest.macd)
    ctx.macd_signal = _f(latest.macd_signal)
    ctx.macd_hist = _f(latest.macd_hist)
    ctx.prev_macd_hist = _f(prev.macd_hist) if prev is not None else None
    ctx.supertrend_dir = latest.supertrend_dir

    atr_last = _f(_last_non_none(compute_atr(bars, period=14)))
    ctx.atr14 = atr_last if atr_last and atr_last > 0 else None
    ctx.atr_pct = (ctx.atr14 / price * 100.0) if ctx.atr14 and price > 0 else None

    rel_vol_last = _f(_last_non_none(compute_relative_volume(bars, period=20)))
    ctx.rel_volume = rel_vol_last

    last20 = bars[-20:]
    ctx.high20 = max(float(bar.high) for bar in last20)
    ctx.low20 = min(float(bar.low) for bar in last20)
    last250 = bars[-250:]
    high52 = max(float(bar.high) for bar in last250)
    low52 = min(float(bar.low) for bar in last250)
    if quote.week52_high is not None:
        high52 = max(high52, float(quote.week52_high))
    if quote.week52_low is not None:
        low52 = min(low52, float(quote.week52_low))
    high52 = max(high52, price)
    low52 = min(low52, price)
    ctx.high52 = high52
    ctx.low52 = low52
    ctx.drawdown_from_high_pct = (
        (high52 - price) / high52 * 100.0 if high52 > 0 else None
    )

    ctx.return_5d = _return_pct(closes, price, 5)
    ctx.return_20d = _return_pct(closes, price, 20)
    ctx.return_50d = _return_pct(closes, price, 50)

    window = closes[-21:] if len(closes) >= 21 else closes
    ctx.up_days_denom = max(1, len(window) - 1)
    ctx.up_days_20 = sum(
        1 for i in range(1, len(window)) if window[i] > window[i - 1]
    )

    volumes = [max(0, int(bar.volume)) for bar in bars]
    ctx.avg_vol_5d = sum(volumes[-5:]) / min(5, len(volumes))
    ctx.avg_vol_50d = sum(volumes[-50:]) / min(50, len(volumes))
    if ctx.avg_vol_50d > 0:
        ctx.vol_ratio_5_50 = ctx.avg_vol_5d / ctx.avg_vol_50d

    # --- Trend alignment (0–100) ---
    trend = 50.0
    if ctx.ema20 is not None:
        trend += 8.0 if price > ctx.ema20 else -8.0
    if ctx.ema50 is not None:
        trend += 8.0 if price > ctx.ema50 else -8.0
    if ctx.ema200 is not None:
        trend += 10.0 if price > ctx.ema200 else -10.0
    if ctx.ema20 is not None and ctx.ema50 is not None:
        trend += 7.0 if ctx.ema20 > ctx.ema50 else -7.0
    if ctx.ema50 is not None and ctx.ema200 is not None:
        trend += 7.0 if ctx.ema50 > ctx.ema200 else -7.0
    if ctx.supertrend_dir is not None:
        trend += 10.0 if ctx.supertrend_dir == 1 else -10.0
    ctx.trend_score = _clamp(trend)

    # --- Momentum (0–100) ---
    momentum = 50.0
    if ctx.rsi14 is not None:
        rsi = ctx.rsi14
        if 55.0 <= rsi <= 70.0:
            momentum += 15.0
        elif 50.0 <= rsi < 55.0:
            momentum += 6.0
        elif 35.0 <= rsi < 45.0:
            momentum -= 8.0
        elif rsi < 35.0:
            momentum -= 15.0
        elif 70.0 < rsi <= 80.0:
            momentum += 5.0
        elif rsi > 80.0:
            momentum -= 10.0
    if ctx.macd is not None and ctx.macd_signal is not None:
        momentum += 10.0 if ctx.macd > ctx.macd_signal else -10.0
    if ctx.macd_hist is not None and ctx.prev_macd_hist is not None:
        momentum += 5.0 if ctx.macd_hist > ctx.prev_macd_hist else -5.0
    if ctx.return_20d is not None:
        if ctx.return_20d > 5.0:
            momentum += 10.0
        elif ctx.return_20d > 0.0:
            momentum += 5.0
        elif ctx.return_20d > -5.0:
            momentum -= 5.0
        else:
            momentum -= 10.0
    if ctx.return_50d is not None:
        if ctx.return_50d > 10.0:
            momentum += 10.0
        elif ctx.return_50d > 0.0:
            momentum += 5.0
        elif ctx.return_50d > -10.0:
            momentum -= 5.0
        else:
            momentum -= 10.0
    ctx.momentum_score = _clamp(momentum)

    # --- Volume confirmation (0–100) ---
    volume_score = 50.0
    if ctx.rel_volume is not None:
        bull_move = (ctx.return_5d or 0.0) > 0.0
        if ctx.rel_volume >= 2.0:
            volume_score += 20.0 if bull_move else -15.0
        elif ctx.rel_volume >= 1.2:
            volume_score += 12.0 if bull_move else -8.0
        elif ctx.rel_volume >= 0.8:
            volume_score += 2.0 if bull_move else 0.0
        else:
            volume_score -= 5.0
    ctx.volume_score = _clamp(volume_score)

    # --- Volatility quality (0–100) ---
    if ctx.atr_pct is None:
        volatility_score = 55.0
    elif ctx.atr_pct <= 1.5:
        volatility_score = 55.0
    elif ctx.atr_pct <= 3.0:
        volatility_score = 75.0
    elif ctx.atr_pct <= 5.0:
        volatility_score = 65.0
    elif ctx.atr_pct <= 7.0:
        volatility_score = 45.0
    else:
        volatility_score = 25.0
    ctx.volatility_score = volatility_score

    # --- Position in recent & yearly range (0–100) ---
    pos20 = (
        (price - ctx.low20) / (ctx.high20 - ctx.low20)
        if ctx.high20 > ctx.low20
        else 0.5
    )
    pos52 = (
        (price - low52) / (high52 - low52) if high52 > low52 else 0.5
    )
    ctx.breakout_score = _clamp((0.6 * pos20 + 0.4 * pos52) * 100.0)

    ctx.score = _clamp(
        0.35 * ctx.trend_score
        + 0.30 * ctx.momentum_score
        + 0.10 * ctx.volume_score
        + 0.10 * ctx.volatility_score
        + 0.15 * ctx.breakout_score
    )

    # --- Factual metric strings ---
    ctx.metrics.append(
        f"Price {_inr(price)} vs EMA20 "
        f"{_inr(ctx.ema20) if ctx.ema20 is not None else 'n/a'}, EMA50 "
        f"{_inr(ctx.ema50) if ctx.ema50 is not None else 'n/a'}, EMA200 "
        f"{_inr(ctx.ema200) if ctx.ema200 is not None else 'n/a'}"
    )
    ctx.metrics.append(
        f"RSI(14) {ctx.rsi14:.1f}" if ctx.rsi14 is not None else "RSI(14) n/a"
    )
    if ctx.macd is not None and ctx.macd_signal is not None:
        ctx.metrics.append(
            f"MACD {'bullish' if ctx.macd > ctx.macd_signal else 'bearish'} "
            f"(line {ctx.macd:+.2f} vs signal {ctx.macd_signal:+.2f})"
        )
    if ctx.supertrend_dir is not None:
        ctx.metrics.append(
            f"Supertrend {'bullish' if ctx.supertrend_dir == 1 else 'bearish'}"
        )
    if ctx.rel_volume is not None:
        ctx.metrics.append(f"Volume {ctx.rel_volume:.2f}× 20-day average")
    if ctx.atr_pct is not None:
        ctx.metrics.append(f"ATR(14) {ctx.atr_pct:.1f}% of price")
    if ctx.return_20d is not None:
        ctx.metrics.append(f"20-day return {ctx.return_20d:+.1f}%")
    if ctx.return_50d is not None:
        ctx.metrics.append(f"50-day return {ctx.return_50d:+.1f}%")
    return ctx


# ---------------------------------------------------------------------------
# Stock mood (price/volume behaviour)
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class _MoodContext:
    score: float
    label_text: str
    metrics: list[str]
    reasons: list[tuple[int, str]]
    risks: list[tuple[int, str]]
    relative_strength_50d: Optional[float] = None


def _score_stock_mood(
    ctx: _TechContext,
    nifty_bars: Optional[Sequence[CandleBar]] = None,
) -> _MoodContext:
    mood = 50.0
    reasons: list[tuple[int, str]] = []
    risks: list[tuple[int, str]] = []
    metrics: list[str] = []

    if ctx.return_5d is not None:
        mood += _clamp_delta(ctx.return_5d * 2.0, -12.0, 12.0)
        metrics.append(f"5-day return {ctx.return_5d:+.1f}%")
    up_ratio = ctx.up_days_20 / ctx.up_days_denom if ctx.up_days_denom else 0.5
    mood += _clamp_delta((up_ratio - 0.5) * 40.0, -20.0, 20.0)
    metrics.append(f"Up days {ctx.up_days_20}/{ctx.up_days_denom} in the recent window")

    dd = ctx.drawdown_from_high_pct
    if dd is not None:
        if dd <= 5.0:
            mood += 8.0
            reasons.append((16, "Trading within 5% of its 52-week high."))
        elif dd <= 15.0:
            mood += 2.0
        elif dd <= 25.0:
            mood -= 6.0
            risks.append((14, f"Trading {dd:.1f}% below its 52-week high."))
        else:
            mood -= 12.0
            risks.append((14, f"Trading {dd:.1f}% below its 52-week high."))
        metrics.append(f"{dd:.1f}% below 52-week high {_inr(ctx.high52 or 0.0)}")

    if ctx.vol_ratio_5_50 is not None:
        metrics.append(f"5d/50d volume ratio {ctx.vol_ratio_5_50:.2f}")
        if ctx.vol_ratio_5_50 >= 1.3:
            mood += 8.0 if (ctx.return_5d or 0.0) > 0.0 else -8.0
        elif ctx.vol_ratio_5_50 <= 0.7:
            mood -= 4.0

    if ctx.atr_pct is not None and ctx.atr_pct > 6.0:
        mood -= 8.0

    rs: Optional[float] = None
    if nifty_bars and len(nifty_bars) >= 51 and ctx.return_50d is not None:
        nifty_closes = [float(bar.close) for bar in nifty_bars]
        nifty_base = nifty_closes[-51]
        if nifty_base > 0:
            nifty_ret = ((nifty_closes[-1] / nifty_base) - 1.0) * 100.0
            rs = ctx.return_50d - nifty_ret
            mood += _clamp_delta(rs * 1.5, -15.0, 15.0)
            metrics.append(f"Relative strength vs NIFTY 50 (50d) {rs:+.1f}%")
            if rs >= 3.0:
                reasons.append(
                    (14, f"Outperforming NIFTY 50 by {rs:+.1f}% over 50 sessions.")
                )
            elif rs <= -3.0:
                risks.append(
                    (14, f"Underperforming NIFTY 50 by {rs:+.1f}% over 50 sessions.")
                )

    score = _clamp(mood)
    if score >= 65.0:
        label_text = "Optimistic"
        reasons.append(
            (
                10,
                f"Stock mood is optimistic ({score:.0f}/100): "
                f"{ctx.up_days_20}/{ctx.up_days_denom} up days recently.",
            )
        )
    elif score >= 45.0:
        label_text = "Neutral"
    else:
        label_text = "Fearful"
        risks.append(
            (
                12,
                f"Stock mood is fearful ({score:.0f}/100) — persistent selling pressure.",
            )
        )

    return _MoodContext(
        score=score,
        label_text=label_text,
        metrics=metrics,
        reasons=reasons,
        risks=risks,
        relative_strength_50d=rs,
    )


# ---------------------------------------------------------------------------
# Fundamentals
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class _FundContext:
    score: Optional[float]
    label_text: str
    metrics: list[str]
    reasons: list[tuple[int, str]]
    risks: list[tuple[int, str]]
    detail: str


def _score_fundamentals(
    fundamentals: Optional[dict[str, Any]], last_price: float
) -> _FundContext:
    if not fundamentals or not fundamentals.get("available"):
        error = ""
        if isinstance(fundamentals, dict):
            error = str(fundamentals.get("error") or "")
        detail = (
            f"Fundamentals unavailable ({error})." if error else "Fundamentals unavailable."
        )
        return _FundContext(
            score=None,
            label_text="Unavailable",
            metrics=[],
            reasons=[],
            risks=[],
            detail=detail[:240],
        )

    f = fundamentals
    metrics: list[str] = []
    reasons: list[tuple[int, str]] = []
    risks: list[tuple[int, str]] = []

    pe = f.get("trailing_pe")
    fpe = f.get("forward_pe")
    pb = f.get("price_to_book")
    roe = f.get("roe_pct")
    de = f.get("debt_to_equity")
    rg = f.get("revenue_growth_pct")
    eg = f.get("earnings_growth_pct")
    pm = f.get("profit_margin_pct")
    om = f.get("operating_margin_pct")
    div_yield = f.get("dividend_yield_pct")
    beta = f.get("beta")
    tgt = f.get("target_mean_price")
    rec = str(f.get("recommendation_key") or "").strip().lower()
    analyst_count = f.get("analyst_count")

    # --- Valuation sub-score ---
    valuation: Optional[float] = None
    v = 50.0
    v_present = False
    if pe is not None:
        v_present = True
        if pe <= 0:
            v -= 20.0
        elif pe <= 15.0:
            v += 20.0
        elif pe <= 25.0:
            v += 10.0
        elif pe <= 40.0:
            v += 0.0
        elif pe <= 60.0:
            v -= 10.0
        else:
            v -= 20.0
    if fpe is not None and pe is not None and pe > 0 and fpe > 0:
        if fpe < pe * 0.9:
            v += 8.0
        elif fpe > pe * 1.1:
            v -= 5.0
    if pb is not None:
        v_present = True
        if pb <= 0:
            v -= 10.0
        elif pb <= 2.0:
            v += 12.0
        elif pb <= 4.0:
            v += 4.0
        elif pb <= 8.0:
            v -= 6.0
        else:
            v -= 15.0
    if v_present:
        valuation = _clamp(v)

    # --- Profitability sub-score ---
    profitability: Optional[float] = None
    p = 50.0
    p_present = False
    if roe is not None:
        p_present = True
        if roe >= 20.0:
            p += 25.0
        elif roe >= 15.0:
            p += 18.0
        elif roe >= 10.0:
            p += 8.0
        elif roe >= 5.0:
            p -= 5.0
        elif roe >= 0.0:
            p -= 12.0
        else:
            p -= 25.0
    if pm is not None:
        p_present = True
        if pm >= 20.0:
            p += 15.0
        elif pm >= 10.0:
            p += 8.0
        elif pm >= 5.0:
            p += 0.0
        elif pm >= 0.0:
            p -= 8.0
        else:
            p -= 20.0
    if om is not None:
        p_present = True
        if om >= 15.0:
            p += 8.0
        elif om >= 5.0:
            p += 3.0
        elif om >= 0.0:
            p -= 2.0
        else:
            p -= 10.0
    if p_present:
        profitability = _clamp(p)

    # --- Growth sub-score ---
    growth: Optional[float] = None
    g = 50.0
    g_present = False
    if rg is not None:
        g_present = True
        if rg >= 20.0:
            g += 22.0
        elif rg >= 10.0:
            g += 14.0
        elif rg >= 5.0:
            g += 5.0
        elif rg >= 0.0:
            g -= 5.0
        else:
            g -= 15.0
    if eg is not None:
        g_present = True
        if eg >= 25.0:
            g += 25.0
        elif eg >= 15.0:
            g += 16.0
        elif eg >= 5.0:
            g += 6.0
        elif eg >= 0.0:
            g -= 6.0
        else:
            g -= 18.0
    if g_present:
        growth = _clamp(g)

    # --- Leverage sub-score ---
    leverage: Optional[float] = None
    if de is not None:
        if de <= 0.0:
            lev = 65.0
        elif de <= 50.0:
            lev = 70.0
        elif de <= 100.0:
            lev = 60.0
        elif de <= 200.0:
            lev = 42.0
        else:
            lev = 25.0
        if beta is not None and beta > 2.0:
            lev -= 5.0
        leverage = _clamp(lev)

    # --- Analyst view sub-score ---
    analyst: Optional[float] = None
    a = 50.0
    a_present = False
    upside: Optional[float] = None
    if tgt is not None and last_price > 0:
        a_present = True
        upside = (tgt - last_price) / last_price * 100.0
        a += _clamp_delta(upside * 1.5, -25.0, 25.0)
    if rec:
        a_present = True
        if rec in ("strong_buy", "strongbuy"):
            a += 20.0
        elif rec == "buy":
            a += 12.0
        elif rec in ("underperform", "sell"):
            a -= 20.0
    if a_present:
        analyst = _clamp(a)

    sub_scores = [
        (valuation, 0.25),
        (profitability, 0.25),
        (growth, 0.25),
        (leverage, 0.15),
        (analyst, 0.10),
    ]
    usable = [(s, w) for s, w in sub_scores if s is not None]
    if not usable:
        return _FundContext(
            score=None,
            label_text="Unavailable",
            metrics=[],
            reasons=[],
            risks=[],
            detail="Yahoo Finance returned no usable fundamental metrics.",
        )
    weight_total = sum(w for _, w in usable)
    score = _clamp(sum(s * w for s, w in usable) / weight_total)

    # --- Metrics ---
    if pe is not None:
        metrics.append(f"P/E {pe:.1f}" + (f" · Fwd P/E {fpe:.1f}" if fpe else ""))
    if pb is not None:
        metrics.append(f"P/B {pb:.2f}")
    if roe is not None:
        metrics.append(f"ROE {roe:.1f}%")
    if pm is not None:
        metrics.append(f"Profit margin {pm:.1f}%")
    if rg is not None or eg is not None:
        growth_bits = []
        if rg is not None:
            growth_bits.append(f"Revenue {rg:+.1f}%")
        if eg is not None:
            growth_bits.append(f"Earnings {eg:+.1f}%")
        metrics.append("Growth: " + " · ".join(growth_bits))
    if de is not None:
        metrics.append(f"Debt/Equity {de:.1f}%")
    if div_yield is not None:
        metrics.append(f"Dividend yield {div_yield:.2f}%")
    if tgt is not None and upside is not None:
        rec_label = rec.replace("_", " ") if rec else "n/a"
        count_txt = f", {analyst_count} analysts" if analyst_count else ""
        metrics.append(
            f"Mean target {_inr(tgt)} ({upside:+.1f}% upside; {rec_label}{count_txt})"
        )

    # --- Reasons / risks ---
    if roe is not None and roe >= 15.0:
        reasons.append((10, f"ROE of {roe:.1f}% indicates healthy profitability."))
    if (rg is not None and rg >= 10.0) or (eg is not None and eg >= 10.0):
        bits = []
        if rg is not None and rg >= 10.0:
            bits.append(f"revenue {rg:+.1f}%")
        if eg is not None and eg >= 10.0:
            bits.append(f"earnings {eg:+.1f}%")
        reasons.append((12, "Strong top-line/bottom-line growth (" + ", ".join(bits) + ")."))
    if pe is not None and 0 < pe <= 25.0:
        pb_txt = f", P/B {pb:.2f}" if pb is not None else ""
        reasons.append((16, f"Reasonable valuation at P/E {pe:.1f}{pb_txt}."))
    if upside is not None and upside >= 10.0 and tgt is not None:
        rec_label = rec.replace("_", " ") if rec else "consensus"
        reasons.append(
            (
                14,
                f"Analyst view '{rec_label}' with mean target {_inr(tgt)} ({upside:+.1f}% upside).",
            )
        )

    if pe is not None and pe <= 0:
        risks.append((12, "Loss-making on a trailing basis (negative P/E)."))
    if pe is not None and pe > 50.0:
        risks.append((14, f"Rich valuation (P/E {pe:.1f})."))
    if pb is not None and pb > 8.0:
        risks.append((16, f"High price-to-book ({pb:.1f}×)."))
    if roe is not None:
        if roe < 0:
            risks.append((12, f"Negative return on equity ({roe:.1f}%)."))
        elif roe < 5.0:
            risks.append((18, f"Low return on equity ({roe:.1f}%)."))
    if de is not None and de > 150.0:
        risks.append((14, f"High leverage (debt/equity {de:.1f}%)."))
    if rg is not None and rg < 0:
        risks.append((14, f"Revenue is shrinking ({rg:+.1f}% growth)."))
    if eg is not None and eg < 0:
        risks.append((14, f"Earnings are shrinking ({eg:+.1f}% growth)."))
    if pm is not None and pm < 0:
        risks.append((16, f"Negative profit margin ({pm:.1f}%)."))

    return _FundContext(
        score=score,
        label_text=_factor_label_text(score),
        metrics=metrics[:8],
        reasons=reasons,
        risks=risks,
        detail=(
            "Valuation, profitability, growth, leverage and analyst view from Yahoo Finance."
        ),
    )


# ---------------------------------------------------------------------------
# News + internet mood
# ---------------------------------------------------------------------------
@dataclass(slots=True)
class _NewsContext:
    score: Optional[float]
    label_text: str
    metrics: list[str]
    reasons: list[tuple[int, str]]
    risks: list[tuple[int, str]]
    summary: str
    high_severity_titles: list[str] = field(default_factory=list)
    sentiment_score: Optional[float] = None


def _score_news_internet(
    news_items: Sequence[dict[str, Any]],
    ctx: _TechContext,
    now: datetime,
) -> _NewsContext:
    items = [dict(item) for item in news_items if isinstance(item, dict)]
    agg = aggregate_sentiment(items, now=now)
    if not items or agg.get("score") is None:
        summary = (
            "No recent news headlines available from Yahoo Finance or Google News."
            if not items
            else "Headlines were found but none are recent (within 45 days) — news mood unavailable."
        )
        return _NewsContext(
            score=None,
            label_text="Unavailable",
            metrics=[],
            reasons=[],
            risks=[],
            summary=summary,
        )

    agg_score = float(agg["score"])
    news_score_norm = (agg_score + 1.0) / 2.0 * 100.0

    # Retail participation proxy: volume + momentum (no social-media scraping).
    part = 50.0
    if ctx.rel_volume is not None:
        if ctx.rel_volume >= 1.5:
            part += 15.0
        elif ctx.rel_volume >= 1.1:
            part += 8.0
        elif ctx.rel_volume < 0.7:
            part -= 8.0
    if ctx.return_5d is not None:
        part += _clamp_delta(ctx.return_5d * 2.0, -15.0, 15.0)
    if ctx.return_20d is not None:
        part += _clamp_delta(ctx.return_20d * 0.75, -15.0, 15.0)
    part = _clamp(part)

    score = _clamp(0.6 * news_score_norm + 0.4 * part)

    severe_titles: list[str] = []
    for item in items:
        if not item.get("high_severity_negative"):
            continue
        published_raw = item.get("published_at")
        recent = True
        if published_raw is not None:
            try:
                if isinstance(published_raw, datetime):
                    pub = published_raw
                else:
                    pub = datetime.fromisoformat(
                        str(published_raw).replace("Z", "+00:00")
                    )
                if pub.tzinfo is None:
                    pub = pub.replace(tzinfo=timezone.utc)
                age_days = (now - pub.astimezone(timezone.utc)).total_seconds() / 86400.0
                recent = age_days <= 14.0
            except (TypeError, ValueError):
                recent = True
        if recent:
            title = str(item.get("title") or "").strip()
            if title and title not in severe_titles:
                severe_titles.append(title)

    metrics = [
        f"{agg['count']} recent headline(s): {agg['bullish']} bullish, "
        f"{agg['bearish']} bearish, {agg['neutral']} neutral",
        f"Recency-weighted tone {agg_score:+.2f} ({agg['label']})",
        f"Retail participation proxy {part:.0f}/100 (volume + momentum)",
    ]
    reasons: list[tuple[int, str]] = []
    risks: list[tuple[int, str]] = []
    if agg_score >= 0.15:
        reasons.append(
            (
                10,
                f"Recent news tone is positive ({agg_score:+.2f} across "
                f"{agg['count']} headline(s)).",
            )
        )
    elif agg_score <= -0.15:
        risks.append(
            (
                10,
                f"Recent news tone is negative ({agg_score:+.2f} across "
                f"{agg['count']} headline(s)).",
            )
        )
    if part >= 65.0:
        reasons.append(
            (22, f"Retail participation proxy is elevated ({part:.0f}/100).")
        )
    elif part <= 35.0:
        risks.append((24, f"Retail participation proxy is weak ({part:.0f}/100)."))
    for title in severe_titles:
        risks.append((0, f'High-severity negative headline: "{title[:110]}"'))

    summary = (
        f"{agg['count']} headline(s) in the last 45 days — {agg['bullish']} bullish, "
        f"{agg['bearish']} bearish, {agg['neutral']} neutral; recency-weighted "
        f"tone {agg_score:+.2f} ({agg['label']})."
    )
    return _NewsContext(
        score=score,
        label_text=_factor_label_text(score),
        metrics=metrics,
        reasons=reasons,
        risks=risks,
        summary=summary,
        high_severity_titles=severe_titles,
        sentiment_score=agg_score,
    )


# ---------------------------------------------------------------------------
# Technical reasons / risks
# ---------------------------------------------------------------------------
def _technical_reasons_and_risks(
    ctx: _TechContext,
) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    reasons: list[tuple[int, str]] = []
    risks: list[tuple[int, str]] = []

    above_stack = (
        ctx.ema20 is not None
        and ctx.ema50 is not None
        and ctx.price > ctx.ema20 > ctx.ema50
        and (ctx.ema200 is None or ctx.price > ctx.ema200)
    )
    if above_stack:
        ema200_txt = (
            f", and EMA200 ({_inr(ctx.ema200)})" if ctx.ema200 is not None else ""
        )
        reasons.append(
            (
                10,
                f"Uptrend: price {_inr(ctx.price)} is above EMA20 "
                f"({_inr(ctx.ema20 or 0.0)}) and EMA50 ({_inr(ctx.ema50 or 0.0)})"
                f"{ema200_txt}.",
            )
        )
    elif ctx.ema20 is not None and ctx.price > ctx.ema20:
        reasons.append(
            (20, f"Price {_inr(ctx.price)} is above its EMA20 ({_inr(ctx.ema20)}).")
        )
    if ctx.supertrend_dir == 1:
        reasons.append((15, "Supertrend is bullish."))
    if ctx.macd is not None and ctx.macd_signal is not None and ctx.macd > ctx.macd_signal:
        hist_txt = f" (histogram {ctx.macd_hist:+.2f})" if ctx.macd_hist is not None else ""
        reasons.append((20, f"MACD is above its signal line{hist_txt}."))
    if ctx.rsi14 is not None and 50.0 <= ctx.rsi14 <= 70.0:
        reasons.append(
            (
                25,
                f"RSI(14) at {ctx.rsi14:.1f} shows healthy momentum without being overbought.",
            )
        )
    if (
        ctx.rel_volume is not None
        and ctx.rel_volume >= 1.2
        and (ctx.return_5d or 0.0) > 0.0
    ):
        reasons.append(
            (22, f"Volume confirms the move ({ctx.rel_volume:.2f}× 20-day average).")
        )
    if ctx.return_20d is not None and ctx.return_20d > 3.0:
        reasons.append((30, f"20-day return is {ctx.return_20d:+.1f}%."))
    if ctx.high52 is not None and ctx.price >= ctx.high52 * 0.98:
        reasons.append(
            (
                28,
                f"Trading near its 52-week high ({_inr(ctx.high52)}) — potential breakout zone.",
            )
        )

    if ctx.rsi14 is not None and ctx.rsi14 > 70.0:
        risks.append(
            (
                10,
                f"RSI(14) at {ctx.rsi14:.1f} is overbought — late entries carry pullback risk.",
            )
        )
    if ctx.atr_pct is not None and ctx.atr_pct > 5.0:
        risks.append(
            (
                12,
                f"High volatility: ATR(14) is {ctx.atr_pct:.1f}% of price; keep position size small.",
            )
        )
    if ctx.ema200 is not None and ctx.price < ctx.ema200:
        risks.append(
            (
                8,
                f"Price is below its 200-day EMA ({_inr(ctx.ema200)}) — long-term trend is not bullish.",
            )
        )
    if ctx.ema50 is not None and ctx.price < ctx.ema50:
        risks.append(
            (15, f"Price is below its EMA50 ({_inr(ctx.ema50)}).")
        )
    if ctx.ema20 is not None and ctx.price < ctx.ema20:
        risks.append(
            (18, f"Price is below its EMA20 ({_inr(ctx.ema20)}).")
        )
    if ctx.drawdown_from_high_pct is not None and ctx.drawdown_from_high_pct > 20.0:
        risks.append(
            (
                14,
                f"Trading {ctx.drawdown_from_high_pct:.1f}% below its 52-week high.",
            )
        )
    if ctx.rel_volume is not None and ctx.rel_volume < 0.8:
        risks.append(
            (30, "Volume is below its 20-day average — weak participation.")
        )
    return reasons, risks


# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------
def _nearest_resistance(ctx: _TechContext, entry_mid: Decimal) -> Optional[Decimal]:
    threshold = entry_mid * Decimal("1.005")
    candidates: list[float] = []
    for value in (ctx.high20, ctx.high52):
        if value is not None and value > 0 and Decimal(str(value)) > threshold:
            candidates.append(value)
    if not candidates:
        return None
    return _q2(min(candidates))


def _build_targets(
    entry_mid: Decimal,
    entry_high: Decimal,
    stop: Decimal,
    resistance: Optional[Decimal],
    *,
    base_r: Decimal,
    min_r: Decimal,
    max_r: Decimal,
    second_r: Decimal,
) -> tuple[Decimal, Decimal]:
    risk = entry_mid - stop
    if risk <= 0:
        risk = max(entry_mid * Decimal("0.02"), Decimal("0.05"))
    target_1 = entry_mid + base_r * risk
    if resistance is not None:
        if entry_mid + min_r * risk <= resistance <= entry_mid + max_r * risk:
            target_1 = resistance
    target_1 = _q2(target_1)
    if target_1 <= entry_high:
        target_1 = _q2(entry_high + max(Decimal("0.5") * risk, Decimal("0.05")))
    target_2 = _q2(
        max(entry_mid + second_r * risk, target_1 + Decimal("0.5") * risk)
    )
    if target_2 <= target_1:
        target_2 = _q2(target_1 + Decimal("0.01"))
    return target_1, target_2


def _build_levels(
    horizon: str, price: Decimal, ctx: _TechContext
) -> dict[str, Decimal]:
    price = _q2(price)
    atr_d = (
        Decimal(str(ctx.atr14))
        if ctx.atr14 is not None and ctx.atr14 > 0
        else price * Decimal("0.02")
    )
    if atr_d <= 0:
        atr_d = price * Decimal("0.02")

    entry_high = price
    if horizon == "SWING":
        ema20_d = Decimal(str(ctx.ema20)) if ctx.ema20 is not None else None
        if (
            ema20_d is not None
            and price - Decimal("1.2") * atr_d <= ema20_d < price
        ):
            entry_low = ema20_d
        else:
            entry_low = price - Decimal("0.5") * atr_d
        entry_low = _q2(max(entry_low, price * Decimal("0.5")))
        entry_high = _q2(entry_high)
        if entry_low >= entry_high:
            entry_low = _q2(
                entry_high - max(Decimal("0.01"), entry_high * Decimal("0.002"))
            )
        entry_mid = _q2((entry_low + entry_high) / HALF)
        # Keep swing stops from becoming unrealistically tight on low-ATR stocks.
        stop_distance = max(
            Decimal("1.5") * atr_d, entry_low * Decimal("0.025")
        )
        stop = _q2(entry_low - stop_distance)
        if stop >= entry_low:
            stop = _q2(entry_low - Decimal("0.01"))
        if stop <= 0:
            stop = _q2(max(Decimal("0.01"), entry_low * Decimal("0.5")))
        resistance = _nearest_resistance(ctx, entry_mid)
        target_1, target_2 = _build_targets(
            entry_mid,
            entry_high,
            stop,
            resistance,
            base_r=Decimal("2.0"),
            min_r=Decimal("1.5"),
            max_r=Decimal("3.0"),
            second_r=Decimal("3.0"),
        )
    else:
        ema50_d = Decimal(str(ctx.ema50)) if ctx.ema50 is not None else None
        if (
            ema50_d is not None
            and price * Decimal("0.85") <= ema50_d < price
        ):
            entry_low = ema50_d
        else:
            entry_low = price - atr_d
        entry_low = _q2(max(entry_low, price * Decimal("0.5")))
        entry_high = _q2(entry_high)
        if entry_low >= entry_high:
            entry_low = _q2(
                entry_high - max(Decimal("0.01"), entry_high * Decimal("0.002"))
            )
        entry_mid = _q2((entry_low + entry_high) / HALF)
        # Positional stops allow at least 6% breathing room, or 2.5×ATR when
        # the stock is more volatile. If the 200-day average sits below entry
        # and tighter than the ATR stop, use the 200-day buffer instead.
        min_stop_distance = entry_low * Decimal("0.06")
        stop = entry_low - max(Decimal("2.5") * atr_d, min_stop_distance)
        ema200_val = ctx.ema200 if ctx.ema200 is not None else ctx.sma200
        ema200_d = Decimal(str(ema200_val)) if ema200_val is not None else None
        if ema200_d is not None and ema200_d < entry_low:
            ema_stop = ema200_d - Decimal("0.5") * atr_d
            if ema_stop > stop:
                stop = ema_stop
        stop = _q2(stop)
        floor = _q2(entry_mid * Decimal("0.75"))
        if stop < floor:
            stop = floor
        if stop >= entry_low:
            stop = _q2(entry_low - Decimal("0.5") * atr_d)
        if stop <= 0:
            stop = _q2(max(Decimal("0.01"), entry_low * Decimal("0.5")))
        resistance = (
            _q2(ctx.high52)
            if ctx.high52 is not None
            and Decimal(str(ctx.high52)) > entry_mid * Decimal("1.005")
            else None
        )
        target_1, target_2 = _build_targets(
            entry_mid,
            entry_high,
            stop,
            resistance,
            base_r=Decimal("3.0"),
            min_r=Decimal("2.0"),
            max_r=Decimal("5.0"),
            second_r=Decimal("5.0"),
        )

    risk_per_share = entry_mid - stop
    if risk_per_share <= 0:
        risk_per_share = max(entry_mid * Decimal("0.02"), Decimal("0.01"))
    reward_per_share = target_1 - entry_mid
    risk_pct = _q2((risk_per_share / entry_mid) * HUNDRED)
    reward_pct = _q2((reward_per_share / entry_mid) * HUNDRED)
    risk_reward = _q2(reward_per_share / risk_per_share)
    return {
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop_loss": stop,
        "target_1": target_1,
        "target_2": target_2,
        "risk_reward": risk_reward,
        "risk_pct": risk_pct,
        "reward_pct": reward_pct,
    }


# ---------------------------------------------------------------------------
# Blending / confidence / verdict
# ---------------------------------------------------------------------------
def _combine_scores(
    weights: dict[str, float], scores: dict[str, Optional[float]]
) -> tuple[float, float, float]:
    """Return `(weighted_score, coverage, weighted_std)` over available factors."""
    total_w = 0.0
    acc = 0.0
    for key, weight in weights.items():
        s = scores.get(key)
        if s is None:
            continue
        acc += s * weight
        total_w += weight
    if total_w <= 0:
        return 50.0, 0.0, 0.0
    score = acc / total_w
    variance = 0.0
    for key, weight in weights.items():
        s = scores.get(key)
        if s is None:
            continue
        variance += weight * (s - score) ** 2
    std = math.sqrt(variance / total_w)
    return score, total_w, std


def _confidence(coverage: float, std: float, *, horizon: str, has_fund: bool) -> int:
    agreement = max(0.0, 100.0 - std * 2.5)
    confidence = 0.55 * (coverage * 100.0) + 0.35 * agreement + 10.0
    if coverage < 0.72:
        confidence = min(confidence, 55.0)
    elif coverage < 0.85:
        confidence = min(confidence, 75.0)
    if horizon == "POSITIONAL" and not has_fund:
        confidence = min(confidence, 35.0)
    return int(round(_clamp(confidence, 5.0, 95.0)))


def _build_summary(
    horizon: str,
    verdict: str,
    score: float,
    confidence: int,
    strongest_label: str,
    strongest_score: float,
) -> str:
    label = (
        "swing (3–15 trading days)"
        if horizon == "SWING"
        else "positional (3–12 months)"
    )
    if verdict == "FAVORABLE":
        return (
            f"Favorable to BUY for {label}: composite score {score:.0f}/100 with "
            f"{confidence}% confidence. Strongest factor: {strongest_label} "
            f"({strongest_score:.0f}/100)."
        )
    if verdict == "WAIT":
        if score >= 55.0:
            return (
                f"Constructive but not a clean buy yet for {label} (score "
                f"{score:.0f}/100, confidence {confidence}%). Wait for a pullback "
                "into the entry zone or a breakout confirmation."
            )
        return (
            f"Mixed / neutral setup for {label} (score {score:.0f}/100, "
            f"confidence {confidence}%). Not favorable to buy right now."
        )
    return (
        f"NOT favorable to buy for {label} (score {score:.0f}/100, confidence "
        f"{confidence}%). Bearish evidence outweighs bullish signals."
    )


def _merge_ranked(
    blocks: Sequence[Sequence[tuple[int, str]]], *, limit: int, fallback: str
) -> list[str]:
    ranked: list[tuple[int, int, str]] = []
    order = 0
    for block in blocks:
        for priority, text in block:
            ranked.append((priority, order, text))
            order += 1
    ranked.sort(key=lambda item: (item[0], item[1]))
    out: list[str] = []
    for _, _, text in ranked:
        if text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    if not out:
        out.append(fallback)
    return out


def _build_horizon_suggestion(
    *,
    horizon: str,
    tech: _TechContext,
    mood: _MoodContext,
    fund: _FundContext,
    news: _NewsContext,
    price_dec: Decimal,
) -> HorizonSuggestion:
    scores: dict[str, Optional[float]] = {
        "technical": tech.score,
        "fundamental": fund.score,
        "news_internet": news.score,
        "stock_mood": mood.score,
    }
    weights = SWING_WEIGHTS if horizon == "SWING" else POSITIONAL_WEIGHTS
    score, coverage, std = _combine_scores(weights, scores)
    confidence = _confidence(
        coverage, std, horizon=horizon, has_fund=fund.score is not None
    )

    tech_reasons, tech_risks = _technical_reasons_and_risks(tech)
    extra_risks: list[tuple[int, str]] = []

    # --- Hard risk overrides ---
    severe_titles = news.high_severity_titles
    if severe_titles:
        score = min(score, 38.0)
    if horizon == "SWING":
        if tech.rsi14 is not None and tech.rsi14 > 80.0:
            score = min(score, 54.0)
            extra_risks.append(
                (
                    -1,
                    f"RSI(14) at {tech.rsi14:.1f} is deeply overbought — wait for a pullback before entering.",
                )
            )
    else:
        if (
            tech.ema200 is not None
            and tech.price < tech.ema200
            and tech.supertrend_dir == -1
        ):
            score = min(score, 54.0)
            extra_risks.append(
                (
                    -1,
                    "Long-term trend is bearish (price below EMA200 with bearish Supertrend) — avoid bottom-fishing.",
                )
            )
        if fund.score is None:
            score = min(score, 54.0)
            extra_risks.append(
                (
                    6,
                    "Fundamental data unavailable — positional suggestion is capped at WAIT with low confidence.",
                )
            )
    if fund.score is None and horizon == "SWING":
        extra_risks.append(
            (20, "Fundamental data unavailable — swing view relies less on valuation.")
        )
    if news.score is None:
        extra_risks.append(
            (25, "News sentiment unavailable — verdict relies on price data and fundamentals only.")
        )

    score = _clamp(score)
    verdict = verdict_from_score(score)

    available_factor_scores = [
        (FACTOR_LABELS[k], s) for k, s in scores.items() if s is not None
    ]
    strongest_label, strongest_score = max(
        available_factor_scores, key=lambda item: item[1]
    )
    summary = _build_summary(
        horizon, verdict, score, confidence, strongest_label, strongest_score
    )

    # --- Reasons / risks in horizon-appropriate priority ---
    if horizon == "SWING":
        reason_blocks = [
            tech_reasons,
            news.reasons,
            mood.reasons,
            fund.reasons,
        ]
    else:
        reason_blocks = [
            fund.reasons,
            tech_reasons,
            mood.reasons,
            news.reasons,
        ]
    reasons = _merge_ranked(
        reason_blocks,
        limit=4,
        fallback=f"Composite score {score:.0f}/100 from the available factors.",
    )
    risks = _merge_ranked(
        [extra_risks, news.risks, tech_risks, fund.risks, mood.risks],
        limit=3,
        fallback="Signals can shift quickly — the stop-loss defines the invalidation level.",
    )

    levels = _build_levels(horizon, price_dec, tech)
    return HorizonSuggestion(
        horizon=horizon,  # type: ignore[arg-type]
        horizon_label=HORIZON_LABELS[horizon],
        verdict=verdict,  # type: ignore[arg-type]
        favorable_to_buy=verdict == "FAVORABLE",
        score=_q2(score),
        confidence=confidence,
        summary=summary,
        entry_low=levels["entry_low"],
        entry_high=levels["entry_high"],
        stop_loss=levels["stop_loss"],
        target_1=levels["target_1"],
        target_2=levels["target_2"],
        risk_reward=levels["risk_reward"],
        risk_pct=levels["risk_pct"],
        reward_pct=levels["reward_pct"],
        reasons=reasons,
        risks=risks,
    )


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------
def _build_fundamentals_snapshot(
    raw: Optional[dict[str, Any]],
) -> FundamentalsSnapshot:
    if not isinstance(raw, dict):
        return FundamentalsSnapshot(available=False, error="Fundamentals unavailable.")
    allowed = set(FundamentalsSnapshot.model_fields.keys())
    payload = {k: v for k, v in raw.items() if k in allowed}
    try:
        return FundamentalsSnapshot(**payload)
    except Exception:  # noqa: BLE001 - defensive against upstream type surprises
        return FundamentalsSnapshot(available=False, error="Fundamentals data could not be parsed.")


def analyze_stock(
    *,
    symbol: str,
    exchange: Exchange,
    company_name: str,
    sector: str,
    quote: QuoteSnapshot,
    bars: Sequence[CandleBar],
    indicators: Optional[Sequence[IndicatorPoint]] = None,
    fundamentals: Optional[dict[str, Any]] = None,
    news: Optional[Sequence[dict[str, Any]]] = None,
    nifty_bars: Optional[Sequence[CandleBar]] = None,
    price_source: str = "",
    price_freshness_tier: Optional[str] = None,
    now: Optional[datetime] = None,
) -> StockAnalysisResponse:
    """Analyse daily bars + fundamentals + news into two buy/not-buy suggestions."""
    ordered_bars = sorted(bars, key=lambda bar: bar.ts)
    if len(ordered_bars) < MIN_BARS:
        raise ValueError(
            f"At least {MIN_BARS} daily candles are required for AI stock analysis; "
            f"got {len(ordered_bars)}."
        )
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    points = (
        list(indicators)
        if indicators is not None and len(indicators) == len(ordered_bars)
        else compute_indicators(ordered_bars)
    )

    tech = _build_tech_context(ordered_bars, points, quote)
    mood = _score_stock_mood(tech, nifty_bars=nifty_bars)
    fund = _score_fundamentals(fundamentals, tech.price)
    news_ctx = _score_news_internet(list(news or []), tech, now_dt)

    price_dec = quote.last_price if quote.last_price and quote.last_price > 0 else ordered_bars[-1].close
    swing = _build_horizon_suggestion(
        horizon="SWING",
        tech=tech,
        mood=mood,
        fund=fund,
        news=news_ctx,
        price_dec=price_dec,
    )
    positional = _build_horizon_suggestion(
        horizon="POSITIONAL",
        tech=tech,
        mood=mood,
        fund=fund,
        news=news_ctx,
        price_dec=price_dec,
    )

    factors = [
        FactorScore(
            key="technical",
            label="Technical",
            score=_q2(tech.score),
            label_text=_factor_label_text(tech.score),
            available=True,
            detail=(
                f"Trend {tech.trend_score:.0f} · Momentum {tech.momentum_score:.0f} · "
                f"Volume {tech.volume_score:.0f} · Volatility {tech.volatility_score:.0f} · "
                f"Range position {tech.breakout_score:.0f}"
            ),
            metrics=list(tech.metrics),
        ),
        FactorScore(
            key="fundamental",
            label="Fundamental",
            score=_q2(fund.score) if fund.score is not None else None,
            label_text=fund.label_text,
            available=fund.score is not None,
            detail=fund.detail,
            metrics=list(fund.metrics),
        ),
        FactorScore(
            key="news_internet",
            label="News & Internet Mood",
            score=_q2(news_ctx.score) if news_ctx.score is not None else None,
            label_text=news_ctx.label_text,
            available=news_ctx.score is not None,
            detail=(
                "Recency-weighted headline sentiment (60%) + retail participation "
                "proxy (40%) from volume/momentum; no social-media scraping."
            ),
            metrics=list(news_ctx.metrics),
        ),
        FactorScore(
            key="stock_mood",
            label="Stock Mood",
            score=_q2(mood.score),
            label_text=mood.label_text,
            available=True,
            detail=(
                f"Price/volume behaviour mood: {mood.label_text} "
                "(5d momentum, up-day breadth, drawdown, participation)."
            ),
            metrics=list(mood.metrics),
        ),
    ]

    snapshot = _build_fundamentals_snapshot(fundamentals)
    news_schemas: list[NewsItemSchema] = []
    for item in news or []:
        if not isinstance(item, dict):
            continue
        try:
            news_schemas.append(NewsItemSchema(**item))
        except Exception:  # noqa: BLE001 - skip malformed upstream items
            continue

    return StockAnalysisResponse(
        symbol=symbol,
        exchange=exchange,
        company_name=company_name or quote.company_name or symbol,
        sector=sector or snapshot.sector or quote.sector or "",
        generated_at=now_dt,
        last_price=price_dec,
        change_pct=quote.change_pct,
        price_source=price_source or quote.source,
        price_freshness_tier=price_freshness_tier or quote.freshness_tier.value,
        analysis_mode="DETERMINISTIC",
        factors=factors,
        swing=swing,
        positional=positional,
        news=news_schemas,
        news_summary=news_ctx.summary,
        fundamentals=snapshot,
        sources=[],
    )
