"""Simulated market depth anchored to verified market quotes."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from app.schemas.market import DepthLevel, MarketDepthResponse, QuoteSnapshot

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")


def _q2(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal | float) -> Decimal:
    return Decimal(str(value)).quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def build_simulated_market_depth(quote: QuoteSnapshot) -> MarketDepthResponse:
    """Construct transparent 5-level Bid/Ask depth anchored to verified LTP."""
    ltp = float(quote.last_price)
    tick = 0.05 if ltp < 5000 else 0.5
    half_spread = max(tick, round((ltp * 0.00025) / tick) * tick)
    best_bid = max(tick, round((ltp - half_spread * 0.5) / tick) * tick)
    best_ask = round((best_bid + half_spread) / tick) * tick
    spread = max(tick, round(best_ask - best_bid, 4))
    spread_pct = (spread / ltp) * 100.0 if ltp > 0 else 0.0

    base_vol = max(500, int((quote.volume or 100_000) * 0.0008))
    bids: list[DepthLevel] = []
    asks: list[DepthLevel] = []
    total_bid_qty = 0
    total_ask_qty = 0

    for level in range(5):
        step_offset = tick * (level * (1 if ltp < 500 else 2))
        bid_price = _q2(max(tick, best_bid - step_offset))
        ask_price = _q2(best_ask + step_offset)
        bid_qty = max(
            10,
            int(base_vol * (1.0 + 0.35 * level) * (1.05 if level % 2 == 0 else 0.85)),
        )
        ask_qty = max(
            10,
            int(base_vol * (0.95 + 0.32 * level) * (0.92 if level % 2 == 0 else 1.1)),
        )
        total_bid_qty += bid_qty
        total_ask_qty += ask_qty
        bids.append(DepthLevel(price=bid_price, quantity=bid_qty, orders=2 + level * 3))
        asks.append(DepthLevel(price=ask_price, quantity=ask_qty, orders=2 + level * 2))

    ref_close = float(quote.prev_close or quote.last_price)
    upper_circuit = _q2(round((ref_close * 1.20) / tick) * tick)
    lower_circuit = _q2(max(tick, round((ref_close * 0.80) / tick) * tick))

    return MarketDepthResponse(
        symbol=quote.symbol,
        exchange=quote.exchange,
        last_price=quote.last_price,
        best_bid=_q2(best_bid),
        best_ask=_q2(best_ask),
        spread=_q2(spread),
        spread_pct=_q4(spread_pct),
        total_bid_qty=total_bid_qty,
        total_ask_qty=total_ask_qty,
        upper_circuit=upper_circuit,
        lower_circuit=lower_circuit,
        bids=bids,
        asks=asks,
        source=quote.source,
        freshness_tier=quote.freshness_tier,
        quote_ts=quote.quote_ts,
    )
