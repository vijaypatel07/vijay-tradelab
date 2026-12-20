"""Market regime veto: Nifty above its long DMA and universe breadth >= minimum."""

from __future__ import annotations

import math
from datetime import date
from typing import Sequence

import pandas as pd

from .config import SignalConfig
from .indicators import sma
from .models import RegimeState


def _scalar(series: pd.Series, as_of: pd.Timestamp) -> float | None:
    if as_of not in series.index:
        return None
    value = series.loc[as_of]
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def evaluate_regime(
    nifty_close: pd.Series,
    as_of: date | pd.Timestamp,
    config: SignalConfig,
    *,
    breadth_pct: float | None,
    breadth_coverage_pct: float | None,
    breadth_available: bool,
    nifty_sma_series: pd.Series | None = None,
    extra_flags: Sequence[str] = (),
) -> RegimeState:
    """Evaluate the new-BUY regime gate for one completed session."""
    ts = pd.Timestamp(as_of)
    series = nifty_close.astype(float).sort_index()
    series = series[series.index <= ts]
    flags: list[str] = list(extra_flags)
    cfg = config.regime

    close = _scalar(series, ts)
    sma_series = (
        nifty_sma_series.astype(float).reindex(series.index)
        if nifty_sma_series is not None
        else sma(series, cfg.nifty_ma_length)
    )
    sma_value = _scalar(sma_series, ts)

    nifty_above: bool | None = None
    if close is not None and sma_value is not None:
        nifty_above = close > sma_value
        if not nifty_above:
            flags.append("regime_nifty_below_ma")
    else:
        flags.append("nifty_data_insufficient")

    breadth_ok = bool(breadth_available) and breadth_pct is not None and math.isfinite(breadth_pct)
    breadth_below = False
    if breadth_ok and breadth_pct is not None:
        breadth_below = breadth_pct < cfg.min_breadth_pct
        if breadth_below:
            flags.append("regime_breadth_below_min")
    elif not breadth_ok:
        flags.append("breadth_unavailable")

    if nifty_above is None:
        allow = False
    elif breadth_ok:
        allow = bool(nifty_above and not breadth_below)
    else:
        # Fallback allowed by spec: Nifty rule only when breadth is missing; flagged.
        allow = bool(nifty_above)

    nifty_txt = (
        f"Nifty {close:,.2f} {'>' if nifty_above else '<='} {cfg.nifty_ma_length}-DMA {sma_value:,.2f}"
        if (close is not None and sma_value is not None)
        else "Nifty data insufficient"
    )
    if breadth_ok and breadth_pct is not None:
        breadth_txt = (
            f"breadth {breadth_pct:.1f}% {'>=' if not breadth_below else '<'} "
            f"{cfg.min_breadth_pct:.1f}% (coverage {breadth_coverage_pct:.0f}%)"
            if breadth_coverage_pct is not None
            else f"breadth {breadth_pct:.1f}% vs {cfg.min_breadth_pct:.1f}%"
        )
    else:
        breadth_txt = "breadth unavailable (Nifty rule only)"
    explanation = f"{nifty_txt}; {breadth_txt} → new BUY {'allowed' if allow else 'blocked'}."

    deduped = tuple(dict.fromkeys(flags))
    return RegimeState(
        as_of=ts.date(),
        allow_new_buy=allow,
        nifty_close=close,
        nifty_sma=sma_value,
        nifty_ma_length=cfg.nifty_ma_length,
        nifty_above_sma=nifty_above,
        breadth_pct=float(breadth_pct) if breadth_ok and breadth_pct is not None else None,
        breadth_min_pct=cfg.min_breadth_pct,
        breadth_available=breadth_ok,
        breadth_coverage_pct=float(breadth_coverage_pct) if breadth_coverage_pct is not None else None,
        breadth_ma_length=cfg.breadth_ma_length,
        flags=deduped,
        explanation=explanation,
    )
