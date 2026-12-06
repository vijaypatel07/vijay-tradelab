"""Pre-trade risk guards, position sizing, and consecutive-loss tilt detection."""

from __future__ import annotations

from decimal import Decimal, ROUND_FLOOR, ROUND_HALF_UP
from typing import Optional, Sequence

from app.schemas.common import OrderSide
from app.schemas.trading import PortfolioSummary, PositionView

TWO_DP = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")

CONSECUTIVE_LOSS_ALERT_THRESHOLD = 3
HIGH_ATR_PCT_THRESHOLD = Decimal("4.00")
TIGHT_SL_ATR_MULTIPLIER = Decimal("0.50")


def _q2(value: Decimal) -> Decimal:
    """Round a Decimal figure to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def calculate_position_size(
    equity: Decimal,
    risk_pct: Decimal,
    entry_price: Decimal,
    stop_loss: Decimal,
) -> Decimal:
    """Calculate whole-share quantity bounded by per-trade risk budget.

    Uses the standard fixed-fractional formula:
    `floor((equity * risk_pct / 100) / (entry_price - stop_loss))`.

    Returns `Decimal("0")` if any input is non-positive or `stop_loss >= entry_price`.
    """
    eq = Decimal(str(equity))
    rp = Decimal(str(risk_pct))
    entry = Decimal(str(entry_price))
    sl = Decimal(str(stop_loss))

    if eq <= ZERO or rp <= ZERO or entry <= ZERO or sl <= ZERO or sl >= entry:
        return ZERO

    risk_inr = eq * (rp / HUNDRED)
    per_share_risk = entry - sl
    if per_share_risk <= ZERO:
        return ZERO

    raw_shares = risk_inr / per_share_risk
    return raw_shares.to_integral_value(rounding=ROUND_FLOOR)


def detect_consecutive_losses(closed_pnls: list[Decimal]) -> tuple[int, int]:
    """Return `(current_streak, max_streak)` of consecutive losing closed trades.

    Trades are assumed ordered chronologically from oldest to newest. Any trade
    with `net_pnl < 0` extends the losing streak; wins or breakeven (`>= 0`) reset it.
    """
    current_streak = 0
    max_streak = 0

    for raw_pnl in closed_pnls:
        pnl = Decimal(str(raw_pnl))
        if pnl < ZERO:
            current_streak += 1
            if current_streak > max_streak:
                max_streak = current_streak
        else:
            current_streak = 0

    return current_streak, max_streak


def compute_trade_risk_metrics(
    entry_price: Decimal,
    quantity: Decimal,
    planned_sl: Optional[Decimal],
    planned_target: Optional[Decimal],
    equity: Decimal,
) -> tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal]]:
    """Compute `(risk_amount_inr, risk_pct_of_equity, reward_risk_ratio)` for a long trade."""
    entry = Decimal(str(entry_price))
    qty = Decimal(str(quantity))
    eq = Decimal(str(equity))

    if entry <= ZERO or qty <= ZERO:
        return None, None, None

    risk_inr_raw: Optional[Decimal] = None
    risk_inr: Optional[Decimal] = None
    risk_pct: Optional[Decimal] = None
    rr_ratio: Optional[Decimal] = None

    if planned_sl is not None:
        sl = Decimal(str(planned_sl))
        if ZERO < sl < entry:
            risk_inr_raw = (entry - sl) * qty
            risk_inr = _q2(risk_inr_raw)
            if eq > ZERO:
                risk_pct = _q2((risk_inr_raw / eq) * HUNDRED)

    if planned_target is not None and risk_inr_raw is not None and risk_inr_raw > ZERO:
        tgt = Decimal(str(planned_target))
        if tgt > entry:
            reward_inr_raw = (tgt - entry) * qty
            rr_ratio = _q2(reward_inr_raw / risk_inr_raw)

    return risk_inr, risk_pct, rr_ratio


def evaluate_pretrade_risk(
    portfolio: PortfolioSummary,
    side: OrderSide,
    symbol: str,
    sector: str,
    quantity: Decimal,
    reference_price: Decimal,
    planned_sl: Optional[Decimal] = None,
    positions: Sequence[PositionView] = (),
    recent_closed_pnls: Sequence[Decimal] = (),
    atr14: Optional[Decimal] = None,
    consecutive_losses: Optional[int] = None,
) -> list[str]:
    """Run pre-trade discipline and portfolio risk guards, returning human warnings.

    Checks:
    1. Daily loss limit breach (`daily_loss_breached` or realized loss exceeding limit).
    2. Missing or invalid stop-loss on BUY orders.
    3. Per-trade risk % exceeding `portfolio.max_trade_risk_pct`.
    4. Sector concentration exceeding `portfolio.max_sector_exposure_pct`.
    5. Consecutive losing streak (`>= 3` recent losses) tilt alert.
    6. Elevated volatility (`ATR(14) >= 4%` of price or stop tighter than `0.5x ATR`)
       and correlated same-sector peer concentration flags.
    """
    warnings: list[str] = []
    norm_side = OrderSide(side)
    clean_symbol = symbol.strip().upper()
    clean_sector = sector.strip() or "Other Equity"
    qty = Decimal(str(quantity))
    ref = Decimal(str(reference_price))

    # 1. Daily loss limit check
    daily_limit_inr = (
        portfolio.net_equity * portfolio.daily_loss_limit_pct / HUNDRED
        if portfolio.net_equity > ZERO
        else ZERO
    )
    if portfolio.daily_loss_breached or (
        daily_limit_inr > ZERO and portfolio.today_realized_pnl <= -daily_limit_inr
    ):
        warnings.append(
            f"Daily loss limit breached (today realized ₹{portfolio.today_realized_pnl:,.2f} "
            f"vs -{portfolio.daily_loss_limit_pct:.2f}% limit): pause new risk today."
        )

    # 2 & 3. Stop-loss and per-trade risk % checks on entry/add orders
    if norm_side == OrderSide.BUY:
        if planned_sl is None:
            warnings.append(
                "Missing stop-loss: set a planned stop-loss before entering to cap downside."
            )
        else:
            sl = Decimal(str(planned_sl))
            if sl <= ZERO or sl >= ref:
                warnings.append(
                    "Invalid stop-loss: planned stop-loss must be positive and below entry price."
                )
            else:
                risk_inr, risk_pct, _ = compute_trade_risk_metrics(
                    entry_price=ref,
                    quantity=qty,
                    planned_sl=sl,
                    planned_target=None,
                    equity=portfolio.net_equity,
                )
                if risk_pct is not None and risk_pct > portfolio.max_trade_risk_pct:
                    warnings.append(
                        f"Per-trade risk {risk_pct:.2f}% (₹{risk_inr:,.2f}) exceeds portfolio "
                        f"limit of {portfolio.max_trade_risk_pct:.2f}%."
                    )

        # 4. Sector concentration check
        order_value = qty * ref
        existing_sector_mv = sum(
            (p.market_value for p in positions if p.sector == clean_sector),
            ZERO,
        )
        post_trade_sector_mv = existing_sector_mv + order_value
        denom = portfolio.net_equity if portfolio.net_equity > ZERO else order_value
        if denom > ZERO:
            sector_pct = _q2((post_trade_sector_mv / denom) * HUNDRED)
            if sector_pct > portfolio.max_sector_exposure_pct:
                warnings.append(
                    f"Sector concentration warning: {clean_sector} reaches {sector_pct:.2f}% "
                    f"of equity (limit {portfolio.max_sector_exposure_pct:.2f}%)."
                )

        # Correlation cluster flag when holding >= 2 other names in the same sector
        same_sector_peers = sorted(
            {
                p.symbol.upper()
                for p in positions
                if p.sector == clean_sector and p.symbol.upper() != clean_symbol
            }
        )
        if len(same_sector_peers) >= 2:
            warnings.append(
                f"Correlation cluster flag: already holding {len(same_sector_peers)} peers in "
                f"{clean_sector} ({', '.join(same_sector_peers[:3])})."
            )

    # 5. Consecutive losses tilt guard
    if consecutive_losses is not None:
        current_streak = max(0, int(consecutive_losses))
    else:
        current_streak, _ = detect_consecutive_losses(list(recent_closed_pnls))

    if current_streak >= CONSECUTIVE_LOSS_ALERT_THRESHOLD:
        warnings.append(
            f"Consecutive loss tilt alert: {current_streak} losing trades in a row — "
            "consider cutting size by 50% or stepping back."
        )

    # 6. Volatility & stop-distance flags
    if atr14 is not None and ref > ZERO:
        atr = Decimal(str(atr14))
        if atr > ZERO:
            atr_pct = _q2((atr / ref) * HUNDRED)
            if atr_pct >= HIGH_ATR_PCT_THRESHOLD:
                warnings.append(
                    f"Elevated volatility flag: ATR(14) is {atr_pct:.2f}% of price; "
                    "adjust position size for wider swings."
                )
            if norm_side == OrderSide.BUY and planned_sl is not None:
                sl = Decimal(str(planned_sl))
                if ZERO < sl < ref and (ref - sl) < (atr * TIGHT_SL_ATR_MULTIPLIER):
                    warnings.append(
                        "Tight stop warning: stop-loss distance is narrower than 0.5x ATR(14) "
                        "and vulnerable to routine intraday noise."
                    )

    return warnings
