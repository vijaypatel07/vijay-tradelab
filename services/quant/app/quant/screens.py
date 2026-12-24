"""Daily swing & positional screens computed from cached NSE daily OHLCV.

Tier-1 "Screens" engine used by the /screens hub, Symbol metrics badges,
Morning Brief, Compare Stocks and Position Size tools. All numbers are derived
from the same adjusted daily OHLCV cache used by the S&P1 screener; no intraday
or derivatives data is required.

All screens are deterministic research outputs from the latest completed session
and are not investment advice.
"""

from __future__ import annotations

import math
import sqlite3
import threading
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

from app.quant import sp1_screener as sp1
from app.schemas.analysis import Sp1UniverseId
from app.schemas.common import Exchange
from app.schemas.screens import (
    CompareResponse,
    CompareStock,
    MorningBriefResponse,
    NiftyWeekPoint,
    ScreenMeta,
    ScreenResultResponse,
    ScreenStock,
    ScreenSummary,
    ScreensOverviewResponse,
    SectorLeader,
    StockMetricsResponse,
)
from signals.config import load_config, resolve_cache_path

# ---------------------------------------------------------------------------
# Screen definitions (copy shown in UI + API)
# ---------------------------------------------------------------------------
SCREEN_DEFINITIONS: list[dict[str, Any]] = [
    {
        "id": "stage2",
        "title": "Stage 2 Uptrend",
        "tagline": "Above rising 50D & 200D averages",
        "description": (
            "Stocks in a confirmed advancing phase: price above a rising 150-day average, "
            "above the 200-day average, with the 50-day average also rising. Ranked by "
            "relative strength rating."
        ),
        "rules": [
            "Close above 50D, 150D and 200D simple moving averages",
            "150D average rising over the last 20 sessions",
            "50D average above the 200D average; within 25% of the 52-week high",
            "RS rating 1–99 shown; sorted by RS rating",
        ],
    },
    {
        "id": "swing_pullback",
        "title": "Swing Pullback to 20-EMA",
        "tagline": "Uptrend stocks resting near the 20-day EMA",
        "description": (
            "Stocks in an uptrend that have pulled back toward the 20-day EMA while "
            "holding above the 50-day EMA. The recent 10-day swing low is shown as a "
            "natural place for a stop-loss reference."
        ),
        "rules": [
            "Stage 2 advancing context (above rising averages)",
            "Close within −2.5% to +3% of the 20-day EMA",
            "RSI(14) between 35 and 70",
            "Sorted by distance from the 20-day EMA",
        ],
    },
    {
        "id": "breakout_55d",
        "title": "55-Day Breakouts",
        "tagline": "Closes above the prior 55-session high",
        "description": (
            "Stocks that closed above the highest price of the previous 55 sessions. "
            "Volume-confirmed breaks (at least 2× the 50-day average volume) are "
            "flagged and ranked first."
        ),
        "rules": [
            "Close above the prior 55-session high",
            "Volume vs 50D average and traded value shown",
            "Strong volume flag when volume ≥ 2× 50D average",
            "Ranked by volume confirmation then volume ratio",
        ],
    },
    {
        "id": "vcp_base",
        "title": "VCP & Base Formation",
        "tagline": "Tightening contractions with volume dry-up near pivot",
        "description": (
            "Volatility Contraction Pattern (VCP) bases: at least two price falls from "
            "swing highs to swing lows, with each contraction smaller than the last, "
            "volume drying up and price near the base pivot / 60-day high."
        ),
        "rules": [
            "At least 2 contractions, each smaller than the prior one",
            "Last contraction ≤ 12% (base quality rewards tighter last falls)",
            "Price within −10% to +3% of the base pivot and above/within 2% of 50D EMA",
            "Volume dry-up when 5D average volume ≤ 0.8× 50D average",
            "Base quality score 0–100 combines contractions, dry-up, Stage 2 and RS",
        ],
    },
    {
        "id": "high_52w",
        "title": "52-Week High & Near-High",
        "tagline": "New highs today or within 2% of the yearly high",
        "description": (
            "Stocks that touched a new 52-week high during the latest session, closed "
            "above the old high, or finished within 2% of their 52-week high."
        ),
        "rules": [
            "Session high reached the prior 52-week high, or close within 2% of 52W high",
            "Shows whether the close held above the old 52-week high",
            "Distance from 52W high and volume ratio shown",
            "New highs first, then closest to the high",
        ],
    },
    {
        "id": "volume_shockers",
        "title": "Volume Shockers",
        "tagline": "At least 2× the 50-day average volume",
        "description": (
            "Stocks with unusual participation: latest session volume at least twice "
            "the 50-day average. Price direction and traded value are shown so up and "
            "down volume spikes can be separated."
        ),
        "rules": [
            "Latest volume ≥ 2× prior 50-session average volume",
            "Day change, close and traded value (₹ Cr) shown",
            "Ranked by volume vs average, biggest first",
        ],
    },
    {
        "id": "rs_leaders",
        "title": "Relative Strength Leaders",
        "tagline": "RS rating 80+ market leaders",
        "description": (
            "Relative strength rating ranks each stock 1–99 against the scanned "
            "universe using 40% 3-month return plus 20% each of 6, 9 and 12-month "
            "returns. RS 80+ puts a stock in the top fifth of the universe."
        ),
        "rules": [
            "RS rating ≥ 80 (top 20% of the scanned universe)",
            "Returns and stage context shown",
            "Ranked by RS rating then 3-month return",
        ],
    },
    {
        "id": "rsi_screen",
        "title": "RSI Extremes (14)",
        "tagline": "Oversold (<35) and overbought (>70) readings",
        "description": (
            "RSI(14) measures recent price momentum on a 0–100 scale. This screen "
            "lists oversold readings below 35 and overbought readings above 70 so "
            "you can study mean-reversion and trend-continuation context."
        ),
        "rules": [
            "Daily RSI(14) below 35 (Oversold) or above 70 (Overbought)",
            "Oversold does not mean cheap; read with trend and Stage context",
            "Sorted by the most extreme RSI first",
        ],
    },
    {
        "id": "supertrend",
        "title": "Supertrend Bullish Flips",
        "tagline": "Supertrend (10, 3) turned bullish in last 5 sessions",
        "description": (
            "Supertrend is an ATR-based trend line (10 periods, 3.0 multiplier) that "
            "sits below price in an uptrend and above price in a downtrend. This screen "
            "lists stocks with a fresh bullish flip in the last five sessions."
        ),
        "rules": [
            "Daily Supertrend (10, 3) currently bullish",
            "Bullish flip occurred within the last 5 sessions",
            "Ranked by RS rating and day change",
        ],
    },
    {
        "id": "macd_cross",
        "title": "MACD Bullish Crossovers",
        "tagline": "MACD (12, 26, 9) crossed above signal in last 5 sessions",
        "description": (
            "Stocks where the MACD line crossed back above its 9-day signal line in "
            "the last five sessions and remains above it. Crossovers are common, so "
            "use them alongside trend and relative strength context."
        ),
        "rules": [
            "MACD line crossed above signal line within last 5 sessions",
            "MACD still above signal line on the latest close",
            "Ranked by RS rating then histogram strength",
        ],
    },
    {
        "id": "ma_cross",
        "title": "Moving Average Crossovers",
        "tagline": "Golden/death crosses and 20/50 EMA crosses",
        "description": (
            "Recent moving-average crossovers: 50D crossing 200D (golden/death cross) "
            "within the last 20 sessions, or 20D EMA crossing 50D EMA within the last "
            "5 sessions."
        ),
        "rules": [
            "50D vs 200D crossover in last 20 sessions, or 20D EMA vs 50D EMA in last 5",
            "Signal label shows Golden/Death or EMA 20/50 Bullish/Bearish",
            "Ranked by RS rating",
        ],
    },
    {
        "id": "breakdown",
        "title": "Breakdown & Downside Risk",
        "tagline": "Weak structure, failed breakouts and support loss",
        "description": (
            "Downside-risk monitor for swing and positional holdings: stocks below "
            "their 50D and 200D averages with weak 1-month returns, or stocks whose "
            "recent 55-day breakout failed and fell more than 5% from the spike high."
        ),
        "rules": [
            "Close below 50D SMA and 200D SMA with 1-month return below −5%",
            "OR fresh failed 55-day breakout (fell >5% from the recent high)",
            "Ranked weakest first (1-month return ascending)",
        ],
    },
    {
        "id": "convergence",
        "title": "Scanner Convergence",
        "tagline": "Stocks passing 3 or more screens on the same day",
        "description": (
            "Names that appear on at least three of the main swing/positional lists "
            "on the same day: Stage 2, Swing Pullback, 55-Day Breakout, VCP/Base, "
            "52-Week High, Volume Shockers or RS Leaders."
        ),
        "rules": [
            "Matches 3 or more of the seven main screens on the same session",
            "Shows the list of matched screens for each stock",
            "Ranked by number of matches then RS rating",
        ],
    },
]

SCREEN_BY_ID: dict[str, dict[str, Any]] = {str(s["id"]): s for s in SCREEN_DEFINITIONS}
SCREEN_IDS: tuple[str, ...] = tuple(str(s["id"]) for s in SCREEN_DEFINITIONS)
MAIN_SCREEN_IDS: tuple[str, ...] = (
    "stage2",
    "swing_pullback",
    "breakout_55d",
    "vcp_base",
    "high_52w",
    "volume_shockers",
    "rs_leaders",
)

SCREEN_LABELS: dict[str, str] = {
    "stage2": "Stage 2",
    "swing_pullback": "20-EMA Pullback",
    "breakout_55d": "55D Breakout",
    "vcp_base": "VCP Base",
    "high_52w": "52W High",
    "volume_shockers": "Volume Shock",
    "rs_leaders": "RS Leader",
    "rsi_screen": "RSI Extreme",
    "supertrend": "Supertrend Flip",
    "macd_cross": "MACD Cross",
    "ma_cross": "MA Cross",
    "breakdown": "Breakdown",
    "convergence": "Convergence",
}

STAGE_LABELS: dict[int, str] = {
    1: "Stage 1 · Basing",
    2: "Stage 2 · Advancing",
    3: "Stage 3 · Topping",
    4: "Stage 4 · Declining",
}

# In-memory payload cache (per universe + cache path)
_PAYLOAD_LOCK = threading.Lock()
_PAYLOAD_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_PAYLOAD_TTL_SECONDS = 600.0


# ---------------------------------------------------------------------------
# Array helpers
# ---------------------------------------------------------------------------
def _sma_array(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if n < period or period <= 0:
        return out
    cs = np.cumsum(np.insert(arr.astype(float), 0, 0.0))
    out[period - 1 :] = (cs[period:] - cs[:-period]) / float(period)
    return out


def _ret_at(arr: np.ndarray, k: int) -> Optional[float]:
    if len(arr) <= k or arr[-k - 1] <= 0:
        return None
    return float((arr[-1] / arr[-k - 1] - 1.0) * 100.0)


def _round_or_none(v: Optional[float], ndigits: int = 2) -> Optional[float]:
    if v is None or not math.isfinite(float(v)):
        return None
    return round(float(v), ndigits)


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(v)))


def _supertrend_series(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 10, mult: float = 3.0
) -> tuple[np.ndarray, np.ndarray]:
    """Return (direction array, band array) matching sp1_screener._supertrend_dir."""
    n = len(close)
    atr = sp1._wilder_atr(high, low, close, period)
    dirs = np.zeros(n, dtype=int)
    bands = np.full(n, np.nan, dtype=float)
    fu = math.nan
    fl = math.nan
    pdir = 1
    for i in range(n):
        a = atr[i]
        if not math.isfinite(a):
            dirs[i] = 0
            continue
        hl2 = (high[i] + low[i]) * 0.5
        bu = hl2 + mult * a
        bl = hl2 - mult * a
        pc = close[i - 1] if i > 0 else close[i]
        if not math.isfinite(fu) or not math.isfinite(fl):
            fu = bu
            fl = bl
            pdir = 1 if close[i] >= hl2 else -1
        else:
            fu = bu if (bu < fu or pc > fu) else fu
            fl = bl if (bl > fl or pc < fl) else fl
            if pdir == 1:
                pdir = -1 if close[i] < fl else 1
            else:
                pdir = 1 if close[i] > fu else -1
        dirs[i] = pdir
        bands[i] = fl if pdir == 1 else fu
    return dirs, bands


def _vcp_contractions(
    high: np.ndarray, low: np.ndarray, lookback: int = 65, window: int = 5, min_fall: float = 3.5
) -> tuple[list[float], Optional[float]]:
    """Find descending swing-high → swing-low contractions over the recent base."""
    n = len(high)
    if n < 20:
        return [], None
    start = max(0, n - lookback)
    h = high[start:]
    l = low[start:]
    m = len(h)
    pivots: list[tuple[str, float, int]] = []
    for i in range(window, m - window):
        hi = float(h[i])
        lo = float(l[i])
        if hi >= float(np.max(h[i - window : i + window + 1])):
            if pivots and pivots[-1][0] == "H":
                if hi > pivots[-1][1]:
                    pivots[-1] = ("H", hi, i)
            else:
                pivots.append(("H", hi, i))
        if lo <= float(np.min(l[i - window : i + window + 1])):
            if pivots and pivots[-1][0] == "L":
                if lo < pivots[-1][1]:
                    pivots[-1] = ("L", lo, i)
            else:
                pivots.append(("L", lo, i))

    falls: list[float] = []
    last_high: Optional[float] = None
    for kind, price, _idx in pivots:
        if kind == "H":
            last_high = price
        elif kind == "L" and last_high is not None and last_high > 0:
            fall = (last_high - price) / last_high * 100.0
            if fall >= min_fall:
                falls.append(round(fall, 2))
            last_high = None

    # Longest strictly descending suffix (each contraction smaller than the prior).
    seq: list[float] = []
    for fall in reversed(falls):
        if not seq:
            seq.append(fall)
        elif fall > seq[-1] * 1.02:
            seq.append(fall)
        else:
            break
    seq.reverse()
    if len(seq) < 2:
        return [], None
    seq = seq[-4:]
    pivot = float(np.max(h))
    return seq, pivot


def _stage_at(
    i: int, cl: np.ndarray, sma50: np.ndarray, sma150: np.ndarray, sma200: np.ndarray
) -> Optional[int]:
    c = float(cl[i])
    s50 = sma50[i]
    s150 = sma150[i]
    s200 = sma200[i]
    if not (math.isfinite(s150) and math.isfinite(s200)):
        return None
    rising150 = i >= 20 and math.isfinite(sma150[i - 20]) and s150 > sma150[i - 20]
    if c > s150 and rising150 and c > s200 and s150 > s200:
        return 2
    if c < s150 and not rising150 and c < s200 and s150 < s200:
        return 4
    if c > s200 and ((not math.isfinite(s50)) or c < s50 or not rising150):
        return 3
    return 1


def _stage_and_since(df: pd.DataFrame, cl: np.ndarray) -> tuple[Optional[int], Optional[str]]:
    n = len(cl)
    sma50 = _sma_array(cl, 50)
    sma150 = _sma_array(cl, 150)
    sma200 = _sma_array(cl, 200)
    stage = _stage_at(n - 1, cl, sma50, sma150, sma200)
    if stage != 2:
        return stage, None
    dates = [str(d)[:10] for d in df.index]
    j = n - 1
    start = n - 1
    while j >= 0 and _stage_at(j, cl, sma50, sma150, sma200) == 2:
        start = j
        j -= 1
    return stage, (dates[start] if 0 <= start < len(dates) else None)


def _golden_death_cross(
    sma50: np.ndarray, sma200: np.ndarray, lookback: int = 20
) -> Optional[str]:
    n = len(sma50)
    if n < 2 or not math.isfinite(sma50[-1]) or not math.isfinite(sma200[-1]):
        return None
    for k in range(0, min(lookback, n - 1)):
        i = n - 1 - k
        if not all(
            math.isfinite(v)
            for v in (sma50[i - 1], sma200[i - 1], sma50[i], sma200[i])
        ):
            continue
        if (
            sma50[i - 1] <= sma200[i - 1]
            and sma50[i] > sma200[i]
            and sma50[-1] > sma200[-1]
        ):
            return "Golden 50/200"
        if (
            sma50[i - 1] >= sma200[i - 1]
            and sma50[i] < sma200[i]
            and sma50[-1] < sma200[-1]
        ):
            return "Death 50/200"
    return None


def _ema_cross_recent(ema20: np.ndarray, ema50: np.ndarray, lookback: int = 5) -> Optional[str]:
    n = len(ema20)
    if n < 2 or not math.isfinite(ema20[-1]) or not math.isfinite(ema50[-1]):
        return None
    for k in range(0, min(lookback, n - 1)):
        i = n - 1 - k
        if not all(
            math.isfinite(v) for v in (ema20[i - 1], ema50[i - 1], ema20[i], ema50[i])
        ):
            continue
        if ema20[i - 1] <= ema50[i - 1] and ema20[i] > ema50[i] and ema20[-1] > ema50[-1]:
            return "EMA 20/50 Bullish"
        if ema20[i - 1] >= ema50[i - 1] and ema20[i] < ema50[i] and ema20[-1] < ema50[-1]:
            return "EMA 20/50 Bearish"
    return None


# ---------------------------------------------------------------------------
# Per-symbol metrics
# ---------------------------------------------------------------------------
def compute_stock_metrics(
    symbol: str,
    df: pd.DataFrame,
    *,
    company_name: str = "",
    industry: str = "",
    cap_tier: str = "",
) -> Optional[dict[str, Any]]:
    """Compute all single-symbol metrics used by screens, compare & badges."""
    if df is None or len(df) < 60:
        return None
    sym = symbol.strip().upper()
    cl = df["close"].to_numpy(dtype=float)
    hi = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    op = df["open"].to_numpy(dtype=float)
    vo = np.maximum(0.0, df["volume"].to_numpy(dtype=float))
    price = float(cl[-1])
    if not (math.isfinite(price) and price > 0):
        return None
    n = len(cl)
    dates = [str(d)[:10] for d in df.index]
    as_of = dates[-1] if dates else None
    prev_close = float(cl[-2]) if n >= 2 and cl[-2] > 0 else None
    day_change_pct = ((price / prev_close - 1.0) * 100.0) if prev_close else None

    ema20_a = sp1._ema_sma_seeded(cl, 20)
    ema50_a = sp1._ema_sma_seeded(cl, 50)
    ema200_a = sp1._ema_sma_seeded(cl, 200)
    sma50_a = _sma_array(cl, 50)
    sma150_a = _sma_array(cl, 150)
    sma200_a = _sma_array(cl, 200)
    rsi_a = sp1._wilder_rsi(cl, 14)
    atr_a = sp1._wilder_atr(hi, lo, cl, 14)
    ema12_a = sp1._ema_sma_seeded(cl, 12)
    ema26_a = sp1._ema_sma_seeded(cl, 26)
    macd_a = ema12_a - ema26_a
    macd_sig_a = sp1._ema_sma_seeded(macd_a, 9)
    macd_hist_a = macd_a - macd_sig_a
    st_dirs, _st_bands = _supertrend_series(hi, lo, cl, 10, 3.0)

    ema20 = _round_or_none(float(ema20_a[-1]) if math.isfinite(ema20_a[-1]) else None)
    ema50 = _round_or_none(float(ema50_a[-1]) if math.isfinite(ema50_a[-1]) else None)
    ema200 = _round_or_none(float(ema200_a[-1]) if math.isfinite(ema200_a[-1]) else None)
    rsi14 = _round_or_none(float(rsi_a[-1]) if math.isfinite(rsi_a[-1]) else None, 1)
    atr14 = float(atr_a[-1]) if math.isfinite(atr_a[-1]) else None
    atr_pct = _round_or_none((atr14 / price * 100.0) if atr14 and atr14 > 0 else None)
    macd = _round_or_none(float(macd_a[-1]) if math.isfinite(macd_a[-1]) else None, 3)
    macd_hist = _round_or_none(
        float(macd_hist_a[-1]) if math.isfinite(macd_hist_a[-1]) else None, 3
    )

    # MACD bullish cross within last 5 sessions and still bullish.
    macd_cross_recent = False
    if n >= 2 and math.isfinite(macd_a[-1]) and math.isfinite(macd_sig_a[-1]):
        if macd_a[-1] > macd_sig_a[-1]:
            for k in range(0, min(5, n - 1)):
                i = n - 1 - k
                if (
                    math.isfinite(macd_a[i - 1])
                    and math.isfinite(macd_sig_a[i - 1])
                    and math.isfinite(macd_a[i])
                    and math.isfinite(macd_sig_a[i])
                    and macd_a[i - 1] <= macd_sig_a[i - 1]
                    and macd_a[i] > macd_sig_a[i]
                ):
                    macd_cross_recent = True
                    break

    st_dir = int(st_dirs[-1]) if n and st_dirs[-1] in (1, -1) else None
    supertrend_flip_recent = False
    if st_dir == 1:
        run = 0
        for j in range(n - 1, -1, -1):
            if st_dirs[j] == 1:
                run += 1
            else:
                break
        supertrend_flip_recent = 1 <= run <= 5

    ma_signal = _golden_death_cross(sma50_a, sma200_a, 20)
    if not ma_signal:
        ma_signal = _ema_cross_recent(ema20_a, ema50_a, 5)

    if ema20 and ema20 > 0:
        dist_ema20 = (price / ema20 - 1.0) * 100.0
    else:
        dist_ema20 = None
    if ema50 and ema50 > 0:
        dist_ema50 = (price / ema50 - 1.0) * 100.0
    else:
        dist_ema50 = None

    high52 = float(np.max(hi[-252:])) if n >= 1 else price
    low52 = float(np.min(lo[-252:])) if n >= 1 else price
    high52 = max(high52, price)
    low52 = min(low52, price)
    dist_52h = ((high52 - price) / high52 * 100.0) if high52 > 0 else None
    dist_52l = ((price - low52) / low52 * 100.0) if low52 > 0 else None
    if n >= 2:
        prior_high52 = float(np.max(hi[-252:-1]))
    else:
        prior_high52 = high52
    touched_52w = bool(n >= 1 and hi[-1] >= prior_high52 * 0.9999)
    closed_above_old = bool(n >= 1 and price > prior_high52)
    near_52w = dist_52h is not None and dist_52h <= 2.0

    avg_vol50_prior = float(np.mean(vo[-51:-1])) if n >= 51 else float(np.mean(vo[:-1])) if n >= 2 else None
    rel_vol_50d = (float(vo[-1]) / avg_vol50_prior) if avg_vol50_prior and avg_vol50_prior > 0 else None
    avg_vol10_prior = float(np.mean(vo[-11:-1])) if n >= 11 else None
    vol_surge_2d = bool(
        n >= 12
        and avg_vol10_prior
        and avg_vol10_prior > 0
        and vo[-1] >= 2.0 * avg_vol10_prior
        and vo[-2] >= 2.0 * float(np.mean(vo[-12:-2]) or 1.0)
    )
    avg_vol5 = float(np.mean(vo[-5:])) if n >= 5 else None
    avg_vol50 = float(np.mean(vo[-50:])) if n >= 50 else float(np.mean(vo))
    volume_dryup = bool(avg_vol5 is not None and avg_vol50 > 0 and avg_vol5 <= 0.8 * avg_vol50)
    traded_value_cr = price * float(vo[-1]) / 1e7
    tail20 = df.iloc[-20:]
    avg_turnover_20d_cr = float(
        (tail20["close"].astype(float) * tail20["volume"].astype(float)).mean()
    ) / 1e7

    prior55 = float(np.max(hi[-56:-1])) if n >= 56 else float(np.max(hi[:-1]))
    breakout_55d = bool(price > prior55)
    breakout_above_pct = ((price / prior55 - 1.0) * 100.0) if prior55 > 0 else None
    breakout_strong_volume = bool(breakout_55d and rel_vol_50d is not None and rel_vol_50d >= 2.0)

    # Failed breakout: recent 55-day spike followed by >5% slide from recent high.
    failed_breakout = False
    if n >= 65:
        recent_high = float(np.max(hi[-10:-1]))
        prior_base_high = float(np.max(hi[-65:-10]))
        if recent_high > prior_base_high and price < recent_high * 0.95:
            failed_breakout = True

    vcp_seq, vcp_pivot = _vcp_contractions(hi, lo, 65, 5, 3.5)
    vcp_count = len(vcp_seq)
    vcp_last_fall = vcp_seq[-1] if vcp_count >= 2 else None
    dist_from_pivot_pct = (
        ((price / vcp_pivot - 1.0) * 100.0) if vcp_pivot and vcp_pivot > 0 else None
    )

    adr20 = float(np.mean((hi[-20:] - lo[-20:]) / np.maximum(cl[-20:], 1e-9))) * 100.0

    stage, stage2_since = _stage_and_since(df, cl)

    ret_5 = _ret_at(cl, 5)
    ret_1m = _ret_at(cl, 21)
    ret_3m = _ret_at(cl, 63)
    ret_6m = _ret_at(cl, 126)
    ret_9m = _ret_at(cl, 189)
    ret_12m = _ret_at(cl, 252)

    swing_low_10d = float(np.min(lo[-10:])) if n >= 10 else None

    rsi_state: Optional[str] = None
    if rsi14 is not None:
        if rsi14 < 35:
            rsi_state = "Oversold"
        elif rsi14 > 70:
            rsi_state = "Overbought"

    sparkline = [round(float(x), 2) for x in cl[-120:]]

    return {
        "symbol": sym,
        "company_name": company_name,
        "industry": industry,
        "cap_tier": cap_tier or "Nifty 500",
        "exchange": Exchange.NSE,
        "as_of_session": as_of,
        "last_price": round(price, 2),
        "day_change_pct": _round_or_none(day_change_pct),
        "stage": stage,
        "stage_label": STAGE_LABELS.get(stage, "") if stage else "",
        "stage2": stage == 2,
        "stage2_since": stage2_since,
        "rs_rating": None,  # cross-sectional, assigned later
        "return_1m_pct": _round_or_none(ret_1m),
        "return_3m_pct": _round_or_none(ret_3m),
        "return_6m_pct": _round_or_none(ret_6m),
        "return_9m_pct": _round_or_none(ret_9m),
        "return_12m_pct": _round_or_none(ret_12m),
        "rsi14": rsi14,
        "rsi_state": rsi_state,
        "ema20": ema20,
        "ema50": ema50,
        "ema200": ema200,
        "dist_from_ema20_pct": _round_or_none(dist_ema20),
        "dist_from_ema50_pct": _round_or_none(dist_ema50),
        "atr_pct": atr_pct,
        "adr20_pct": _round_or_none(adr20),
        "macd": macd,
        "macd_hist": macd_hist,
        "macd_cross_recent": macd_cross_recent,
        "supertrend_dir": st_dir,
        "supertrend_flip_recent": supertrend_flip_recent,
        "ma_cross_signal": ma_signal,
        "high52": _round_or_none(high52),
        "low52": _round_or_none(low52),
        "dist_from_52w_high_pct": _round_or_none(dist_52h),
        "dist_from_52w_low_pct": _round_or_none(dist_52l),
        "touched_52w_high": touched_52w,
        "closed_above_old_high": closed_above_old,
        "near_52w_high": near_52w,
        "rel_volume_50d": _round_or_none(rel_vol_50d),
        "traded_value_cr": _round_or_none(traded_value_cr),
        "avg_turnover_20d_cr": _round_or_none(avg_turnover_20d_cr),
        "vol_surge_2d": vol_surge_2d,
        "volume_dryup": volume_dryup,
        "breakout_55d": breakout_55d,
        "breakout_high": _round_or_none(prior55),
        "breakout_above_pct": _round_or_none(breakout_above_pct),
        "breakout_strong_volume": breakout_strong_volume,
        "swing_low_10d": _round_or_none(swing_low_10d),
        "vcp_contractions": vcp_count,
        "vcp_last_fall_pct": _round_or_none(vcp_last_fall),
        "vcp_pivot": _round_or_none(vcp_pivot),
        "dist_from_pivot_pct": _round_or_none(dist_from_pivot_pct),
        "base_quality_score": None,  # assigned after RS rating & stage
        "failed_breakout": failed_breakout,
        "matched_screens": [],
        "screen_reason": "",
        "_sparkline": sparkline,
    }


def _assign_rs_ratings(stocks: list[dict[str, Any]]) -> None:
    """Assign RS rating 1–99: 40% 3M + 20% each 6M/9M/12M, percentile ranked."""
    scores: list[Optional[float]] = []
    for s in stocks:
        parts: list[tuple[float, float]] = []
        if s.get("return_3m_pct") is not None:
            parts.append((float(s["return_3m_pct"]), 0.40))
        for key in ("return_6m_pct", "return_9m_pct", "return_12m_pct"):
            v = s.get(key)
            if v is not None:
                parts.append((float(v), 0.20))
        if not parts or s.get("return_3m_pct") is None:
            scores.append(None)
            continue
        total_w = sum(w for _, w in parts)
        scores.append(sum(v * w for v, w in parts) / total_w if total_w > 0 else None)

    valid_indices = [i for i, v in enumerate(scores) if v is not None and math.isfinite(v)]
    if not valid_indices:
        return
    vals = np.array([scores[i] for i in valid_indices], dtype=float)
    order = np.argsort(vals, kind="mergesort")
    m = len(vals)
    ranks = np.empty(m, dtype=float)
    ranks[order] = np.arange(1, m + 1, dtype=float)
    ratings = np.clip(np.rint(1.0 + (ranks - 1.0) / max(1, m - 1) * 98.0), 1, 99)
    for pos, idx in enumerate(valid_indices):
        stocks[idx]["rs_rating"] = float(ratings[pos])


def _assign_base_quality_and_matches(stocks: list[dict[str, Any]]) -> None:
    for s in stocks:
        # Base quality score (only meaningful when VCP contractions are present)
        if s.get("vcp_contractions", 0) >= 2:
            score = 40.0
            score += min(16.0, (int(s["vcp_contractions"]) - 2) * 8.0)
            last_fall = s.get("vcp_last_fall_pct")
            if last_fall is not None:
                score += 16.0 if last_fall <= 5 else 12.0 if last_fall <= 8 else 6.0 if last_fall <= 12 else 0.0
            dp = s.get("dist_from_pivot_pct")
            if dp is not None:
                score += 14.0 if -5 <= dp <= 3 else 8.0 if -10 <= dp <= 5 else 0.0
            if s.get("volume_dryup"):
                score += 10.0
            if s.get("stage") == 2:
                score += 8.0
            rs = s.get("rs_rating")
            if rs is not None and rs >= 80:
                score += 8.0
            s["base_quality_score"] = round(_clamp(score), 1)

        matched = [sid for sid in SCREEN_IDS if sid != "convergence" and _matches_screen(sid, s)]
        main_count = sum(1 for sid in matched if sid in MAIN_SCREEN_IDS)
        if main_count >= 3:
            matched.append("convergence")
        s["matched_screens"] = sorted(
            matched, key=lambda sid: SCREEN_IDS.index(sid) if sid in SCREEN_IDS else 99
        )


def _matches_screen(screen_id: str, s: dict[str, Any]) -> bool:
    if screen_id == "stage2":
        d52 = s.get("dist_from_52w_high_pct")
        return bool(s.get("stage") == 2 and (d52 is None or d52 <= 25.0))
    if screen_id == "swing_pullback":
        d20 = s.get("dist_from_ema20_pct")
        rsi = s.get("rsi14")
        if s.get("stage") != 2 or d20 is None:
            return False
        if not (-2.5 <= d20 <= 3.0):
            return False
        if rsi is not None and not (35.0 <= rsi <= 70.0):
            return False
        return True
    if screen_id == "breakout_55d":
        return bool(s.get("breakout_55d"))
    if screen_id == "vcp_base":
        if int(s.get("vcp_contractions") or 0) < 2:
            return False
        last_fall = s.get("vcp_last_fall_pct")
        if last_fall is None or last_fall > 12.0:
            return False
        dp = s.get("dist_from_pivot_pct")
        if dp is None or not (-10.0 <= dp <= 3.0):
            return False
        if s.get("stage") not in (1, 2):
            return False
        d50 = s.get("dist_from_ema50_pct")
        if d50 is None or d50 < -2.0:
            return False
        return True
    if screen_id == "high_52w":
        return bool(s.get("touched_52w_high") or s.get("closed_above_old_high") or s.get("near_52w_high"))
    if screen_id == "volume_shockers":
        rv = s.get("rel_volume_50d")
        return rv is not None and rv >= 2.0
    if screen_id == "rs_leaders":
        rs = s.get("rs_rating")
        return rs is not None and rs >= 80.0
    if screen_id == "rsi_screen":
        rsi = s.get("rsi14")
        return rsi is not None and (rsi < 35.0 or rsi > 70.0)
    if screen_id == "supertrend":
        return bool(s.get("supertrend_flip_recent"))
    if screen_id == "macd_cross":
        return bool(s.get("macd_cross_recent"))
    if screen_id == "ma_cross":
        return s.get("ma_cross_signal") is not None
    if screen_id == "breakdown":
        d50 = s.get("dist_from_ema50_pct")
        dt = s.get("dist_from_52w_high_pct")
        r1m = s.get("return_1m_pct")
        weak_structure = bool(
            d50 is not None
            and d50 < -8.0
            and s.get("stage") in (3, 4)
            and r1m is not None
            and r1m < -5.0
        )
        return weak_structure or bool(s.get("failed_breakout"))
    if screen_id == "convergence":
        main_count = sum(1 for sid in MAIN_SCREEN_IDS if _matches_screen(sid, s))
        return main_count >= 3
    return False


def _screen_reason(screen_id: str, s: dict[str, Any]) -> str:
    if screen_id == "stage2":
        since = s.get("stage2_since")
        return f"Stage 2 advancing since {since}" if since else "Stage 2 advancing"
    if screen_id == "swing_pullback":
        d20 = s.get("dist_from_ema20_pct")
        return f"{d20:+.1f}% from 20-EMA" if d20 is not None else "Near 20-EMA"
    if screen_id == "breakout_55d":
        above = s.get("breakout_above_pct")
        rv = s.get("rel_volume_50d")
        bits = []
        if above is not None:
            bits.append(f"{above:.1f}% above 55D high")
        if rv is not None:
            bits.append(f"vol {rv:.2f}× avg")
        return " · ".join(bits) or "Closed above 55D high"
    if screen_id == "vcp_base":
        return f"{s.get('vcp_contractions', 0)} contractions, last {s.get('vcp_last_fall_pct', 0):.1f}%"
    if screen_id == "high_52w":
        if s.get("closed_above_old_high"):
            return "Closed above prior 52W high"
        if s.get("touched_52w_high"):
            return "Touched new 52W high"
        d = s.get("dist_from_52w_high_pct")
        return f"{d:.1f}% below 52W high" if d is not None else "Near 52W high"
    if screen_id == "volume_shockers":
        return f"Volume {s.get('rel_volume_50d', 0):.2f}× 50D average"
    if screen_id == "rs_leaders":
        return f"RS rating {s.get('rs_rating', 0):.0f}"
    if screen_id == "rsi_screen":
        return f"RSI {s.get('rsi14', 0):.1f} · {s.get('rsi_state', '')}"
    if screen_id == "supertrend":
        return "Supertrend turned bullish in last 5 sessions"
    if screen_id == "macd_cross":
        return "MACD crossed above signal in last 5 sessions"
    if screen_id == "ma_cross":
        return str(s.get("ma_cross_signal") or "MA crossover")
    if screen_id == "breakdown":
        if s.get("failed_breakout"):
            return "Failed 55D breakout, >5% below recent high"
        return f"Below averages, {s.get('return_1m_pct', 0):+.1f}% in 1M"
    if screen_id == "convergence":
        tags = [SCREEN_LABELS[t] for t in MAIN_SCREEN_IDS if t in (s.get("matched_screens") or [])]
        return " + ".join(tags)
    return ""


def _sort_key(screen_id: str, s: dict[str, Any]) -> Any:
    sym = str(s.get("symbol") or "")
    rs = s.get("rs_rating")
    if screen_id == "stage2":
        return (-(rs or 0), -(s.get("return_3m_pct") or -999), sym)
    if screen_id == "swing_pullback":
        d20 = s.get("dist_from_ema20_pct")
        return (abs(d20) if d20 is not None else 99, -(rs or 0), sym)
    if screen_id == "breakout_55d":
        return (
            0 if s.get("breakout_strong_volume") else 1,
            -(s.get("rel_volume_50d") or 0),
            sym,
        )
    if screen_id == "vcp_base":
        dp = s.get("dist_from_pivot_pct")
        return (
            -(s.get("base_quality_score") or 0),
            abs(dp) if dp is not None else 99,
            sym,
        )
    if screen_id == "high_52w":
        return (
            0 if s.get("closed_above_old_high") else 1,
            0 if s.get("touched_52w_high") else 1,
            s.get("dist_from_52w_high_pct") if s.get("dist_from_52w_high_pct") is not None else 99,
            sym,
        )
    if screen_id == "volume_shockers":
        return (-(s.get("rel_volume_50d") or 0), sym)
    if screen_id == "rs_leaders":
        return (-(rs or 0), -(s.get("return_3m_pct") or -999), sym)
    if screen_id == "rsi_screen":
        return (-abs((s.get("rsi14") or 50.0) - 50.0), -(rs or 0), sym)
    if screen_id == "supertrend":
        return (-(rs or 0), -(s.get("day_change_pct") or -999), sym)
    if screen_id == "macd_cross":
        return (-(rs or 0), -(s.get("macd_hist") or -999), sym)
    if screen_id == "ma_cross":
        golden = str(s.get("ma_cross_signal") or "").startswith("Golden")
        death = str(s.get("ma_cross_signal") or "").startswith("Death")
        return (0 if golden else 2 if death else 1, -(rs or 0), sym)
    if screen_id == "breakdown":
        return (
            (s.get("return_1m_pct") if s.get("return_1m_pct") is not None else 999),
            (rs if rs is not None else 999),
            sym,
        )
    if screen_id == "convergence":
        main_count = sum(1 for sid in MAIN_SCREEN_IDS if sid in (s.get("matched_screens") or []))
        return (-main_count, -(rs or 0), sym)
    return (sym,)


# ---------------------------------------------------------------------------
# Payload building & caching
# ---------------------------------------------------------------------------
def build_screen_payload(
    frames: dict[str, pd.DataFrame],
    *,
    universe: Sp1UniverseId = "nifty500",
    nifty_df: Optional[pd.DataFrame] = None,
    meta: Optional[dict[str, Any]] = None,
    nifty_summary: Optional[dict[str, Any]] = None,
    data_source: str = "LOCAL_OHLCV_CACHE",
    note: str = "",
    universe_size: Optional[int] = None,
) -> dict[str, Any]:
    """Compute all stock metrics & screen matches from a dict of symbol frames."""
    meta = meta or sp1._load_universe_meta()
    company_map: dict[str, str] = meta.get("company_map", {})
    industry_map: dict[str, str] = meta.get("industry_map", {})
    cap_tier_map: dict[str, str] = meta.get("cap_tier", {})
    stocks: list[dict[str, Any]] = []
    latest_as_of: Optional[str] = None
    for sym, df in frames.items():
        if df is None or df.empty or len(df) < 60:
            continue
        df2 = df.copy()
        df2.columns = [str(c).strip().lower() for c in df2.columns]
        s = compute_stock_metrics(
            sym,
            df2,
            company_name=company_map.get(sym, sym),
            industry=industry_map.get(sym, ""),
            cap_tier=cap_tier_map.get(sym, "Nifty 500"),
        )
        if s is None:
            continue
        if latest_as_of is None:
            latest_as_of = s.get("as_of_session")
        stocks.append(s)

    _assign_rs_ratings(stocks)
    _assign_base_quality_and_matches(stocks)
    for s in stocks:
        if s.get("as_of_session") and (latest_as_of is None or str(s["as_of_session"]) > str(latest_as_of)):
            latest_as_of = s.get("as_of_session")

    by_symbol = {str(s["symbol"]): s for s in stocks}

    if nifty_summary is None:
        nifty_summary = _build_nifty_summary(nifty_df)

    return {
        "universe": universe,
        "universe_label": sp1.UNIVERSE_LABELS.get(universe, universe),
        "universe_size": int(universe_size if universe_size is not None else len(meta.get("universes", {}).get(universe, frames))),
        "scanned_count": len(stocks),
        "as_of_session": latest_as_of,
        "data_source": data_source,
        "cache_available": len(stocks) > 0,
        "note": note,
        "stocks": stocks,
        "by_symbol": by_symbol,
        "nifty": nifty_summary,
    }


def _build_nifty_summary(nifty_df: Optional[pd.DataFrame]) -> dict[str, Any]:
    if nifty_df is None or nifty_df.empty or len(nifty_df) < 2:
        return {}
    df = nifty_df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    cl = df["close"].to_numpy(dtype=float)
    hi = df["high"].to_numpy(dtype=float) if "high" in df.columns else cl
    op = df["open"].to_numpy(dtype=float) if "open" in df.columns else cl
    dates = [str(d)[:10] for d in df.index]
    sma50 = _sma_array(cl, 50)
    sma200 = _sma_array(cl, 200)
    high52 = float(np.max(hi[-252:])) if len(hi) else float(cl[-1])
    summary: dict[str, Any] = {
        "as_of": dates[-1],
        "close": round(float(cl[-1]), 2),
        "change_pct": round((cl[-1] / cl[-2] - 1.0) * 100.0, 2) if cl[-2] > 0 else None,
        "sma50": round(float(sma50[-1]), 2) if math.isfinite(sma50[-1]) else None,
        "sma200": round(float(sma200[-1]), 2) if math.isfinite(sma200[-1]) else None,
        "dist_from_52w_high_pct": round((high52 - cl[-1]) / high52 * 100.0, 2) if high52 > 0 else None,
        "sparkline": [round(float(x), 2) for x in cl[-120:]],
        "return_1y_pct": _round_or_none(_ret_at(cl, 252)),
    }
    summary["above_sma50"] = (
        bool(cl[-1] > sma50[-1]) if math.isfinite(sma50[-1]) else None
    )
    summary["above_sma200"] = (
        bool(cl[-1] > sma200[-1]) if math.isfinite(sma200[-1]) else None
    )
    summary["weekly_timeline"] = _weekly_timeline(dates, op, cl)
    return summary


def _weekly_timeline(
    dates: list[str], open_arr: np.ndarray, close_arr: np.ndarray
) -> list[dict[str, Any]]:
    weeks: dict[str, dict[str, float]] = {}
    order: list[str] = []
    for i, d in enumerate(dates):
        try:
            dt = date.fromisoformat(d[:10])
        except ValueError:
            continue
        # Monday of that week
        monday = dt.toordinal() - dt.weekday()
        key = date.fromordinal(monday).isoformat()
        if key not in weeks:
            weeks[key] = {
                "week_start": key,
                "open": float(open_arr[i]) if math.isfinite(open_arr[i]) else float(close_arr[i]),
                "close": float(close_arr[i]),
            }
            order.append(key)
        else:
            weeks[key]["close"] = float(close_arr[i])
    points: list[dict[str, Any]] = []
    for key in order[-52:]:
        w = weeks[key]
        change = ((w["close"] / w["open"] - 1.0) * 100.0) if w["open"] > 0 else 0.0
        points.append(
            {
                "week_start": key,
                "open": round(w["open"], 2),
                "close": round(w["close"], 2),
                "change_pct": round(change, 2),
                "up": change >= 0,
            }
        )
    return points


def _load_frames_and_nifty(
    universe: Sp1UniverseId, cache_path: Optional[Path] = None
) -> tuple[dict[str, pd.DataFrame], Optional[pd.DataFrame], dict[str, Any]]:
    cfg = load_config()
    db_path = cache_path or resolve_cache_path(cfg)
    meta = sp1._load_universe_meta()
    symbols = list(meta["universes"].get(universe) or meta["universes"]["nifty500"])
    frames: dict[str, pd.DataFrame] = {}
    nifty_df: Optional[pd.DataFrame] = None
    sqlite_ok = False
    if db_path.is_file():
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro&immutable=1", uri=True)
            try:
                nf_rows = conn.execute(
                    "SELECT date, open, high, low, close, volume FROM bars "
                    "WHERE ticker='^NSEI' ORDER BY date DESC LIMIT 520"
                ).fetchall()
                if nf_rows:
                    nf_rows.reverse()
                    nifty_df = pd.DataFrame(
                        nf_rows, columns=["date", "open", "high", "low", "close", "volume"]
                    ).set_index("date").astype(float)
                for sym in symbols:
                    rows = conn.execute(
                        "SELECT date, open, high, low, close, volume FROM bars "
                        "WHERE ticker=? ORDER BY date DESC LIMIT 420",
                        (f"{sym}.NS",),
                    ).fetchall()
                    if len(rows) >= 60:
                        rows.reverse()
                        frames[sym] = (
                            pd.DataFrame(
                                rows,
                                columns=["date", "open", "high", "low", "close", "volume"],
                            )
                            .set_index("date")
                            .astype(float)
                        )
                sqlite_ok = True
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 - read-only serverless fallback
            frames.clear()
            nifty_df = None
            sqlite_ok = False

    missing = [s for s in symbols if s not in frames]
    live_used = False
    if missing:
        fetch_list = missing[:600] if len(missing) > 600 else missing
        try:
            live = sp1._fetch_live_batch(fetch_list)
            if live:
                frames.update(live)
                live_used = True
        except Exception:  # noqa: BLE001
            pass
        if nifty_df is None:
            nifty_df = _fetch_live_nifty_frame()

    if sqlite_ok and live_used:
        data_source = "HYBRID_CACHE_AND_YAHOO"
    elif live_used:
        data_source = "YAHOO_LIVE"
    elif sqlite_ok:
        data_source = "LOCAL_OHLCV_CACHE"
    else:
        data_source = "YAHOO_LIVE"

    info = {
        "data_source": data_source,
        "universe_size": len(symbols),
        "note": (
            "Scanned from cached daily OHLCV bars as of the latest completed session."
            if sqlite_ok
            else "Local cache unavailable; using live Yahoo Finance daily bars."
        ),
    }
    return frames, nifty_df, info


def _fetch_live_nifty_frame() -> Optional[pd.DataFrame]:
    try:
        import yfinance as yf

        raw = yf.download(
            "^NSEI", period="2y", interval="1d", auto_adjust=True, progress=False
        )
        if raw is None or raw.empty:
            return None
        if isinstance(raw.columns, pd.MultiIndex):
            raw.columns = [c[0] for c in raw.columns]
        df = sp1._norm_yf_subframe(raw)
        return df if not df.empty else None
    except Exception:  # noqa: BLE001
        return None


def get_universe_payload(
    universe: Sp1UniverseId = "nifty500", *, cache_path: Optional[Path] = None
) -> dict[str, Any]:
    key = f"{universe}:{str(cache_path or 'default')}"
    now = time.monotonic()
    with _PAYLOAD_LOCK:
        hit = _PAYLOAD_CACHE.get(key)
        if hit is not None and (now - hit[0]) < _PAYLOAD_TTL_SECONDS:
            return hit[1]
        # Compute while holding the lock so concurrent screen/brief/metrics calls
        # share one scan instead of duplicating the full-universe indicator work.
        frames, nifty_df, info = _load_frames_and_nifty(universe, cache_path)
        payload = build_screen_payload(
            frames,
            universe=universe,
            nifty_df=nifty_df,
            data_source=info["data_source"],
            note=info["note"],
            universe_size=info["universe_size"],
        )
        _PAYLOAD_CACHE[key] = (time.monotonic(), payload)
        return payload


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------
def _screen_meta(screen_id: str) -> ScreenMeta:
    raw = SCREEN_BY_ID.get(screen_id)
    if raw is None:
        raise KeyError(screen_id)
    return ScreenMeta(
        id=str(raw["id"]),
        title=str(raw["title"]),
        tagline=str(raw.get("tagline", "")),
        description=str(raw.get("description", "")),
        rules=list(raw.get("rules", [])),
    )


def _to_screen_stock(s: dict[str, Any], screen_id: str) -> ScreenStock:
    data = {k: v for k, v in s.items() if not k.startswith("_") and k != "sparkline"}
    data = {k: v for k, v in data.items() if k in ScreenStock.model_fields}
    data["screen_reason"] = _screen_reason(screen_id, s)
    return ScreenStock(**data)


def _sorted_matches(payload: dict[str, Any], screen_id: str) -> list[dict[str, Any]]:
    matches = [s for s in payload.get("stocks", []) if _matches_screen(screen_id, s)]
    matches.sort(key=lambda s: _sort_key(screen_id, s))
    return matches


def get_screens_overview(
    universe: Sp1UniverseId = "nifty500", *, cache_path: Optional[Path] = None
) -> ScreensOverviewResponse:
    payload = get_universe_payload(universe, cache_path=cache_path)
    summaries: list[ScreenSummary] = []
    for meta in SCREEN_DEFINITIONS:
        sid = str(meta["id"])
        matches = _sorted_matches(payload, sid)
        summaries.append(
            ScreenSummary(
                id=sid,
                title=str(meta["title"]),
                tagline=str(meta.get("tagline", "")),
                description=str(meta.get("description", "")),
                rules=list(meta.get("rules", [])),
                count=len(matches),
                top_symbols=[str(s["symbol"]) for s in matches[:3]],
            )
        )
    note = payload.get("note", "")
    if payload.get("data_source") == "YAHOO_LIVE" and payload.get("universe_size", 0) > 600:
        note = f"{note} Live fallback is limited to the first 600 symbols of this universe."
    return ScreensOverviewResponse(
        as_of_session=payload.get("as_of_session"),
        universe=universe,
        universe_label=payload.get("universe_label", "Nifty 500"),
        universe_size=int(payload.get("universe_size", 0)),
        scanned_count=int(payload.get("scanned_count", 0)),
        data_source=str(payload.get("data_source", "LOCAL_OHLCV_CACHE")),
        cache_available=bool(payload.get("cache_available", False)),
        note=note,
        screens=summaries,
    )


def get_screen_result(
    screen_id: str,
    universe: Sp1UniverseId = "nifty500",
    *,
    limit: int = 150,
    cache_path: Optional[Path] = None,
) -> ScreenResultResponse:
    if screen_id not in SCREEN_BY_ID:
        raise KeyError(screen_id)
    payload = get_universe_payload(universe, cache_path=cache_path)
    matches = _sorted_matches(payload, screen_id)
    items = [_to_screen_stock(s, screen_id) for s in matches[: max(1, limit)]]
    return ScreenResultResponse(
        screen=_screen_meta(screen_id),
        as_of_session=payload.get("as_of_session"),
        universe=universe,
        universe_label=payload.get("universe_label", "Nifty 500"),
        universe_size=int(payload.get("universe_size", 0)),
        scanned_count=int(payload.get("scanned_count", 0)),
        match_count=len(matches),
        data_source=str(payload.get("data_source", "LOCAL_OHLCV_CACHE")),
        cache_available=bool(payload.get("cache_available", False)),
        note=str(payload.get("note", "")),
        items=items,
    )


def get_morning_brief(
    universe: Sp1UniverseId = "nifty500", *, cache_path: Optional[Path] = None
) -> MorningBriefResponse:
    payload = get_universe_payload(universe, cache_path=cache_path)
    stocks: list[dict[str, Any]] = payload.get("stocks", [])
    nifty: dict[str, Any] = payload.get("nifty") or {}
    as_of = nifty.get("as_of") or payload.get("as_of_session")
    scanned = len(stocks)

    above200 = 0
    above50 = 0
    for s in stocks:
        if s.get("ema200") is not None and s["last_price"] > float(s["ema200"]):
            above200 += 1
        if s.get("ema50") is not None and s["last_price"] > float(s["ema50"]):
            above50 += 1
    pct_above200 = round(above200 / scanned * 100.0, 1) if scanned else 0.0
    pct_above50 = round(above50 / scanned * 100.0, 1) if scanned else 0.0

    stage2_matches = _sorted_matches(payload, "stage2")
    breakouts = _sorted_matches(payload, "breakout_55d")
    highs = _sorted_matches(payload, "high_52w")
    volume = _sorted_matches(payload, "volume_shockers")
    vcp = _sorted_matches(payload, "vcp_base")
    pullbacks = _sorted_matches(payload, "swing_pullback")
    rs_leaders = _sorted_matches(payload, "rs_leaders")

    # New Stage 2 entries: Stage 2 since within the last 14 calendar days.
    as_of_date: Optional[date] = None
    try:
        as_of_date = date.fromisoformat(str(as_of)[:10]) if as_of else None
    except ValueError:
        as_of_date = None
    new_stage2_all: list[dict[str, Any]] = []
    if as_of_date is not None:
        for s in stage2_matches:
            since = s.get("stage2_since")
            if not since:
                continue
            try:
                since_d = date.fromisoformat(str(since)[:10])
            except ValueError:
                continue
            if 0 <= (as_of_date - since_d).days <= 14:
                new_stage2_all.append(s)

    # Leading sectors by average 1-month return, with Stage 2 share.
    by_industry: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in stocks:
        ind = str(s.get("industry") or "").strip()
        if ind:
            by_industry[ind].append(s)
    sectors: list[SectorLeader] = []
    for ind, members in by_industry.items():
        if len(members) < 2:
            continue
        rets = [m["return_1m_pct"] for m in members if m.get("return_1m_pct") is not None]
        avg_ret = round(sum(rets) / len(rets), 2) if rets else None
        stage2_c = sum(1 for m in members if m.get("stage") == 2)
        sectors.append(
            SectorLeader(
                industry=ind,
                count=len(members),
                avg_change_1m_pct=avg_ret,
                stage2_count=stage2_c,
                stage2_share_pct=round(stage2_c / len(members) * 100.0, 1),
            )
        )
    sectors.sort(
        key=lambda x: (
            -(x.avg_change_1m_pct if x.avg_change_1m_pct is not None else -999),
            -x.stage2_share_pct,
        )
    )
    sectors = sectors[:5]

    close = nifty.get("close")
    sma50 = nifty.get("sma50")
    sma200 = nifty.get("sma200")
    above50_b = nifty.get("above_sma50")
    above200_b = nifty.get("above_sma200")
    if above50_b is True and above200_b is True:
        regime_label, regime_note = "Uptrend", "Nifty 50 is above both its 50-DMA and 200-DMA."
    elif above200_b is True and above50_b is False:
        regime_label, regime_note = "Caution", "Nifty is above its 200-DMA but below the 50-DMA; short-term momentum is cooling."
    elif above200_b is False and above50_b is False:
        regime_label, regime_note = "Correction", "Nifty is below both the 50-DMA and 200-DMA; a defensive stance is warranted."
    elif above200_b is False and above50_b is True:
        regime_label, regime_note = "Recovering", "Nifty is above its 50-DMA but still below the 200-DMA."
    else:
        regime_label, regime_note = "Insufficient data", "Not enough Nifty history to compute the 50/200-DMA regime."

    timeline = [
        NiftyWeekPoint(**p) for p in (nifty.get("weekly_timeline") or []) if isinstance(p, dict)
    ]

    return MorningBriefResponse(
        as_of_session=as_of,
        universe=universe,
        universe_label=payload.get("universe_label", "Nifty 500"),
        universe_size=int(payload.get("universe_size", 0)),
        scanned_count=scanned,
        cache_available=bool(payload.get("cache_available", False)),
        data_source=str(payload.get("data_source", "LOCAL_OHLCV_CACHE")),
        note=str(payload.get("note", "")),
        nifty_close=close,
        nifty_change_pct=nifty.get("change_pct"),
        nifty_sma50=sma50,
        nifty_sma200=sma200,
        nifty_above_sma50=above50_b,
        nifty_above_sma200=above200_b,
        nifty_dist_from_52w_high_pct=nifty.get("dist_from_52w_high_pct"),
        regime_label=regime_label,
        regime_note=regime_note,
        pct_above_sma200=pct_above200,
        pct_above_sma50=pct_above50,
        stage2_count=len(stage2_matches),
        new_stage2_count=len(new_stage2_all),
        breakouts_55d_count=len(breakouts),
        high_52w_count=len(highs),
        volume_shockers_count=len(volume),
        vcp_count=len(vcp),
        swing_pullback_count=len(pullbacks),
        rs_leaders_count=len(rs_leaders),
        new_stage2=[_to_screen_stock(s, "stage2") for s in new_stage2_all[:8]],
        breakouts=[_to_screen_stock(s, "breakout_55d") for s in breakouts[:8]],
        leading_sectors=sectors,
        weekly_timeline=timeline,
    )


def _load_frame_for_symbol(symbol: str, cache_path: Optional[Path] = None) -> Optional[pd.DataFrame]:
    sym = symbol.strip().upper()
    if not sym:
        return None
    cfg = load_config()
    db_path = cache_path or resolve_cache_path(cfg)
    if db_path.is_file():
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro&immutable=1", uri=True)
            try:
                rows = conn.execute(
                    "SELECT date, open, high, low, close, volume FROM bars "
                    "WHERE ticker=? ORDER BY date DESC LIMIT 420",
                    (f"{sym}.NS",),
                ).fetchall()
            finally:
                conn.close()
            if len(rows) >= 60:
                rows.reverse()
                df = pd.DataFrame(
                    rows, columns=["date", "open", "high", "low", "close", "volume"]
                ).set_index("date").astype(float)
                return df
        except Exception:  # noqa: BLE001
            pass
    try:
        live = sp1._fetch_live_batch([sym])
        return live.get(sym)
    except Exception:  # noqa: BLE001
        return None


def get_stock_metrics(
    symbol: str,
    *,
    universe: Sp1UniverseId = "nifty500",
    cache_path: Optional[Path] = None,
) -> StockMetricsResponse:
    sym = symbol.strip().upper()
    payload = get_universe_payload(universe, cache_path=cache_path)
    s = payload.get("by_symbol", {}).get(sym)
    if s is None:
        df = _load_frame_for_symbol(sym, cache_path=cache_path)
        if df is None:
            return StockMetricsResponse(found=False, symbol=sym)
        meta = sp1._load_universe_meta()
        s = compute_stock_metrics(
            sym,
            df,
            company_name=meta.get("company_map", {}).get(sym, sym),
            industry=meta.get("industry_map", {}).get(sym, ""),
            cap_tier=meta.get("cap_tier", {}).get(sym, "NSE EQ"),
        )
        if s is None:
            return StockMetricsResponse(found=False, symbol=sym)
        _assign_base_quality_and_matches([s])
    return StockMetricsResponse(
        found=True,
        symbol=str(s["symbol"]),
        company_name=str(s.get("company_name") or ""),
        industry=str(s.get("industry") or ""),
        cap_tier=str(s.get("cap_tier") or ""),
        as_of_session=s.get("as_of_session"),
        last_price=s.get("last_price"),
        day_change_pct=s.get("day_change_pct"),
        rs_rating=s.get("rs_rating"),
        stage=s.get("stage"),
        stage_label=str(s.get("stage_label") or ""),
        stage2_since=s.get("stage2_since"),
        rsi14=s.get("rsi14"),
        vcp_contractions=int(s.get("vcp_contractions") or 0),
        base_quality_score=s.get("base_quality_score"),
        dist_from_52w_high_pct=s.get("dist_from_52w_high_pct"),
        dist_from_pivot_pct=s.get("dist_from_pivot_pct"),
        volume_dryup=bool(s.get("volume_dryup")),
        rel_volume_50d=s.get("rel_volume_50d"),
        matched_screens=list(s.get("matched_screens") or []),
    )


def compare_stocks(
    symbols: list[str],
    *,
    universe: Sp1UniverseId = "nifty500",
    cache_path: Optional[Path] = None,
) -> CompareResponse:
    cleaned: list[str] = []
    for raw in symbols:
        sym = str(raw).strip().upper().replace(".NS", "")
        if sym and sym not in cleaned:
            cleaned.append(sym)
    cleaned = cleaned[:4]
    payload = get_universe_payload(universe, cache_path=cache_path)
    meta = sp1._load_universe_meta()
    out: list[CompareStock] = []
    for sym in cleaned:
        s = payload.get("by_symbol", {}).get(sym)
        if s is None:
            df = _load_frame_for_symbol(sym, cache_path=cache_path)
            s = None
            if df is not None:
                s = compute_stock_metrics(
                    sym,
                    df,
                    company_name=meta.get("company_map", {}).get(sym, sym),
                    industry=meta.get("industry_map", {}).get(sym, ""),
                    cap_tier=meta.get("cap_tier", {}).get(sym, "NSE EQ"),
                )
                if s is not None:
                    _assign_base_quality_and_matches([s])
        if s is None:
            out.append(CompareStock(symbol=sym))
            continue
        out.append(
            CompareStock(
                symbol=str(s["symbol"]),
                company_name=str(s.get("company_name") or ""),
                industry=str(s.get("industry") or ""),
                cap_tier=str(s.get("cap_tier") or ""),
                as_of_session=s.get("as_of_session"),
                last_price=s.get("last_price"),
                day_change_pct=s.get("day_change_pct"),
                return_1m_pct=s.get("return_1m_pct"),
                return_3m_pct=s.get("return_3m_pct"),
                return_6m_pct=s.get("return_6m_pct"),
                return_12m_pct=s.get("return_12m_pct"),
                rsi14=s.get("rsi14"),
                rs_rating=s.get("rs_rating"),
                stage=s.get("stage"),
                stage_label=str(s.get("stage_label") or ""),
                dist_from_52w_high_pct=s.get("dist_from_52w_high_pct"),
                rel_volume_50d=s.get("rel_volume_50d"),
                atr_pct=s.get("atr_pct"),
                matched_screens=list(s.get("matched_screens") or []),
                sparkline=list(s.get("_sparkline") or []),
            )
        )
    nifty = payload.get("nifty") or {}
    return CompareResponse(
        as_of_session=payload.get("as_of_session"),
        scanned_count=int(payload.get("scanned_count", 0)),
        cache_available=bool(payload.get("cache_available", False)),
        note=str(payload.get("note", "")),
        benchmark_symbol="^NSEI",
        benchmark_sparkline=list(nifty.get("sparkline") or []),
        benchmark_return_1y_pct=nifty.get("return_1y_pct"),
        stocks=out,
    )
