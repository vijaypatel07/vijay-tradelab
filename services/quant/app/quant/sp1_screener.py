"""Fast deterministic S&P1 (AI Stock Analyst) multi-universe OHLCV screener.

Supports 6 selectable NSE equity universes:
- ``nifty500``: Nifty 500 (default)
- ``total_market_750``: Nifty Total Market (750)
- ``smallcap_250``: Nifty Smallcap 250
- ``smallcap_500``: Nifty Smallcap 500 (Smallcap 250 + Microcap 250)
- ``microcap_250``: Nifty Microcap 250
- ``all_nse_eq``: All NSE Equity (EQ series only — excludes BE/BZ surveillance)

Uses a two-stage scan:
1. Fast Stage-1 liquidity & quality pre-filter (min price, min 20D avg daily
   turnover in INR Cr, exclude 2%/5% circuit-locked stocks).
2. Full Stage-2 deterministic S&P1 scoring (Technical + Stock Mood + RS vs Nifty).

Supports batched scanning via ``offset`` and ``batch_size`` so large universes
show live progress and stay well within serverless timeouts.
"""

from __future__ import annotations

import csv
import math
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

from app.market_data.equity_master import get_equity_master
from app.schemas.analysis import (
    Sp1ScreenerHit,
    Sp1ScreenerMode,
    Sp1ScreenerResponse,
    Sp1UniverseId,
)
from app.schemas.common import Exchange
from signals.config import PACKAGE_ROOT, load_config, resolve_cache_path

ASSETS_DIR = PACKAGE_ROOT / "assets"

UNIVERSE_LABELS: dict[Sp1UniverseId, str] = {
    "nifty500": "Nifty 500",
    "total_market_750": "Nifty Total Market (750)",
    "smallcap_250": "Nifty Smallcap 250",
    "smallcap_500": "Nifty Smallcap 500",
    "microcap_250": "Nifty Microcap 250",
    "all_nse_eq": "All NSE Equity (EQ)",
}

# In-memory cache for live Yahoo Finance bars (Vercel / uncached symbols).
_LIVE_CACHE_LOCK = threading.Lock()
_LIVE_CACHE_TTL_SECONDS = 900.0  # 15 minutes
_LIVE_BAR_CACHE: dict[str, tuple[float, pd.DataFrame]] = {}
_LIVE_NIFTY_RET50: tuple[float, Optional[float], Optional[str]] = (0.0, None, None)

# Cached universe metadata
_META_LOCK = threading.Lock()
_UNIVERSE_CACHE: Optional[dict[str, Any]] = None


def _read_index_csv(path: Path) -> tuple[list[str], dict[str, str], dict[str, str]]:
    """Read an official NSE index CSV (supports both bundled and archive headers)."""
    if not path.is_file():
        return [], {}, {}
    symbols: list[str] = []
    seen: set[str] = set()
    companies: dict[str, str] = {}
    industries: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            norm = {(k or "").strip().lower().replace(" ", "_"): (v or "").strip() for k, v in row.items()}
            sym = norm.get("symbol", "").upper()
            series = norm.get("series", "").upper()
            if not sym or sym in seen:
                continue
            # Skip spin-off placeholders (DUMMY*) and non-equity REIT series (RR) that break yfinance.
            if sym.startswith("DUMMY") or series == "RR":
                continue
            seen.add(sym)
            symbols.append(sym)
            comp = norm.get("company_name", "")
            ind = norm.get("industry", "")
            if comp:
                companies[sym] = comp
            if ind:
                industries[sym] = ind
    return symbols, companies, industries


def _load_universe_meta() -> dict[str, Any]:
    global _UNIVERSE_CACHE
    with _META_LOCK:
        if _UNIVERSE_CACHE is not None:
            return _UNIVERSE_CACHE

        n500, c500, i500 = _read_index_csv(ASSETS_DIR / "nifty500.csv")
        t750, ct750, it750 = _read_index_csv(ASSETS_DIR / "nifty_total_market_750.csv")
        sc250, csc, isc = _read_index_csv(ASSETS_DIR / "nifty_smallcap_250.csv")
        mc250, cmc, imc = _read_index_csv(ASSETS_DIR / "nifty_microcap_250.csv")

        sc500_seen: set[str] = set()
        sc500: list[str] = []
        for s in (*sc250, *mc250):
            if s not in sc500_seen:
                sc500_seen.add(s)
                sc500.append(s)

        # All NSE Equity (strictly EQ series only — excludes BE/BZ/SM/ST surveillance).
        eq_symbols: list[str] = []
        eq_companies: dict[str, str] = {}
        try:
            for entry in get_equity_master():
                if str(entry.series or "").strip().upper() == "EQ":
                    sym = entry.symbol.strip().upper()
                    eq_symbols.append(sym)
                    if entry.company_name:
                        eq_companies[sym] = entry.company_name
        except Exception:  # noqa: BLE001
            eq_symbols = list(t750 or n500)

        company_map: dict[str, str] = {}
        company_map.update(eq_companies)
        company_map.update(ct750)
        company_map.update(c500)
        company_map.update(csc)
        company_map.update(cmc)

        industry_map: dict[str, str] = {}
        industry_map.update(it750)
        industry_map.update(i500)
        industry_map.update(isc)
        industry_map.update(imc)

        # Most specific cap tier badge per symbol
        set_sc250 = set(sc250)
        set_mc250 = set(mc250)
        set_n500 = set(n500)
        set_t750 = set(t750)
        cap_tier: dict[str, str] = {}
        for s in set(eq_symbols) | set_t750 | set_n500 | set_sc250 | set_mc250:
            if s in set_sc250:
                cap_tier[s] = "Smallcap 250"
            elif s in set_mc250:
                cap_tier[s] = "Microcap 250"
            elif s in set_n500:
                cap_tier[s] = "Nifty 500"
            elif s in set_t750:
                cap_tier[s] = "Total Market 750"
            else:
                cap_tier[s] = "NSE EQ"

        meta = {
            "universes": {
                "nifty500": n500,
                "total_market_750": t750 or n500,
                "smallcap_250": sc250,
                "smallcap_500": sc500,
                "microcap_250": mc250,
                "all_nse_eq": eq_symbols or t750 or n500,
            },
            "company_map": company_map,
            "industry_map": industry_map,
            "cap_tier": cap_tier,
        }
        _UNIVERSE_CACHE = meta
        return meta


# ---------------------------------------------------------------------------
# Causal indicators (exact match with app/quant/stock_analysis.py)
# ---------------------------------------------------------------------------
def _ema_sma_seeded(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    valid = np.flatnonzero(np.isfinite(arr))
    if len(valid) == 0:
        return out
    first = int(valid[0])
    if n - first < period:
        return out
    seg = arr[first : first + period]
    if not np.all(np.isfinite(seg)):
        return out
    val = float(np.mean(seg))
    out[first + period - 1] = val
    mult = 2.0 / (period + 1.0)
    for i in range(first + period, n):
        x = arr[i]
        if not math.isfinite(x):
            continue
        val = (x - val) * mult + val
        out[i] = val
    return out


def _wilder_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan, dtype=float)
    if n < period:
        return out
    tr = np.empty(n, dtype=float)
    tr[0] = max(0.0, high[0] - low[0])
    prev_c = close[:-1]
    tr[1:] = np.maximum(
        0.0,
        np.maximum(
            high[1:] - low[1:],
            np.maximum(np.abs(high[1:] - prev_c), np.abs(low[1:] - prev_c)),
        ),
    )
    atr = float(np.mean(tr[:period]))
    out[period - 1] = atr
    pm1 = period - 1.0
    for i in range(period, n):
        atr = (atr * pm1 + tr[i]) / period
        out[i] = atr
    return out


def _wilder_rsi(close: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan, dtype=float)
    if n <= period:
        return out
    diff = np.diff(close)
    gains = np.where(diff > 0, diff, 0.0)
    losses = np.where(diff < 0, -diff, 0.0)
    ag = float(np.mean(gains[:period]))
    al = float(np.mean(losses[:period]))

    def _rsi(g: float, l: float) -> float:
        if g == 0.0 and l == 0.0:
            return 50.0
        if l == 0.0:
            return 100.0
        if g == 0.0:
            return 0.0
        return 100.0 - (100.0 / (1.0 + g / l))

    out[period] = _rsi(ag, al)
    pm1 = period - 1.0
    for i in range(period, n - 1):
        ag = (ag * pm1 + gains[i]) / period
        al = (al * pm1 + losses[i]) / period
        out[i + 1] = _rsi(ag, al)
    return out


def _supertrend_dir(
    high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 10, mult: float = 3.0
) -> int:
    n = len(close)
    atr = _wilder_atr(high, low, close, period)
    fu = math.nan
    fl = math.nan
    pdir = 1
    for i in range(n):
        a = atr[i]
        if not math.isfinite(a):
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
    return int(pdir)


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(v)))


def _finite(v: Any) -> Optional[float]:
    if v is None:
        return None
    try:
        fv = float(v)
    except (TypeError, ValueError):
        return None
    return fv if math.isfinite(fv) else None


def _is_circuit_locked(df: pd.DataFrame) -> bool:
    """Detect 2% / 5% upper or lower circuit-locked stocks on the latest session."""
    if len(df) < 2:
        return False
    h = float(df["high"].iloc[-1])
    l = float(df["low"].iloc[-1])
    c = float(df["close"].iloc[-1])
    pc = float(df["close"].iloc[-2])
    if c <= 0 or pc <= 0:
        return False
    # Zero intraday range (flat locked bar)
    if abs(h - l) <= 1e-6:
        return True
    ret_pct = abs((c / pc - 1.0) * 100.0)
    range_pct = ((h - l) / c) * 100.0
    if range_pct < 0.4 and (abs(ret_pct - 2.0) <= 0.18 or abs(ret_pct - 5.0) <= 0.22):
        return True
    return False


def _stage1_prefilter(
    df: pd.DataFrame,
    *,
    min_price: Optional[float],
    min_turnover_cr: Optional[float],
    exclude_circuit_locked: bool,
) -> tuple[bool, Optional[str], Optional[float]]:
    """Fast Stage-1 liquidity & quality check before full indicator scoring."""
    if len(df) < 60:
        return False, "history", None
    price = float(df["close"].iloc[-1])
    if not (math.isfinite(price) and price > 0):
        return False, "price", None

    if min_price is not None and min_price > 0 and price < min_price:
        return False, "price", None

    tail20 = df.iloc[-20:]
    turnover_cr = float((tail20["close"].astype(float) * tail20["volume"].astype(float)).mean()) / 1e7
    if min_turnover_cr is not None and min_turnover_cr > 0 and turnover_cr < min_turnover_cr:
        return False, "turnover", turnover_cr

    if exclude_circuit_locked and _is_circuit_locked(df):
        return False, "circuit", turnover_cr

    return True, None, turnover_cr


def _build_levels(
    horizon: str,
    price: float,
    atr14: Optional[float],
    ema20: Optional[float],
    ema50: Optional[float],
    ema200: Optional[float],
    sma200: Optional[float],
    high20: float,
    high52: float,
) -> dict[str, float]:
    atr = atr14 if (atr14 is not None and atr14 > 0) else price * 0.02
    entry_high = round(price, 2)
    if horizon == "SWING":
        if ema20 is not None and (price - 1.2 * atr <= ema20 < price):
            entry_low = ema20
        else:
            entry_low = price - 0.5 * atr
        entry_low = round(max(entry_low, price * 0.5), 2)
        if entry_low >= entry_high:
            entry_low = round(entry_high - max(0.01, entry_high * 0.002), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop = round(entry_low - max(1.5 * atr, entry_low * 0.025), 2)
        if stop >= entry_low:
            stop = round(entry_low - 0.01, 2)
        if stop <= 0:
            stop = round(max(0.01, entry_low * 0.5), 2)
        thresh = entry_mid * 1.005
        cands = [v for v in (high20, high52) if math.isfinite(v) and v > thresh]
        res = round(min(cands), 2) if cands else None
        base_r, min_r, max_r, sec_r = 2.0, 1.5, 3.0, 3.0
    else:
        if ema50 is not None and (price * 0.85 <= ema50 < price):
            entry_low = ema50
        else:
            entry_low = price - atr
        entry_low = round(max(entry_low, price * 0.5), 2)
        if entry_low >= entry_high:
            entry_low = round(entry_high - max(0.01, entry_high * 0.002), 2)
        entry_mid = round((entry_low + entry_high) / 2.0, 2)
        stop = entry_low - max(2.5 * atr, entry_low * 0.06)
        ref200 = ema200 if ema200 is not None else sma200
        if ref200 is not None and ref200 < entry_low:
            es = ref200 - 0.5 * atr
            if es > stop:
                stop = es
        stop = round(stop, 2)
        floor = round(entry_mid * 0.75, 2)
        if stop < floor:
            stop = floor
        if stop >= entry_low:
            stop = round(entry_low - 0.5 * atr, 2)
        if stop <= 0:
            stop = round(max(0.01, entry_low * 0.5), 2)
        res = round(high52, 2) if high52 > entry_mid * 1.005 else None
        base_r, min_r, max_r, sec_r = 3.0, 2.0, 5.0, 5.0

    risk = entry_mid - stop
    if risk <= 0:
        risk = max(entry_mid * 0.02, 0.05)
    t1 = entry_mid + base_r * risk
    if res is not None and (entry_mid + min_r * risk <= res <= entry_mid + max_r * risk):
        t1 = res
    t1 = round(t1, 2)
    if t1 <= entry_high:
        t1 = round(entry_high + max(0.5 * risk, 0.05), 2)
    t2 = round(max(entry_mid + sec_r * risk, t1 + 0.5 * risk), 2)
    if t2 <= t1:
        t2 = round(t1 + 0.01, 2)

    reward = t1 - entry_mid
    return {
        "entry_low": entry_low,
        "entry_high": entry_high,
        "stop_loss": stop,
        "target_1": t1,
        "target_2": t2,
        "risk_reward": round(reward / risk, 2) if risk > 0 else 0.0,
        "risk_pct": round(risk / entry_mid * 100.0, 2) if entry_mid > 0 else 0.0,
        "reward_pct": round(reward / entry_mid * 100.0, 2) if entry_mid > 0 else 0.0,
    }


def _score_latest(df: pd.DataFrame, nifty_ret50: Optional[float]) -> Optional[dict[str, Any]]:
    if len(df) < 60:
        return None
    cl = df["close"].to_numpy(dtype=float)
    hi = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    vo = np.maximum(0.0, df["volume"].to_numpy(dtype=float))
    price = float(cl[-1])
    if not (math.isfinite(price) and price > 0):
        return None

    ema20_a = _ema_sma_seeded(cl, 20)
    ema50_a = _ema_sma_seeded(cl, 50)
    ema200_a = _ema_sma_seeded(cl, 200)
    sma200_v = float(np.mean(cl[-200:])) if len(cl) >= 200 else None
    rsi_a = _wilder_rsi(cl, 14)
    atr_a = _wilder_atr(hi, lo, cl, 14)
    ema12_a = _ema_sma_seeded(cl, 12)
    ema26_a = _ema_sma_seeded(cl, 26)
    macd_a = ema12_a - ema26_a
    macd_sig_a = _ema_sma_seeded(macd_a, 9)
    macd_hist_a = macd_a - macd_sig_a
    st_dir = _supertrend_dir(hi, lo, cl, 10, 3.0)

    ema20 = _finite(ema20_a[-1])
    ema50 = _finite(ema50_a[-1])
    ema200 = _finite(ema200_a[-1])
    sma200 = _finite(sma200_v)
    rsi14 = _finite(rsi_a[-1])
    atr14 = _finite(atr_a[-1])
    macd = _finite(macd_a[-1])
    macd_sig = _finite(macd_sig_a[-1])
    macd_hist = _finite(macd_hist_a[-1])
    prev_macd_hist = _finite(macd_hist_a[-2]) if len(macd_hist_a) >= 2 else None

    atr_pct = (atr14 / price * 100.0) if (atr14 and atr14 > 0) else None
    high20 = float(np.max(hi[-20:]))
    low20 = float(np.min(lo[-20:]))
    high52 = max(float(np.max(hi[-250:])), price)
    low52 = min(float(np.min(lo[-250:])), price)
    dd_high = ((high52 - price) / high52 * 100.0) if high52 > 0 else None

    def _ret(k: int) -> Optional[float]:
        if len(cl) <= k or cl[-k - 1] <= 0:
            return None
        return float((price / cl[-k - 1] - 1.0) * 100.0)

    ret5 = _ret(5)
    ret20 = _ret(20)
    ret50 = _ret(50)

    avg_vol20_prior = float(np.mean(vo[-21:-1])) if len(vo) >= 21 else None
    rel_vol = (float(vo[-1]) / avg_vol20_prior) if (avg_vol20_prior and avg_vol20_prior > 0) else None
    avg_vol5 = float(np.mean(vo[-5:]))
    avg_vol50 = float(np.mean(vo[-50:])) if len(vo) >= 50 else float(np.mean(vo))
    vol_ratio_5_50 = (avg_vol5 / avg_vol50) if avg_vol50 > 0 else None

    win = cl[-21:] if len(cl) >= 21 else cl
    up_denom = max(1, len(win) - 1)
    up_days = int(np.sum(win[1:] > win[:-1]))

    trend = 50.0
    if ema20 is not None:
        trend += 8.0 if price > ema20 else -8.0
    if ema50 is not None:
        trend += 8.0 if price > ema50 else -8.0
    if ema200 is not None:
        trend += 10.0 if price > ema200 else -10.0
    if ema20 is not None and ema50 is not None:
        trend += 7.0 if ema20 > ema50 else -7.0
    if ema50 is not None and ema200 is not None:
        trend += 7.0 if ema50 > ema200 else -7.0
    trend += 10.0 if st_dir == 1 else -10.0
    trend = _clamp(trend)

    mom = 50.0
    if rsi14 is not None:
        if 55.0 <= rsi14 <= 70.0:
            mom += 15.0
        elif 50.0 <= rsi14 < 55.0:
            mom += 6.0
        elif 35.0 <= rsi14 < 45.0:
            mom -= 8.0
        elif rsi14 < 35.0:
            mom -= 15.0
        elif 70.0 < rsi14 <= 80.0:
            mom += 5.0
        elif rsi14 > 80.0:
            mom -= 10.0
    if macd is not None and macd_sig is not None:
        mom += 10.0 if macd > macd_sig else -10.0
    if macd_hist is not None and prev_macd_hist is not None:
        mom += 5.0 if macd_hist > prev_macd_hist else -5.0
    if ret20 is not None:
        mom += 10.0 if ret20 > 5.0 else (5.0 if ret20 > 0.0 else (-5.0 if ret20 > -5.0 else -10.0))
    if ret50 is not None:
        mom += 10.0 if ret50 > 10.0 else (5.0 if ret50 > 0.0 else (-5.0 if ret50 > -10.0 else -10.0))
    mom = _clamp(mom)

    vsc = 50.0
    bull5 = (ret5 or 0.0) > 0.0
    if rel_vol is not None:
        if rel_vol >= 2.0:
            vsc += 20.0 if bull5 else -15.0
        elif rel_vol >= 1.2:
            vsc += 12.0 if bull5 else -8.0
        elif rel_vol >= 0.8:
            vsc += 2.0 if bull5 else 0.0
        else:
            vsc -= 5.0
    vsc = _clamp(vsc)

    if atr_pct is None or atr_pct <= 1.5:
        volat = 55.0
    elif atr_pct <= 3.0:
        volat = 75.0
    elif atr_pct <= 5.0:
        volat = 65.0
    elif atr_pct <= 7.0:
        volat = 45.0
    else:
        volat = 25.0

    pos20 = ((price - low20) / (high20 - low20)) if high20 > low20 else 0.5
    pos52 = ((price - low52) / (high52 - low52)) if high52 > low52 else 0.5
    brk = _clamp((0.6 * pos20 + 0.4 * pos52) * 100.0)
    tech_score = _clamp(0.35 * trend + 0.30 * mom + 0.10 * vsc + 0.10 * volat + 0.15 * brk)

    mood = 50.0
    if ret5 is not None:
        mood += max(-12.0, min(12.0, ret5 * 2.0))
    mood += max(-20.0, min(20.0, (up_days / up_denom - 0.5) * 40.0))
    if dd_high is not None:
        mood += 8.0 if dd_high <= 5.0 else (2.0 if dd_high <= 15.0 else (-6.0 if dd_high <= 25.0 else -12.0))
    if vol_ratio_5_50 is not None:
        if vol_ratio_5_50 >= 1.3:
            mood += 8.0 if bull5 else -8.0
        elif vol_ratio_5_50 <= 0.7:
            mood -= 4.0
    if atr_pct is not None and atr_pct > 6.0:
        mood -= 8.0
    rs50: Optional[float] = None
    if ret50 is not None and nifty_ret50 is not None:
        rs50 = ret50 - nifty_ret50
        mood += max(-15.0, min(15.0, rs50 * 1.5))
    mood = _clamp(mood)

    swing_score = _clamp((0.55 * tech_score + 0.15 * mood) / 0.70)
    if rsi14 is not None and rsi14 > 80.0:
        swing_score = min(swing_score, 54.0)

    pos_score = _clamp((0.25 * tech_score + 0.20 * mood) / 0.45)
    if ema200 is not None and price < ema200 and st_dir == -1:
        pos_score = min(pos_score, 54.0)

    return {
        "as_of_session": str(df.index[-1])[:10],
        "price": round(price, 2),
        "swing_score": round(swing_score, 2),
        "positional_score": round(pos_score, 2),
        "tech_score": round(tech_score, 2),
        "mood_score": round(mood, 2),
        "rsi14": round(rsi14, 1) if rsi14 is not None else None,
        "return_20d_pct": round(ret20, 2) if ret20 is not None else None,
        "return_50d_pct": round(ret50, 2) if ret50 is not None else None,
        "rel_volume": round(rel_vol, 2) if rel_vol is not None else None,
        "rs_vs_nifty_50d_pct": round(rs50, 2) if rs50 is not None else None,
        "drawdown_from_52w_high_pct": round(dd_high, 2) if dd_high is not None else None,
        "atr14": atr14,
        "ema20": ema20,
        "ema50": ema50,
        "ema200": ema200,
        "sma200": sma200,
        "high20": high20,
        "high52": high52,
    }


def _norm_yf_subframe(sub: pd.DataFrame) -> pd.DataFrame:
    sub = sub.copy()
    sub.columns = [str(c).strip().lower() for c in sub.columns]
    req = ["open", "high", "low", "close", "volume"]
    if any(c not in sub.columns for c in req):
        return pd.DataFrame()
    out = sub[req].apply(pd.to_numeric, errors="coerce").dropna(subset=["open", "high", "low", "close"])
    out["volume"] = out["volume"].fillna(0.0)
    out.index = [str(x)[:10] for x in out.index]
    return out


def _get_live_nifty_ret50() -> tuple[Optional[float], Optional[str]]:
    global _LIVE_NIFTY_RET50
    now = time.monotonic()
    with _LIVE_CACHE_LOCK:
        ts, ret, as_of = _LIVE_NIFTY_RET50
        if ret is not None and (now - ts) < _LIVE_CACHE_TTL_SECONDS:
            return ret, as_of

    import yfinance as yf

    raw = yf.download("^NSEI", period="6mo", interval="1d", auto_adjust=True, progress=False)
    if raw is None or raw.empty:
        return None, None
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = [c[0] for c in raw.columns]
    nf = _norm_yf_subframe(raw)
    if len(nf) < 51:
        return None, None
    as_of = str(nf.index[-1])[:10]
    c_now = float(nf["close"].iloc[-1])
    c_prev = float(nf["close"].iloc[-51])
    ret = ((c_now / c_prev - 1.0) * 100.0) if c_prev > 0 else None
    with _LIVE_CACHE_LOCK:
        _LIVE_NIFTY_RET50 = (now, ret, as_of)
    return ret, as_of


def _fetch_live_batch(symbols: list[str]) -> dict[str, pd.DataFrame]:
    """Fetch 1y daily bars via yfinance for a batch of symbols (with 15m TTL cache)."""
    now = time.monotonic()
    frames: dict[str, pd.DataFrame] = {}
    missing: list[str] = []
    with _LIVE_CACHE_LOCK:
        for sym in symbols:
            entry = _LIVE_BAR_CACHE.get(sym)
            if entry is not None and (now - entry[0]) < _LIVE_CACHE_TTL_SECONDS:
                frames[sym] = entry[1]
            else:
                missing.append(sym)

    if not missing:
        return frames

    import yfinance as yf

    tickers = [f"{s}.NS" for s in missing]
    raw = yf.download(
        tickers=tickers,
        period="1y",
        interval="1d",
        auto_adjust=True,
        group_by="ticker",
        threads=True,
        progress=False,
    )
    if raw is None or raw.empty:
        return frames

    if isinstance(raw.columns, pd.MultiIndex):
        level0 = set(raw.columns.get_level_values(0))
        with _LIVE_CACHE_LOCK:
            for sym in missing:
                t = f"{sym}.NS"
                if t not in level0:
                    continue
                df = _norm_yf_subframe(raw[t])
                if len(df) >= 2:
                    _LIVE_BAR_CACHE[sym] = (now, df)
                    frames[sym] = df
    elif len(missing) == 1:
        df = _norm_yf_subframe(raw)
        if len(df) >= 2:
            with _LIVE_CACHE_LOCK:
                _LIVE_BAR_CACHE[missing[0]] = (now, df)
                frames[missing[0]] = df

    return frames


def _build_hit(
    sym: str,
    res: dict[str, Any],
    turnover_cr: Optional[float],
    *,
    mode: Sp1ScreenerMode,
    min_score: float,
    company_map: dict[str, str],
    industry_map: dict[str, str],
    cap_tier_map: dict[str, str],
) -> tuple[Optional[Sp1ScreenerHit], bool, bool]:
    is_sw = res["swing_score"] >= min_score
    is_po = res["positional_score"] >= min_score
    include = (
        (mode == "swing" and is_sw)
        or (mode == "positional" and is_po)
        or (mode == "both" and (is_sw or is_po))
    )
    if not include:
        return None, is_sw, is_po

    if is_sw and is_po:
        primary: Any = "BOTH"
        level_horizon = "SWING" if mode == "swing" else "POSITIONAL"
        best = max(res["swing_score"], res["positional_score"])
    elif is_po:
        primary = "POSITIONAL"
        level_horizon = "POSITIONAL"
        best = res["positional_score"]
    else:
        primary = "SWING"
        level_horizon = "SWING"
        best = res["swing_score"]

    levels = _build_levels(
        level_horizon,
        res["price"],
        res["atr14"],
        res["ema20"],
        res["ema50"],
        res["ema200"],
        res["sma200"],
        res["high20"],
        res["high52"],
    )
    hit = Sp1ScreenerHit(
        symbol=sym,
        company_name=company_map.get(sym, sym),
        industry=industry_map.get(sym, ""),
        cap_tier=cap_tier_map.get(sym, "NSE EQ"),
        exchange=Exchange.NSE,
        as_of_session=res["as_of_session"],
        last_price=res["price"],
        primary_horizon=primary,
        best_score=round(best, 2),
        swing_score=res["swing_score"],
        positional_score=res["positional_score"],
        tech_score=res["tech_score"],
        mood_score=res["mood_score"],
        swing_buy=is_sw,
        positional_buy=is_po,
        rsi14=res["rsi14"],
        return_20d_pct=res["return_20d_pct"],
        return_50d_pct=res["return_50d_pct"],
        rel_volume=res["rel_volume"],
        avg_turnover_20d_cr=round(turnover_cr, 2) if turnover_cr is not None else None,
        rs_vs_nifty_50d_pct=res["rs_vs_nifty_50d_pct"],
        drawdown_from_52w_high_pct=res["drawdown_from_52w_high_pct"],
        **levels,
    )
    return hit, is_sw, is_po


def run_sp1_screener(
    *,
    mode: Sp1ScreenerMode = "both",
    universe: Sp1UniverseId = "nifty500",
    min_score: float = 70.0,
    limit: int = 150,
    min_turnover_cr: Optional[float] = 2.0,
    min_price: Optional[float] = 20.0,
    exclude_circuit_locked: bool = True,
    offset: int = 0,
    batch_size: Optional[int] = None,
    cache_path: Optional[Path] = None,
) -> Sp1ScreenerResponse:
    """Two-stage S&P1 screener across any supported NSE equity universe."""
    min_score = max(50.0, min(100.0, float(min_score)))
    cfg = load_config()
    db_path = cache_path or resolve_cache_path(cfg)
    meta = _load_universe_meta()
    all_symbols: list[str] = list(meta["universes"].get(universe) or meta["universes"]["nifty500"])
    company_map: dict[str, str] = meta["company_map"]
    industry_map: dict[str, str] = meta["industry_map"]
    cap_tier_map: dict[str, str] = meta["cap_tier"]
    universe_label = UNIVERSE_LABELS.get(universe, universe)
    total_symbols = len(all_symbols)

    if batch_size is not None:
        slice_syms = all_symbols[offset : offset + batch_size]
        has_more = (offset + batch_size) < total_symbols
    else:
        slice_syms = all_symbols
        has_more = False

    local_frames: dict[str, pd.DataFrame] = {}
    nifty_ret50: Optional[float] = None
    latest_as_of: Optional[str] = None
    sqlite_ok = False

    if db_path.is_file() and slice_syms:
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro&immutable=1", uri=True)
            try:
                nf_rows = conn.execute(
                    "SELECT date, close FROM bars WHERE ticker='^NSEI' ORDER BY date ASC"
                ).fetchall()
                if len(nf_rows) >= 51:
                    latest_as_of = str(nf_rows[-1][0])
                    c_now = float(nf_rows[-1][1])
                    c_prev = float(nf_rows[-51][1])
                    if c_prev > 0:
                        nifty_ret50 = (c_now / c_prev - 1.0) * 100.0
                for sym in slice_syms:
                    rows = conn.execute(
                        "SELECT date, open, high, low, close, volume FROM bars "
                        "WHERE ticker=? ORDER BY date DESC LIMIT 420",
                        (f"{sym}.NS",),
                    ).fetchall()
                    if len(rows) >= 60:
                        rows.reverse()
                        df = pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])
                        df = df.set_index("date").astype(float)
                        local_frames[sym] = df
                sqlite_ok = True
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 - safe fallback on read-only serverless FS
            local_frames.clear()
            sqlite_ok = False

    missing_syms = [s for s in slice_syms if s not in local_frames]
    live_frames: dict[str, pd.DataFrame] = {}
    if missing_syms:
        try:
            if nifty_ret50 is None:
                nifty_ret50, latest_as_of = _get_live_nifty_ret50()
            live_frames = _fetch_live_batch(missing_syms)
        except Exception as exc:  # noqa: BLE001
            if not local_frames:
                return Sp1ScreenerResponse(
                    as_of_session=latest_as_of,
                    mode=mode,
                    universe=universe,
                    universe_label=universe_label,
                    min_score=min_score,
                    universe_size=total_symbols,
                    scanned_count=0,
                    offset=offset,
                    batch_scanned=len(slice_syms),
                    total_symbols=total_symbols,
                    has_more=has_more,
                    data_source="YAHOO_LIVE",
                    cache_available=False,
                    note=f"Live Yahoo Finance scan failed: {str(exc)[:180]}",
                    items=[],
                )

    combined = {**local_frames, **live_frames}
    if local_frames and live_frames:
        data_source = "HYBRID_CACHE_AND_YAHOO"
    elif live_frames:
        data_source = "YAHOO_LIVE"
    elif sqlite_ok:
        data_source = "LOCAL_OHLCV_CACHE"
    else:
        data_source = "YAHOO_LIVE"

    hits: list[Sp1ScreenerHit] = []
    scanned = 0
    prefilter_passed = 0
    out_price = 0
    out_turnover = 0
    out_circuit = 0
    swing_cnt = 0
    pos_cnt = 0
    both_cnt = 0

    for sym in slice_syms:
        df = combined.get(sym)
        if df is None or df.empty:
            continue
        scanned += 1
        if latest_as_of is None:
            latest_as_of = str(df.index[-1])[:10]

        # Stage 1: fast liquidity & quality pre-filter
        ok, reason, turnover_cr = _stage1_prefilter(
            df,
            min_price=min_price,
            min_turnover_cr=min_turnover_cr,
            exclude_circuit_locked=exclude_circuit_locked,
        )
        if not ok:
            if reason == "price":
                out_price += 1
            elif reason == "turnover":
                out_turnover += 1
            elif reason == "circuit":
                out_circuit += 1
            continue
        prefilter_passed += 1

        # Stage 2: full S&P1 deterministic scoring
        res = _score_latest(df, nifty_ret50)
        if res is None:
            continue
        hit, is_sw, is_po = _build_hit(
            sym,
            res,
            turnover_cr,
            mode=mode,
            min_score=min_score,
            company_map=company_map,
            industry_map=industry_map,
            cap_tier_map=cap_tier_map,
        )
        if is_sw:
            swing_cnt += 1
        if is_po:
            pos_cnt += 1
        if is_sw and is_po:
            both_cnt += 1
        if hit is not None:
            hits.append(hit)

    if mode == "swing":
        hits.sort(key=lambda h: (-h.swing_score, h.symbol))
    elif mode == "positional":
        hits.sort(key=lambda h: (-h.positional_score, h.symbol))
    else:
        hits.sort(key=lambda h: (0 if h.primary_horizon == "BOTH" else 1, -h.best_score, h.symbol))

    return Sp1ScreenerResponse(
        as_of_session=latest_as_of,
        mode=mode,
        universe=universe,
        universe_label=universe_label,
        min_score=min_score,
        universe_size=total_symbols,
        scanned_count=scanned,
        offset=offset,
        batch_scanned=len(slice_syms),
        total_symbols=total_symbols,
        has_more=has_more,
        prefilter_passed=prefilter_passed,
        filtered_out_price=out_price,
        filtered_out_turnover=out_turnover,
        filtered_out_circuit=out_circuit,
        buy_count=len(hits),
        swing_buy_count=swing_cnt,
        positional_buy_count=pos_cnt,
        both_buy_count=both_cnt,
        data_source=data_source,
        cache_available=scanned > 0,
        note=(
            f"{universe_label}: scanned {scanned}/{len(slice_syms)} stocks "
            f"(Stage-1 passed {prefilter_passed}; filtered price={out_price}, "
            f"turnover={out_turnover}, circuit={out_circuit}) as of {latest_as_of or 'n/a'}."
        ),
        items=hits[:limit],
    )
