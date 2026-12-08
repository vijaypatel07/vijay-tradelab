"""Multi-symbol NSE technical market scanner over verified OHLCV + quote snapshots."""

from __future__ import annotations

from decimal import Decimal
from typing import Optional

from app.quant.indicators import compute_indicators, compute_relative_volume
from app.schemas.market import (
    CandleBar,
    IndicatorPoint,
    QuoteSnapshot,
    ScannerHit,
    ScannerRequest,
)

ZERO = Decimal("0")


def _classify_macd_state(
    prev_point: Optional[IndicatorPoint],
    latest_point: Optional[IndicatorPoint],
) -> tuple[str, bool]:
    """Return `(macd_signal_state, is_bullish)` from latest and prior indicator points."""
    if (
        latest_point is None
        or latest_point.macd is None
        or latest_point.macd_signal is None
    ):
        return "INSUFFICIENT_DATA", False

    if (
        prev_point is not None
        and prev_point.macd is not None
        and prev_point.macd_signal is not None
    ):
        if prev_point.macd <= prev_point.macd_signal and latest_point.macd > latest_point.macd_signal:
            return "BULLISH_CROSS", True
        if prev_point.macd >= prev_point.macd_signal and latest_point.macd < latest_point.macd_signal:
            return "BEARISH_CROSS", False

    hist_positive = (
        latest_point.macd_hist is not None and latest_point.macd_hist > ZERO
    )
    if latest_point.macd > latest_point.macd_signal or hist_positive:
        return "BULLISH", True
    return "BEARISH", False


def _classify_trend(
    last_price: Decimal,
    latest_point: Optional[IndicatorPoint],
) -> str:
    """Return a clean human trend label from price vs EMA20 and EMA50."""
    if latest_point is None or latest_point.ema20 is None:
        return "NEUTRAL"

    if latest_point.ema50 is not None:
        if last_price > latest_point.ema20 and latest_point.ema20 > latest_point.ema50:
            return "UPTREND"
        if last_price < latest_point.ema20 and latest_point.ema20 < latest_point.ema50:
            return "DOWNTREND"
        return "SIDEWAYS"

    return "ABOVE_EMA20" if last_price > latest_point.ema20 else "BELOW_EMA20"


def scan_universe(
    request: ScannerRequest,
    bars_by_symbol: dict[str, tuple[QuoteSnapshot, list[CandleBar]]],
) -> list[ScannerHit]:
    """Scan NSE universe symbols against RSI, EMA20, relative volume, and MACD filters."""
    normalized_map = {
        sym.strip().upper(): payload for sym, payload in bars_by_symbol.items()
    }
    target_symbols = (
        [sym.strip().upper() for sym in request.symbols if sym.strip()]
        if request.symbols
        else sorted(normalized_map.keys())
    )

    hits: list[ScannerHit] = []
    seen: set[str] = set()

    for sym in target_symbols:
        if sym in seen or sym not in normalized_map:
            continue
        seen.add(sym)

        quote, raw_bars = normalized_map[sym]
        ordered_bars = sorted(raw_bars, key=lambda bar: bar.ts)

        points = compute_indicators(ordered_bars)
        rel_vols = compute_relative_volume(ordered_bars, period=20)

        latest_point = points[-1] if points else None
        prev_point = points[-2] if len(points) >= 2 else None
        latest_rel_vol = rel_vols[-1] if rel_vols else None

        rsi14 = latest_point.rsi14 if latest_point is not None else None
        ema20 = latest_point.ema20 if latest_point is not None else None
        ema50 = latest_point.ema50 if latest_point is not None else None

        if request.rsi_below is not None:
            if rsi14 is None or rsi14 > request.rsi_below:
                continue

        if request.rsi_above is not None:
            if rsi14 is None or rsi14 < request.rsi_above:
                continue

        if request.above_ema20 is not None:
            if ema20 is None:
                continue
            if request.above_ema20 and quote.last_price <= ema20:
                continue
            if not request.above_ema20 and quote.last_price >= ema20:
                continue

        if request.min_rel_volume is not None:
            if latest_rel_vol is None or latest_rel_vol < request.min_rel_volume:
                continue

        macd_state, is_macd_bullish = _classify_macd_state(prev_point, latest_point)
        if request.macd_bullish_only and not is_macd_bullish:
            continue

        trend_label = _classify_trend(quote.last_price, latest_point)

        hits.append(
            ScannerHit(
                symbol=quote.symbol,
                exchange=quote.exchange,
                company_name=quote.company_name,
                sector=quote.sector,
                last_price=quote.last_price,
                change_pct=quote.change_pct,
                rsi14=rsi14,
                ema20=ema20,
                ema50=ema50,
                rel_volume=latest_rel_vol,
                macd_signal_state=macd_state,
                trend_label=trend_label,
                source=quote.source,
                freshness_tier=quote.freshness_tier,
                as_of=quote.quote_ts,
            )
        )

    hits.sort(
        key=lambda item: (
            -(item.rel_volume if item.rel_volume is not None else Decimal("-1")),
            -item.change_pct,
            item.symbol,
        )
    )
    return hits
