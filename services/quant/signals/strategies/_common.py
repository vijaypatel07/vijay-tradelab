"""Shared helpers for the Swing and Positional strategies."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Optional, Sequence

import numpy as np

from ..calendar import ExchangeCalendar
from ..config import SignalConfig
from ..models import ChecklistItem, EvaluationContext, RegimeState
from ..prepared import PreparedSymbol


def finite(value: float | None) -> bool:
    return value is not None and isinstance(value, (int, float, np.floating)) and math.isfinite(float(value))


def fnum(value: Optional[float], digits: int = 2) -> str:
    return f"{float(value):,.{digits}f}" if finite(value) else "n/a"


def pct(value: Optional[float], digits: int = 1) -> str:
    return f"{float(value):.{digits}f}%" if finite(value) else "n/a"


def make_item(
    key: str,
    category: str,
    label: str,
    passed: bool,
    detail: str,
    *,
    mandatory: bool = True,
    weight: float = 1.0,
) -> ChecklistItem:
    return ChecklistItem(
        key=key,
        category=category,
        label=label,
        passed=bool(passed),
        detail=detail,
        mandatory=bool(mandatory),
        weight=float(weight),
    )


def dedupe_flags(flags: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(flag for flag in flags if flag))


def universe_flags(context: EvaluationContext) -> list[str]:
    """Flags implied by the universe membership/status on the context."""
    flags: list[str] = []
    if context.bse_only:
        flags.append("bse_only_data")
    status = str(context.universe_status or "").lower()
    mapping = {
        "outside": "outside_universe",
        "unavailable": "universe_missing",
        "missing": "universe_missing",
        "stale": "precompute_stale",
        "rank_missing": "universe_rank_missing",
    }
    if status in mapping:
        flags.append(mapping[status])
    return flags


def numeric_volume_ratio(prep: PreparedSymbol) -> np.ndarray:
    """Vectorized volume ratio (signal volume / prior N-day average); NaN if invalid."""
    d = prep.d
    avg = d.vol_avg_prior
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = d.volume / avg
    ok = np.isfinite(avg) & (avg > 0) & np.isfinite(d.volume)
    return np.where(ok, ratio, np.nan).astype(float)


def nearest_resistance(
    prep: PreparedSymbol,
    pos: int,
    entry: float,
    config: SignalConfig,
) -> Optional[float]:
    """Nearest confirmed pivot high above entry, or None at/above the 52w high."""
    d = prep.d
    tp = config.trade_plan
    high_52 = float(d.high_lookback[pos]) if pos < len(d.high_lookback) else float("nan")
    if not finite(entry) or not finite(high_52):
        return None
    if entry >= high_52:
        return None
    right = int(tp.pivot_right)
    start = max(0, pos - int(tp.pivot_lookback) + 1)
    end = pos - right
    if end < start:
        return None
    best: Optional[float] = None
    for i in range(start, end + 1):
        if d.pivot_high[i] and finite(d.high[i]) and float(d.high[i]) > entry:
            candidate = float(d.high[i])
            if best is None or candidate < best:
                best = candidate
    return best


def volume_ratio(prep: PreparedSymbol, pos: int) -> float:
    d = prep.d
    avg = float(d.vol_avg_prior[pos])
    vol = float(d.volume[pos])
    if not (finite(avg) and avg > 0 and finite(vol)):
        return float("nan")
    return vol / avg


def proximity_test(
    prep: PreparedSymbol,
    pos: int,
    lookback: int,
    band_atr: float,
    config: SignalConfig,
) -> tuple[bool, float, str, Optional[float]]:
    """Lowest low of the last N sessions within ``band_atr`` ATR of EMA fast/slow."""
    d = prep.d
    if pos - lookback + 1 < 0:
        return False, float("nan"), "insufficient history for pullback window", None
    low_window = d.low[pos - lookback + 1 : pos + 1]
    atr = float(d.atr[pos])
    fast = float(d.ema_fast[pos])
    slow = float(d.ema_slow[pos])
    if not (finite(atr) and atr > 0 and finite(fast) and finite(slow)):
        return False, float("nan"), "ATR/EMA unavailable", None
    low_value = float(np.min(low_window))
    d_fast = abs(low_value - fast)
    d_slow = abs(low_value - slow)
    ema_used = fast if d_fast <= d_slow else slow
    distance = min(d_fast, d_slow)
    limit = float(band_atr) * atr
    passed = distance <= limit
    detail = (
        f"{lookback}-session low {fnum(low_value)} vs EMA{config.swing.fast_ema_length if prep.mode == 'swing' else config.positional.fast_ema_length} "
        f"{fnum(fast)} / EMA{config.swing.slow_ema_length if prep.mode == 'swing' else config.positional.slow_ema_length} "
        f"{fnum(slow)}; nearest {fnum(distance)} vs band {fnum(limit)} ({band_atr:g} ATR)"
    )
    return passed, distance, detail, ema_used


@dataclass(frozen=True)
class ResultsAssessment:
    enabled: bool
    known: bool
    blocked: bool
    score: float
    detail: str
    item: Optional[ChecklistItem]


def assess_results(
    context: EvaluationContext,
    as_of: date,
    calendar: ExchangeCalendar,
    *,
    enabled: bool,
    blackout_days: int,
    config: SignalConfig,
) -> ResultsAssessment:
    earnings = context.earnings
    if not enabled:
        return ResultsAssessment(
            enabled=False,
            known=earnings.known,
            blocked=False,
            score=1.0,
            detail="Results blackout is disabled for this mode.",
            item=None,
        )
    weight = float(config.confidence.results_weight)
    if not earnings.known:
        return ResultsAssessment(
            enabled=True,
            known=False,
            blocked=False,
            score=0.0,
            detail="Results calendar unknown; the blackout rule is flagged and not enforced.",
            item=None,
        )

    max_calendar_gap = int(blackout_days) * 2 + 10
    nearest: tuple[int, date] | None = None
    for event_date in earnings.dates:
        gap = abs((event_date - as_of).days)
        if gap > max_calendar_gap:
            continue
        dist = calendar.sessions_distance(as_of, event_date)
        if nearest is None or dist < nearest[0]:
            nearest = (dist, event_date)
        if dist <= int(blackout_days):
            detail = (
                f"Known result date {event_date.isoformat()} is {dist} session(s) away "
                f"(blackout ±{blackout_days})."
            )
            return ResultsAssessment(
                enabled=True,
                known=True,
                blocked=True,
                score=0.0,
                detail=detail,
                item=make_item(
                    "results_blackout",
                    "results",
                    "No entry within results blackout window",
                    False,
                    detail,
                    mandatory=True,
                    weight=weight,
                ),
            )
    if nearest is not None:
        detail = (
            f"No known result within ±{blackout_days} sessions "
            f"(nearest {nearest[1].isoformat()}, {nearest[0]} sessions away)."
        )
    else:
        detail = f"No known result within ±{blackout_days} sessions."
    return ResultsAssessment(
        enabled=True,
        known=True,
        blocked=False,
        score=1.0,
        detail=detail,
        item=make_item(
            "results_blackout",
            "results",
            "No entry within results blackout window",
            True,
            detail,
            mandatory=True,
            weight=weight,
        ),
    )


def build_data_checks(
    context: EvaluationContext,
    regime: RegimeState,
    flags: Sequence[str],
    *,
    universe_rank_ok: bool,
    config: SignalConfig,
) -> list[ChecklistItem]:
    c = config.confidence
    return [
        make_item(
            "data_universe_known",
            "data",
            "Universe percentile available",
            universe_rank_ok,
            "Fresh Nifty-500 rank used for strength."
            if universe_rank_ok
            else "Rank unavailable; Nifty-relative fallback used and flagged.",
            mandatory=False,
            weight=c.data_universe_weight,
        ),
        make_item(
            "data_breadth_known",
            "data",
            "Breadth data available",
            bool(regime.breadth_available),
            (
                f"Breadth {pct(regime.breadth_pct)} (coverage {pct(regime.breadth_coverage_pct, 0)})."
                if regime.breadth_available
                else "Breadth unavailable; Nifty-only regime rule used and flagged."
            ),
            mandatory=False,
            weight=c.data_breadth_weight,
        ),
        make_item(
            "data_calendar_complete",
            "data",
            "Holiday calendar complete",
            "holiday_calendar_partial" not in flags,
            "Exchange holiday calendar covers the session."
            if "holiday_calendar_partial" not in flags
            else "Holiday calendar year missing; weekday fallback used and flagged.",
            mandatory=False,
            weight=c.data_calendar_weight,
        ),
        make_item(
            "data_results_known",
            "data",
            "Results calendar known",
            bool(context.earnings.known),
            f"Results calendar available ({context.earnings.source})."
            if context.earnings.known
            else "Results calendar unavailable; flagged unknown.",
            mandatory=False,
            weight=c.data_results_weight,
        ),
    ]


def downgrade_regime_fallback(as_of: date, config: SignalConfig) -> RegimeState:
    cfg = config.regime
    return RegimeState(
        as_of=as_of,
        allow_new_buy=False,
        nifty_close=None,
        nifty_sma=None,
        nifty_ma_length=cfg.nifty_ma_length,
        nifty_above_sma=None,
        breadth_pct=None,
        breadth_min_pct=cfg.min_breadth_pct,
        breadth_available=False,
        breadth_coverage_pct=None,
        breadth_ma_length=cfg.breadth_ma_length,
        flags=("nifty_data_insufficient", "breadth_unavailable"),
        explanation="Regime data unavailable; new BUY blocked.",
    )


def short_summary(prefix: str, reasons: Sequence[str], limit: int = 320) -> str:
    text = f"{prefix} — " + "; ".join(r for r in reasons if r)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
