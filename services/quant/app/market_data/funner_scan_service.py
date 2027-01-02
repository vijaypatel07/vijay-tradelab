"""Funnel Scan — 5-Stage Multi-Layer Stock Screening Funnel (Strict & Weighted)."""

from __future__ import annotations

import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal, Optional

from app.market_data.catalog import NSE_STOCK_CATALOG
from app.market_data.flow_service import FLOW_UNIVERSE_SYMBOLS
from app.schemas.common import Exchange

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "funner_scan.yaml"

# Module-level thread-safe snapshot cache: (universe, date, cap) -> (expires_at, data)
_SNAPSHOT_CACHE_LOCK = threading.Lock()
_SNAPSHOT_CACHE: dict[tuple[str, str, int], tuple[float, dict[str, Any]]] = {}
_SNAPSHOT_CACHE_TTL_SEC = 1800.0  # 30 minutes

DEFAULT_CONFIG: dict[str, Any] = {
    "universe_min_turnover_cr": 5.0,
    "rvol_thresholds": {"high": 2.0, "mid": 1.5},
    "adx_strong": 25.0,
    "adx_weak": 20.0,
    "rsi_bullish": [50.0, 70.0],
    "delivery_percentile_window": 60,
    "consolidation_range_pct": 15.0,
    "consolidation_min_bars": 15,
    "pivot_bars": 5,
    "proximity_52w_thresholds": [5.0, 15.0],
    "sector_score_thresholds": {"strong_in": 65.0, "in": 50.0, "neutral": 35.0},
    "weights": {"trend": 30, "rs": 20, "participation": 25, "breakout": 15, "momentum": 10},
    "default_mode": "strict",
}


def load_funner_config() -> dict[str, Any]:
    """Load thresholds from config/funner_scan.yaml with safe defaults."""
    cfg = dict(DEFAULT_CONFIG)
    if not _CONFIG_PATH.exists():
        return cfg
    try:
        import yaml  # optional dependency

        loaded = yaml.safe_load(_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            cfg.update(loaded)
    except Exception as exc:
        logger.debug("funner_scan.yaml load skipped (using defaults): %s", exc)
    return cfg


def _match_filter(value: str, selected: list[str] | None) -> bool:
    """Critical filter semantics: empty / ['Any'] / ['All'] => pass unconditionally."""
    if not selected:
        return True
    norm = [s.strip() for s in selected if isinstance(s, str) and s.strip()]
    if not norm or "Any" in norm or "All" in norm:
        return True
    return value in norm


def _ema(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (period + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses += -d
    avg_g = gains / period
    avg_l = losses / period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (period - 1) + (d if d > 0 else 0.0)) / period
        avg_l = (avg_l * (period - 1) + (-d if d < 0 else 0.0)) / period
    if avg_l == 0:
        return 100.0
    rs = avg_g / avg_l
    return 100.0 - (100.0 / (1.0 + rs))


def _adx(bars: list[Any], period: int = 14) -> float:
    if len(bars) < period * 2 + 2:
        return 0.0
    trs, pdms, mdms = [], [], []
    for i in range(1, len(bars)):
        h, l = float(bars[i].high), float(bars[i].low)
        pc = float(bars[i - 1].close)
        ph, pl = float(bars[i - 1].high), float(bars[i - 1].low)
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        up = h - ph
        dn = pl - l
        pdms.append(up if up > dn and up > 0 else 0.0)
        mdms.append(dn if dn > up and dn > 0 else 0.0)
    tr_s = sum(trs[:period])
    p_s = sum(pdms[:period])
    m_s = sum(mdms[:period])
    dxs: list[float] = []
    for i in range(period, len(trs)):
        tr_s = tr_s - tr_s / period + trs[i]
        p_s = p_s - p_s / period + pdms[i]
        m_s = m_s - m_s / period + mdms[i]
        pdi = (100.0 * p_s / tr_s) if tr_s > 0 else 0.0
        mdi = (100.0 * m_s / tr_s) if tr_s > 0 else 0.0
        dxs.append((100.0 * abs(pdi - mdi) / (pdi + mdi)) if (pdi + mdi) > 0 else 0.0)
    if len(dxs) < period:
        return 0.0
    adx = sum(dxs[:period]) / period
    for dx in dxs[period:]:
        adx = (adx * (period - 1) + dx) / period
    return round(adx, 1)


def _compute_stock_snapshot(
    symbol: str,
    bars: list[Any],
    nifty_ret_20d: float,
    cfg: dict[str, Any],
) -> Optional[dict[str, Any]]:
    if len(bars) < 100:
        return None
    closes = [float(b.close) for b in bars]
    highs = [float(b.high) for b in bars]
    lows = [float(b.low) for b in bars]
    vols = [float(b.volume or 0) for b in bars]
    last_c = closes[-1]
    if last_c <= 0:
        return None

    e20 = _ema(closes, 20)
    e50 = _ema(closes, 50)
    e100 = _ema(closes, 100)
    rsi = _rsi(closes, 14)
    adx = _adx(bars, 14)

    # EMA alignment
    if e20[-1] > e50[-1] > e100[-1]:
        ema_alignment = "Fully Aligned (20>50>100)"
    elif e20[-1] > e50[-1] and abs(e50[-1] - e100[-1]) / max(1.0, e100[-1]) < 0.025:
        ema_alignment = "Developing (20>50, 50≈100)"
    else:
        ema_alignment = "Not Aligned"

    # Price vs EMA
    if last_c > e20[-1] and last_c > e50[-1] and last_c > e100[-1]:
        price_vs_ema = "Above all"
    elif last_c > e20[-1]:
        price_vs_ema = "Above 20 only"
    else:
        price_vs_ema = "Below all"

    # EMA slopes (10-bar normalized %)
    def _slope(arr: list[float]) -> float:
        return ((arr[-1] - arr[-11]) / arr[-11]) * 100.0 if len(arr) >= 11 and arr[-11] > 0 else 0.0

    s20, s50, s100 = _slope(e20), _slope(e50), _slope(e100)
    if s20 > 0 and s50 > 0 and s100 > 0:
        ema_slope = "All Up"
    elif s20 > 0 and s50 > 0:
        ema_slope = "20&50 Up"
    elif s20 < -0.5 and s50 < -0.5:
        ema_slope = "Down"
    else:
        ema_slope = "Flat"

    adx_strong = float(cfg.get("adx_strong", 25))
    adx_weak = float(cfg.get("adx_weak", 20))
    adx_bucket = (
        "Strong (≥25)"
        if adx >= adx_strong
        else "Moderate (20–25)"
        if adx >= adx_weak
        else "Weak (<20)"
    )

    rsi_lo, rsi_hi = cfg.get("rsi_bullish", [50, 70])
    rsi_zone = (
        "Bullish (50–70)"
        if rsi_lo <= rsi <= rsi_hi
        else "Overbought (>70)"
        if rsi > rsi_hi
        else "Weak (<50)"
    )

    ret_20d = ((last_c - closes[-21]) / closes[-21]) * 100.0 if len(closes) >= 21 and closes[-21] > 0 else 0.0
    rs_vs_nifty = "Positive" if ret_20d >= nifty_ret_20d else "Negative"

    high_52w = max(highs[-252:]) if highs else last_c
    dist_52w = ((high_52w - last_c) / high_52w) * 100.0 if high_52w > 0 else 100.0
    t5, t15 = cfg.get("proximity_52w_thresholds", [5, 15])
    prox_52w = (
        "Within 5%"
        if dist_52w <= t5
        else "5–15%"
        if dist_52w <= t15
        else ">15% away"
    )

    # Participation (Stage 4)
    avg_v20 = sum(vols[-20:]) / 20.0 if len(vols) >= 20 else (sum(vols) / max(1, len(vols)))
    rvol = (vols[-1] / avg_v20) if avg_v20 > 0 else 1.0
    rvol_high = float(cfg.get("rvol_thresholds", {}).get("high", 2.0))
    rvol_mid = float(cfg.get("rvol_thresholds", {}).get("mid", 1.5))
    rvol_bucket = (
        "≥2.0x"
        if rvol >= rvol_high
        else "1.5–2.0x"
        if rvol >= rvol_mid
        else "1.0–1.5x"
        if rvol >= 1.0
        else "<1.0x"
    )

    avg_v10 = sum(vols[-10:]) / 10.0 if len(vols) >= 10 else avg_v20
    avg_v50 = sum(vols[-50:]) / 50.0 if len(vols) >= 50 else avg_v20
    vol_trend = (
        "Rising"
        if avg_v10 > avg_v50 * 1.1
        else "Falling"
        if avg_v10 < avg_v50 * 0.9
        else "Flat"
    )

    turnover_cr = (avg_v20 * last_c) / 1e7
    turnover_bucket = (
        "≥₹10 Cr"
        if turnover_cr >= 10
        else "₹5–10 Cr"
        if turnover_cr >= 5
        else "₹1–5 Cr"
        if turnover_cr >= 1
        else "<₹1 Cr"
    )

    # Consolidation & volume dry-up check (15 bars, <=15% range)
    c_bars = int(cfg.get("consolidation_min_bars", 15))
    c_range_pct = float(cfg.get("consolidation_range_pct", 15))
    recent_h = max(highs[-c_bars:])
    recent_l = min(lows[-c_bars:])
    range_width = ((recent_h - recent_l) / recent_l) * 100.0 if recent_l > 0 else 99.0
    in_base = range_width <= c_range_pct
    vol_dry_up = "Present" if (in_base and avg_v10 < avg_v50 * 0.85) else "Absent"

    # Weighted score (Trend 30, RS 20, Participation 25, Breakout/Base 15, Momentum 10)
    w = cfg.get("weights", DEFAULT_CONFIG["weights"])
    trend_score = (1.0 if ema_alignment.startswith("Fully") else 0.55 if ema_alignment.startswith("Developing") else 0.1) * w.get("trend", 30)
    rs_score = (1.0 if rs_vs_nifty == "Positive" else 0.2) * w.get("rs", 20)
    part_score = (1.0 if rvol >= rvol_mid else 0.6 if rvol >= 1.0 else 0.25) * w.get("participation", 25)
    base_score = (1.0 if in_base or dist_52w <= t5 else 0.5 if dist_52w <= t15 else 0.2) * w.get("breakout", 15)
    mom_score = (1.0 if rsi_zone.startswith("Bullish") and adx >= adx_weak else 0.45) * w.get("momentum", 10)
    total_score = round(trend_score + rs_score + part_score + base_score + mom_score, 1)

    entry = NSE_STOCK_CATALOG.get(symbol)
    sector = (entry.sector.strip() if entry and entry.sector else "") or "Large Cap"
    company_name = entry.company_name if entry else symbol

    return {
        "symbol": symbol,
        "company_name": company_name,
        "sector": sector,
        "price": round(last_c, 2),
        "ret_20d_pct": round(ret_20d, 2),
        "ema_alignment": ema_alignment,
        "price_vs_ema": price_vs_ema,
        "ema_slope": ema_slope,
        "adx": adx,
        "adx_bucket": adx_bucket,
        "rsi": round(rsi, 1),
        "rsi_zone": rsi_zone,
        "rs_vs_nifty": rs_vs_nifty,
        "rs_vs_sector": "Positive" if ret_20d >= 0 else "Negative",
        "dist_52w_pct": round(dist_52w, 2),
        "prox_52w": prox_52w,
        "rvol": round(rvol, 2),
        "rvol_bucket": rvol_bucket,
        "vol_trend": vol_trend,
        "turnover_cr": round(turnover_cr, 2),
        "turnover_bucket": turnover_bucket,
        "vol_dry_up": vol_dry_up,
        "delivery_level": "Unavailable",
        "delivery_trend": "Unavailable",
        "delivery_value_ratio": "Unavailable",
        "score": total_score,
        "flags": ["delivery: unavailable", "catalyst: unknown"],
    }


def _resolve_universe_symbols(universe: str) -> list[str]:
    """Resolve symbol list using the shared sp1_screener universe loader."""
    try:
        from app.quant.sp1_screener import _load_universe_meta

        meta = _load_universe_meta()
        universes = meta.get("universes", {})
        syms = universes.get(universe) or universes.get("nifty500") or []
        if syms:
            return list(syms)
    except Exception as exc:
        logger.debug("sp1 universe load fallback: %s", exc)
    return list(FLOW_UNIVERSE_SYMBOLS)


def run_funner_scan(
    *,
    market_service: Any,
    filters: dict[str, Any] | None = None,
    mode: Literal["strict", "weighted"] = "strict",
    universe: str = "nifty500",
    up_to_stage: int = 5,
    max_results: int = 200,
) -> dict[str, Any]:
    """Execute the 5-stage Funnel Scan up to `up_to_stage` (capped at top `max_results`)."""
    cfg = load_funner_config()
    f = filters or {}
    target_stage = max(1, min(5, int(up_to_stage)))
    cap = max(1, min(200, int(max_results)))
    universe_symbols = _resolve_universe_symbols(universe)
    end_d = date.today()
    start_d = end_d - timedelta(days=390)

    # Nifty 50 baseline for Stage 1 Regime Gate & Mansfield RS proxy
    nifty_ret_20d = 0.0
    regime = "Neutral"
    try:
        nbars = market_service.get_historical_bars(
            symbol="^NSEI", exchange=Exchange.NSE, timeframe="1d", start_date=start_d, end_date=end_d, limit=260
        )
        if len(nbars) >= 50:
            nc = [float(b.close) for b in nbars]
            e20 = _ema(nc, 20)[-1]
            e50 = _ema(nc, 50)[-1]
            last_n = nc[-1]
            nifty_ret_20d = ((last_n - nc[-21]) / nc[-21]) * 100.0 if len(nc) >= 21 and nc[-21] > 0 else 0.0
            if last_n > e20 and e20 > e50:
                regime = "Bullish"
            elif last_n < e20 and e20 < e50:
                regime = "Bearish"
            else:
                regime = "Neutral"
    except Exception:
        pass

    s1_f = f.get("stage1", {})
    s2_f = f.get("stage2", {})
    s3_f = f.get("stage3", {})
    s4_f = f.get("stage4", {})

    vix_zone = "Moderate (15–25)"
    breadth = "Moderate (40–60%)"
    regime_action = "Allow Long" if regime != "Bearish" else "No New Positions"

    eliminations: list[dict[str, Any]] = []
    stage1_ok = (
        _match_filter(regime, s1_f.get("regime"))
        and _match_filter(vix_zone, s1_f.get("vix_zone"))
        and _match_filter(breadth, s1_f.get("breadth"))
        and _match_filter(regime_action, s1_f.get("action"))
    )

    if not stage1_ok:
        return {
            "status": "GATE_BLOCKED",
            "mode": mode,
            "as_of_date": end_d.isoformat(),
            "stage1_status": {
                "regime": regime,
                "vix_zone": vix_zone,
                "breadth": breadth,
                "action": regime_action,
                "nifty_ret_20d_pct": round(nifty_ret_20d, 2),
            },
            "funnel_counts": {
                "universe": len(universe_symbols),
                "stage1": 0,
                "stage2": 0,
                "stage3": 0,
                "stage4": 0,
                "stage5": 0,
            },
            "eliminations": [
                {
                    "stage": "Stage 1",
                    "filter": "Market Regime Gate",
                    "removed": len(universe_symbols),
                    "reason": f"Current regime '{regime}' did not match selected Stage 1 gate.",
                }
            ],
            "sectors": [],
            "candidates": [],
            "config": cfg,
        }

    # Fetch or reuse cached universe snapshots (30-min TTL + parallel ThreadPoolExecutor)
    cache_key = (universe, end_d.isoformat(), cap)
    now_ts = time.monotonic()
    cached_bundle: Optional[dict[str, Any]] = None
    with _SNAPSHOT_CACHE_LOCK:
        hit = _SNAPSHOT_CACHE.get(cache_key)
        if hit and hit[0] > now_ts:
            cached_bundle = hit[1]

    if cached_bundle is not None:
        snapshots = list(cached_bundle["snapshots"])
        excluded_history = int(cached_bundle["excluded_history"])
        excluded_liquidity = int(cached_bundle["excluded_liquidity"])
        nifty_ret_20d = float(cached_bundle["nifty_ret_20d"])
        regime = str(cached_bundle["regime"])
        cache_hit = True
    else:
        snapshots = []
        excluded_history = 0
        excluded_liquidity = 0
        min_turn = float(cfg.get("universe_min_turnover_cr", 5.0))
        batch_syms = universe_symbols[:cap]

        def _fetch_one(sym: str) -> tuple[str, Optional[dict[str, Any]]]:
            try:
                bars = market_service.get_historical_bars(
                    symbol=sym,
                    exchange=Exchange.NSE,
                    timeframe="1d",
                    start_date=start_d,
                    end_date=end_d,
                    limit=260,
                )
            except Exception:
                return ("error", None)
            snap = _compute_stock_snapshot(sym, bars, nifty_ret_20d, cfg)
            if snap is None:
                return ("history", None)
            if snap["turnover_cr"] < min_turn:
                return ("liquidity", None)
            return ("ok", snap)

        with ThreadPoolExecutor(max_workers=10) as pool:
            futures = [pool.submit(_fetch_one, sym) for sym in batch_syms]
            for fut in as_completed(futures):
                status_tag, snap = fut.result()
                if status_tag == "ok" and snap is not None:
                    snapshots.append(snap)
                elif status_tag == "liquidity":
                    excluded_liquidity += 1
                else:
                    excluded_history += 1

        if snapshots:
            with _SNAPSHOT_CACHE_LOCK:
                _SNAPSHOT_CACHE[cache_key] = (
                    now_ts + _SNAPSHOT_CACHE_TTL_SEC,
                    {
                        "snapshots": snapshots,
                        "excluded_history": excluded_history,
                        "excluded_liquidity": excluded_liquidity,
                        "nifty_ret_20d": nifty_ret_20d,
                        "regime": regime,
                    },
                )
        cache_hit = False

    min_turn = float(cfg.get("universe_min_turnover_cr", 5.0))
    if excluded_history > 0:
        eliminations.append({"stage": "Universe", "filter": "<100 bars / unavailable", "removed": excluded_history})
    if excluded_liquidity > 0:
        eliminations.append({"stage": "Universe", "filter": f"Turnover < ₹{min_turn} Cr", "removed": excluded_liquidity})

    # Stage 2: Sector Selection
    sec_groups: dict[str, list[dict[str, Any]]] = {}
    for s in snapshots:
        sec_groups.setdefault(s["sector"], []).append(s)

    qualifying_sectors: list[dict[str, Any]] = []
    sec_names_ok: set[str] = set()
    for sec_name, items in sec_groups.items():
        avg_ret = sum(x["ret_20d_pct"] for x in items) / max(1, len(items))
        rot_score = round(max(10.0, min(95.0, 50.0 + avg_ret * 3.0)), 1)
        t_cfg = cfg.get("sector_score_thresholds", DEFAULT_CONFIG["sector_score_thresholds"])
        rot_bucket = (
            "Strong In (≥65)"
            if rot_score >= t_cfg.get("strong_in", 65)
            else "In (50–65)"
            if rot_score >= t_cfg.get("in", 50)
            else "Neutral (35–50)"
            if rot_score >= t_cfg.get("neutral", 35)
            else "Out (<35)"
        )
        quadrant = (
            "Leading"
            if rot_score >= 60 and avg_ret >= nifty_ret_20d
            else "Improving"
            if rot_score < 60 and avg_ret >= nifty_ret_20d
            else "Weakening"
            if rot_score >= 60
            else "Lagging"
        )
        sec_rs = "Positive" if avg_ret >= nifty_ret_20d else "Negative"
        ok = (
            _match_filter(rot_bucket, s2_f.get("rotation_score"))
            and _match_filter(quadrant, s2_f.get("quadrant"))
            and _match_filter(sec_rs, s2_f.get("rs_vs_nifty"))
        )
        if ok:
            sec_names_ok.add(sec_name)
            qualifying_sectors.append(
                {
                    "sector": sec_name,
                    "rotation_score": rot_score,
                    "quadrant": quadrant,
                    "rs_vs_nifty": sec_rs,
                    "stock_count": len(items),
                }
            )

    stage2_pool = [s for s in snapshots if s["sector"] in sec_names_ok]
    if len(snapshots) - len(stage2_pool) > 0:
        eliminations.append(
            {"stage": "Stage 2", "filter": "Sector Selection", "removed": len(snapshots) - len(stage2_pool)}
        )

    # Stage 3: Trend & Technical Structure
    def _apply_stage_filters(pool: list[dict[str, Any]], rules: list[tuple[str, str, list[str] | None]], stage_name: str) -> list[dict[str, Any]]:
        cur = pool
        for label, field, selected in rules:
            if not selected or "Any" in selected or "All" in selected:
                continue
            nxt = [x for x in cur if _match_filter(str(x.get(field, "")), selected)]
            removed = len(cur) - len(nxt)
            if removed > 0:
                eliminations.append({"stage": stage_name, "filter": label, "removed": removed})
            cur = nxt
        return cur

    if mode == "strict":
        stage3_pool = _apply_stage_filters(
            stage2_pool,
            [
                ("EMA Alignment", "ema_alignment", s3_f.get("ema_alignment")),
                ("Price vs EMA", "price_vs_ema", s3_f.get("price_vs_ema")),
                ("EMA Slope", "ema_slope", s3_f.get("ema_slope")),
                ("ADX(14)", "adx_bucket", s3_f.get("adx")),
                ("RSI(14) Zone", "rsi_zone", s3_f.get("rsi_zone")),
                ("RS vs Nifty", "rs_vs_nifty", s3_f.get("rs_vs_nifty")),
                ("RS vs Sector", "rs_vs_sector", s3_f.get("rs_vs_sector")),
                ("52W Proximity", "prox_52w", s3_f.get("prox_52w")),
            ],
            "Stage 3",
        )
        stage4_pool = _apply_stage_filters(
            stage3_pool,
            [
                ("RVOL (20D)", "rvol_bucket", s4_f.get("rvol")),
                ("Volume Trend", "vol_trend", s4_f.get("vol_trend")),
                ("Turnover (20D)", "turnover_bucket", s4_f.get("turnover")),
                ("Volume Dry-Up", "vol_dry_up", s4_f.get("vol_dry_up")),
            ],
            "Stage 4",
        )
    else:
        stage3_pool = stage2_pool
        stage4_pool = sorted(stage2_pool, key=lambda x: x["score"], reverse=True)

    if target_stage == 1:
        active_pool = sorted(snapshots, key=lambda x: x["score"], reverse=True)
    elif target_stage == 2:
        active_pool = sorted(stage2_pool, key=lambda x: x["score"], reverse=True)
    elif target_stage == 3:
        active_pool = sorted(stage3_pool, key=lambda x: x["score"], reverse=True)
    elif target_stage == 4:
        active_pool = sorted(stage4_pool, key=lambda x: x["score"], reverse=True)
    else:
        active_pool = sorted(stage4_pool, key=lambda x: x["score"], reverse=True)

    total_before_cap = len(active_pool)
    capped_pool = active_pool[:cap]
    stage5_pool = capped_pool

    return {
        "status": "OK",
        "mode": mode,
        "universe": universe,
        "cache_hit": cache_hit,
        "up_to_stage": target_stage,
        "max_results": cap,
        "total_before_cap": total_before_cap,
        "as_of_date": end_d.isoformat(),
        "stage1_status": {
            "regime": regime,
            "vix_zone": vix_zone,
            "breadth": breadth,
            "action": regime_action,
            "nifty_ret_20d_pct": round(nifty_ret_20d, 2),
        },
        "funnel_counts": {
            "universe": len(universe_symbols),
            "stage1": min(len(snapshots), cap),
            "stage2": min(len(stage2_pool), cap) if target_stage >= 2 else 0,
            "stage3": min(len(stage3_pool), cap) if target_stage >= 3 else 0,
            "stage4": min(len(stage4_pool), cap) if target_stage >= 4 else 0,
            "stage5": min(len(stage4_pool), cap) if target_stage >= 5 else 0,
        },
        "eliminations": eliminations,
        "sectors": sorted(qualifying_sectors, key=lambda x: x["rotation_score"], reverse=True),
        "candidates": stage5_pool,
        "config": cfg,
    }
