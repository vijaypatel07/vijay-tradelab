"""Simulated F&O Option Chain, Black-Scholes Greeks, Multi-Leg Payoff & L2 Depth."""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional, Sequence

from app.market_data.providers import IST
from app.schemas.common import Exchange
from app.schemas.derivatives import (
    OptionChainResponse,
    OptionChainStrikeRow,
    OptionPayoffRequest,
    OptionPayoffResponse,
    OptionSideContract,
    PayoffCurvePoint,
)
from app.schemas.market import CandleBar, DepthLevel, MarketDepthResponse, QuoteSnapshot

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
ZERO = Decimal("0.00")

LOT_SIZES: dict[str, int] = {
    "^NSEI": 75,
    "NIFTY": 75,
    "^NSEBANK": 30,
    "BANKNIFTY": 30,
    "^CNXIT": 25,
    "NIFTY_FIN_SERVICE": 65,
    "^BSESN": 20,
    "RELIANCE": 500,
    "TCS": 175,
    "INFY": 400,
    "HDFCBANK": 550,
    "ICICIBANK": 700,
    "SBIN": 750,
    "BHARTIARTL": 475,
    "ITC": 1600,
    "LT": 150,
    "AXISBANK": 625,
    "BAJFINANCE": 125,
    "TATAMOTORS": 550,
    "SUNPHARMA": 350,
    "MARUTI": 50,
    "HAL": 150,
    "BEL": 2850,
    "TRENT": 100,
}


def _q2(val: Decimal | float) -> Decimal:
    return Decimal(str(val)).quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(val: Decimal | float) -> Decimal:
    return Decimal(str(val)).quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def bs_price_and_greeks(
    *,
    spot: float,
    strike: float,
    t_years: float,
    rate: float,
    iv: float,
    option_type: str,
) -> tuple[float, float, float, float, float]:
    """Return `(price, delta, gamma, theta_per_day, vega_per_1pct_iv)` using Black-Scholes."""
    is_call = option_type.upper() in ("CE", "CALL")
    intrinsic = max(0.0, spot - strike) if is_call else max(0.0, strike - spot)
    if t_years <= 1e-6 or iv <= 1e-6 or spot <= 0.0 or strike <= 0.0:
        delta = (1.0 if spot > strike else 0.0) if is_call else (-1.0 if strike > spot else 0.0)
        return max(0.05, intrinsic), delta, 0.0, 0.0, 0.0

    sqrt_t = math.sqrt(t_years)
    vol_sqrt_t = iv * sqrt_t
    d1 = (math.log(spot / strike) + (rate + 0.5 * iv * iv) * t_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t

    disc = math.exp(-rate * t_years)
    pdf_d1 = _norm_pdf(d1)

    if is_call:
        price = spot * _norm_cdf(d1) - strike * disc * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta_annual = (
            -(spot * pdf_d1 * iv) / (2.0 * sqrt_t)
            - rate * strike * disc * _norm_cdf(d2)
        )
    else:
        price = strike * disc * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1.0
        theta_annual = (
            -(spot * pdf_d1 * iv) / (2.0 * sqrt_t)
            + rate * strike * disc * _norm_cdf(-d2)
        )

    gamma = pdf_d1 / (spot * vol_sqrt_t)
    vega_per_pct = (spot * pdf_d1 * sqrt_t) / 100.0
    theta_per_day = theta_annual / 365.0
    return max(0.05, price), delta, gamma, theta_per_day, vega_per_pct


def estimate_annualized_iv(bars: Sequence[CandleBar], default_pct: float = 16.5) -> float:
    """Estimate annualized close-to-close historical volatility from verified OHLCV bars."""
    if len(bars) < 10:
        return default_pct
    log_rets: list[float] = []
    for i in range(1, len(bars)):
        prev_c = float(bars[i - 1].close)
        curr_c = float(bars[i].close)
        if prev_c > 0 and curr_c > 0:
            log_rets.append(math.log(curr_c / prev_c))
    if len(log_rets) < 5:
        return default_pct
    mean_r = sum(log_rets) / len(log_rets)
    var = sum((r - mean_r) ** 2 for r in log_rets) / (len(log_rets) - 1)
    hv_pct = math.sqrt(max(0.0, var)) * math.sqrt(252.0) * 100.0
    # Anchor IV slightly above HV with sensible bounds [10%, 65%]
    return round(min(65.0, max(10.0, hv_pct * 1.08)), 2)


def upcoming_nse_expiries(today_d: Optional[date] = None) -> list[date]:
    """Return next 4 upcoming Thursday NSE derivative expiry dates."""
    base = today_d or datetime.now(IST).date()
    expiries: list[date] = []
    days_ahead = (3 - base.weekday()) % 7  # 3 = Thursday
    first_thu = base + timedelta(days=days_ahead)
    for w in range(4):
        expiries.append(first_thu + timedelta(weeks=w))
    return expiries


def _strike_step(symbol: str, spot: float) -> float:
    sym = symbol.upper()
    if sym in ("^NSEI", "NIFTY"):
        return 50.0
    if sym in ("^NSEBANK", "BANKNIFTY", "^BSESN"):
        return 100.0
    if spot >= 5000:
        return 100.0
    if spot >= 2000:
        return 50.0
    if spot >= 800:
        return 20.0
    if spot >= 250:
        return 10.0
    return 5.0


def build_option_chain(
    *,
    quote: QuoteSnapshot,
    bars: Sequence[CandleBar],
    expiry: Optional[date] = None,
    strikes_each_side: int = 8,
    risk_free_rate: float = 0.0675,
) -> OptionChainResponse:
    """Build Black-Scholes option chain anchored strictly to verified spot price."""
    spot = float(quote.last_price)
    today_d = datetime.now(IST).date()
    expiries = upcoming_nse_expiries(today_d)
    selected_exp = expiry if (expiry is not None and expiry >= today_d) else expiries[0]
    dte = max(1, (selected_exp - today_d).days)
    t_years = dte / 365.0

    step = _strike_step(quote.symbol, spot)
    atm_strike = round(spot / step) * step
    base_iv_pct = estimate_annualized_iv(bars)
    lot_size = LOT_SIZES.get(quote.symbol.upper(), max(25, int(round(500000.0 / max(1.0, spot) / 25.0) * 25)))

    rows: list[OptionChainStrikeRow] = []
    total_call_oi = 0
    total_put_oi = 0
    strike_oi_list: list[tuple[float, int, int]] = []

    for idx in range(-strikes_each_side, strikes_each_side + 1):
        strike = max(step, atm_strike + idx * step)
        moneyness = abs(strike - spot) / max(1.0, spot)
        # Volatility smile: slightly higher IV on wings (put skew stronger in Indian indices)
        put_skew = 1.4 if strike < spot else 0.0
        local_iv_pct = min(85.0, base_iv_pct + moneyness * 45.0 + put_skew)
        local_iv = local_iv_pct / 100.0

        c_px, c_delta, c_gamma, c_theta, c_vega = bs_price_and_greeks(
            spot=spot, strike=strike, t_years=t_years, rate=risk_free_rate, iv=local_iv, option_type="CE"
        )
        p_px, p_delta, p_gamma, p_theta, p_vega = bs_price_and_greeks(
            spot=spot, strike=strike, t_years=t_years, rate=risk_free_rate, iv=local_iv, option_type="PE"
        )

        # Deterministic synthetic OI distribution peaking at round ATM/OTM wings
        round_bonus = 1.4 if (int(strike) % int(step * 2) == 0) else 1.0
        wing_decay = math.exp(-((strike - atm_strike) / max(1.0, step * 4.5)) ** 2)
        c_oi = int(max(1500, 180000 * wing_decay * round_bonus * (1.15 if strike >= atm_strike else 0.65)))
        p_oi = int(max(1500, 175000 * wing_decay * round_bonus * (1.18 if strike <= atm_strike else 0.62)))
        c_chg = int((c_oi * 0.08) * (1 if strike >= atm_strike else -0.4))
        p_chg = int((p_oi * 0.09) * (1 if strike <= atm_strike else -0.35))
        c_vol = int(c_oi * (1.6 if abs(idx) <= 2 else 0.7))
        p_vol = int(p_oi * (1.5 if abs(idx) <= 2 else 0.65))

        total_call_oi += c_oi
        total_put_oi += p_oi
        strike_oi_list.append((strike, c_oi, p_oi))

        c_intr = max(0.0, spot - strike)
        p_intr = max(0.0, strike - spot)

        rows.append(
            OptionChainStrikeRow(
                strike=_q2(strike),
                is_atm=(idx == 0),
                call=OptionSideContract(
                    ltp=_q2(c_px),
                    iv_pct=_q2(local_iv_pct),
                    delta=_q4(c_delta),
                    gamma=_q4(c_gamma),
                    theta=_q2(c_theta),
                    vega=_q2(c_vega),
                    oi=c_oi,
                    change_in_oi=c_chg,
                    volume=c_vol,
                    intrinsic_value=_q2(c_intr),
                    time_value=_q2(max(0.0, c_px - c_intr)),
                ),
                put=OptionSideContract(
                    ltp=_q2(p_px),
                    iv_pct=_q2(local_iv_pct),
                    delta=_q4(p_delta),
                    gamma=_q4(p_gamma),
                    theta=_q2(p_theta),
                    vega=_q2(p_vega),
                    oi=p_oi,
                    change_in_oi=p_chg,
                    volume=p_vol,
                    intrinsic_value=_q2(p_intr),
                    time_value=_q2(max(0.0, p_px - p_intr)),
                ),
            )
        )

    # Max Pain: strike minimizing total option buyers' intrinsic payout at expiry
    best_pain_strike = atm_strike
    min_pain = float("inf")
    for cand_s, _, _ in strike_oi_list:
        pain = 0.0
        for s_val, coi, poi in strike_oi_list:
            pain += max(0.0, cand_s - s_val) * coi + max(0.0, s_val - cand_s) * poi
        if pain < min_pain:
            min_pain = pain
            best_pain_strike = cand_s

    pcr_oi = _q2(total_put_oi / max(1, total_call_oi))
    return OptionChainResponse(
        symbol=quote.symbol,
        exchange=quote.exchange,
        spot_price=quote.last_price,
        spot_source=quote.source,
        spot_freshness=quote.freshness_tier,
        lot_size=lot_size,
        step_size=_q2(step),
        base_iv_pct=_q2(base_iv_pct),
        pcr_oi=pcr_oi,
        max_pain_strike=_q2(best_pain_strike),
        selected_expiry=selected_exp,
        expiry_dates=expiries,
        days_to_expiry=dte,
        rows=rows,
        generated_at=datetime.now(timezone.utc),
    )


def compute_strategy_payoff(req: OptionPayoffRequest) -> OptionPayoffResponse:
    """Evaluate multi-leg F&O payoff diagram, breakevens, margin, and net Greeks."""
    spot = float(req.spot_price)
    t_years = max(0, req.days_to_expiry) / 365.0
    rate = 0.0675
    lot_sz = req.lot_size

    resolved_legs: list[tuple[str, str, float, int, float, float]] = []
    net_premium_inr = 0.0
    net_delta = 0.0
    net_gamma = 0.0
    net_theta = 0.0
    net_vega = 0.0
    short_margin_est = 0.0
    buy_debit_est = 0.0

    for leg in req.legs:
        qty = leg.lots * lot_sz
        sign = 1.0 if leg.side == "BUY" else -1.0
        strike = float(leg.strike)
        iv = float(leg.iv_pct or 18.0) / 100.0
        if leg.instrument_type == "FUT":
            entry_px = float(leg.premium if leg.premium is not None else spot)
            net_delta += sign * qty
            short_margin_est += abs(qty) * spot * 0.16
        else:
            bs_px, delta, gamma, theta, vega = bs_price_and_greeks(
                spot=spot,
                strike=strike,
                t_years=max(t_years, 1 / 365.0),
                rate=rate,
                iv=iv,
                option_type=leg.instrument_type,
            )
            entry_px = float(leg.premium if leg.premium is not None else round(bs_px, 2))
            net_premium_inr += (-sign) * entry_px * qty
            net_delta += sign * delta * qty
            net_gamma += sign * gamma * qty
            net_theta += sign * theta * qty
            net_vega += sign * vega * qty
            if leg.side == "SELL":
                short_margin_est += qty * spot * 0.14
            else:
                buy_debit_est += entry_px * qty
        resolved_legs.append((leg.instrument_type, leg.side, strike, qty, entry_px, iv))

    # Build spot range +/- 18% covering all strikes
    all_strikes = [l[2] for l in resolved_legs]
    low_s = max(1.0, min([spot * 0.85, *all_strikes]) * 0.94)
    high_s = max([spot * 1.15, *all_strikes]) * 1.06
    steps = 60
    step_sz = (high_s - low_s) / steps

    curve: list[PayoffCurvePoint] = []
    for i in range(steps + 1):
        s_pt = low_s + i * step_sz
        exp_pnl = 0.0
        t0_pnl = 0.0
        for inst, side, strike, qty, entry_px, iv in resolved_legs:
            sign = 1.0 if side == "BUY" else -1.0
            if inst == "FUT":
                leg_exp = sign * (s_pt - entry_px) * qty
                leg_t0 = leg_exp
            elif inst == "CE":
                leg_exp = sign * (max(0.0, s_pt - strike) - entry_px) * qty
                px_t0, _, _, _, _ = bs_price_and_greeks(
                    spot=s_pt, strike=strike, t_years=max(t_years, 1e-4), rate=rate, iv=iv, option_type="CE"
                )
                leg_t0 = sign * (px_t0 - entry_px) * qty
            else:
                leg_exp = sign * (max(0.0, strike - s_pt) - entry_px) * qty
                px_t0, _, _, _, _ = bs_price_and_greeks(
                    spot=s_pt, strike=strike, t_years=max(t_years, 1e-4), rate=rate, iv=iv, option_type="PE"
                )
                leg_t0 = sign * (px_t0 - entry_px) * qty
            exp_pnl += leg_exp
            t0_pnl += leg_t0
        curve.append(
            PayoffCurvePoint(
                spot=_q2(s_pt),
                expiry_pnl=_q2(exp_pnl),
                t0_pnl=_q2(t0_pnl),
            )
        )

    # Estimate upside/downside slope outside wings to flag unlimited profit/loss
    def _slope(side_dir: int) -> float:
        slope = 0.0
        for inst, side, _, qty, _, _ in resolved_legs:
            sign = 1.0 if side == "BUY" else -1.0
            if inst == "FUT":
                slope += sign * qty * side_dir
            elif inst == "CE" and side_dir > 0:
                slope += sign * qty
            elif inst == "PE" and side_dir < 0:
                slope += sign * qty
        return slope

    unlimited_profit = _slope(1) > 0.001 or _slope(-1) > 0.001
    unlimited_loss = _slope(1) < -0.001 or _slope(-1) < -0.001

    exp_vals = [float(p.expiry_pnl) for p in curve]
    max_profit_inr = None if unlimited_profit else _q2(max(exp_vals))
    max_loss_inr = None if unlimited_loss else _q2(min(exp_vals))

    breakevens: list[Decimal] = []
    for i in range(1, len(curve)):
        y1 = float(curve[i - 1].expiry_pnl)
        y2 = float(curve[i].expiry_pnl)
        if y1 == 0.0:
            breakevens.append(curve[i - 1].spot)
        elif (y1 < 0 < y2) or (y1 > 0 > y2):
            x1 = float(curve[i - 1].spot)
            x2 = float(curve[i].spot)
            ratio = abs(y1) / (abs(y1) + abs(y2))
            breakevens.append(_q2(x1 + ratio * (x2 - x1)))

    # Spread hedges reduce short margin up to max defined loss
    if max_loss_inr is not None and short_margin_est > 0 and not unlimited_loss:
        est_margin = max(abs(float(max_loss_inr)) + buy_debit_est, short_margin_est * 0.35)
    else:
        est_margin = max(buy_debit_est, short_margin_est)

    return OptionPayoffResponse(
        symbol=req.symbol.strip().upper(),
        spot_price=req.spot_price,
        lot_size=lot_sz,
        days_to_expiry=req.days_to_expiry,
        net_premium_inr=_q2(net_premium_inr),
        max_profit_inr=max_profit_inr,
        max_loss_inr=max_loss_inr,
        unlimited_profit=unlimited_profit,
        unlimited_loss=unlimited_loss,
        breakevens=breakevens,
        estimated_margin_inr=_q2(est_margin),
        net_delta=_q2(net_delta),
        net_gamma=_q4(net_gamma),
        net_theta=_q2(net_theta),
        net_vega=_q2(net_vega),
        curve=curve,
    )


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
    tot_bid = 0
    tot_ask = 0

    for lvl in range(5):
        step_offset = tick * (lvl * (1 if ltp < 500 else 2))
        b_px = _q2(max(tick, best_bid - step_offset))
        a_px = _q2(best_ask + step_offset)
        b_qty = max(10, int(base_vol * (1.0 + 0.35 * lvl) * (1.05 if lvl % 2 == 0 else 0.85)))
        a_qty = max(10, int(base_vol * (0.95 + 0.32 * lvl) * (0.92 if lvl % 2 == 0 else 1.1)))
        tot_bid += b_qty
        tot_ask += a_qty
        bids.append(DepthLevel(price=b_px, quantity=b_qty, orders=2 + lvl * 3))
        asks.append(DepthLevel(price=a_px, quantity=a_qty, orders=2 + lvl * 2))

    ref_close = float(quote.prev_close or quote.last_price)
    upper_c = _q2(round((ref_close * 1.20) / tick) * tick)
    lower_c = _q2(max(tick, round((ref_close * 0.80) / tick) * tick))

    return MarketDepthResponse(
        symbol=quote.symbol,
        exchange=quote.exchange,
        last_price=quote.last_price,
        best_bid=_q2(best_bid),
        best_ask=_q2(best_ask),
        spread=_q2(spread),
        spread_pct=_q4(spread_pct),
        total_bid_qty=tot_bid,
        total_ask_qty=tot_ask,
        upper_circuit=upper_c,
        lower_circuit=lower_c,
        bids=bids,
        asks=asks,
        source=quote.source,
        freshness_tier=quote.freshness_tier,
        quote_ts=quote.quote_ts,
    )
