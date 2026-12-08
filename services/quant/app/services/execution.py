"""Idempotent NSE paper order execution, cost-basis accounting, and portfolio analytics."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional, Sequence

from app.db.repository import (
    ConflictError,
    DomainValidationError,
    InsufficientFundsError,
    InsufficientHoldingsError,
    NotFoundError,
    TradingRepository,
    TxSession,
)
from app.market_data.catalog import (
    get_catalog_entry,
    get_sector,
    normalize_symbol,
    resolve_exchange,
)
from app.market_data.providers import IST, MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.quant.charges import (
    apply_slippage,
    calculate_order_charges,
    statutory_charges_total,
)
from app.quant.indicators import compute_atr
from app.quant.metrics import compute_performance_metrics
from app.quant.risk import (
    compute_trade_risk_metrics,
    detect_consecutive_losses,
    evaluate_pretrade_risk,
)
from app.schemas.backtest import PortfolioAnalyticsResponse
from app.schemas.common import (
    ChargeProfile,
    Exchange,
    FreshnessTier,
    OrderSide,
    OrderStatus,
    OrderType,
    Segment,
)
from app.schemas.market import QuoteSnapshot
from app.schemas.trading import (
    OrderModifyRequest,
    OrderPlaceRequest,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderRecord,
    PeriodPnlSummary,
    PortfolioResetRequest,
    PortfolioResetResponse,
    PortfolioSummary,
    PortfolioWorkspaceResponse,
    PositionUpdateRequest,
    PositionView,
    TradeHistoryItem,
    TradeHistoryResponse,
)

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
ZERO_2DP = Decimal("0.00")
ZERO_4DP = Decimal("0.0000")
HUNDRED = Decimal("100")

_SEGMENT_TO_PROFILE: dict[Segment, ChargeProfile] = {
    Segment.CNC: ChargeProfile.NSE_CNC,
    Segment.MIS: ChargeProfile.NSE_MIS,
    Segment.RAW: ChargeProfile.RAW,
}

_PROFILE_TO_SEGMENT: dict[ChargeProfile, Segment] = {
    ChargeProfile.NSE_CNC: Segment.CNC,
    ChargeProfile.NSE_MIS: Segment.MIS,
    ChargeProfile.RAW: Segment.RAW,
}


def _q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _resolve_segment_and_profile(
    portfolio_profile: ChargeProfile,
    req: OrderPreviewRequest,
) -> tuple[Segment, ChargeProfile]:
    """Use explicit request segment when provided, else inherit portfolio charge profile."""
    if "segment" in req.model_fields_set:
        seg = req.segment
        return seg, _SEGMENT_TO_PROFILE[seg]
    return _PROFILE_TO_SEGMENT[portfolio_profile], portfolio_profile


def _validate_order_request_prices(
    req: OrderPreviewRequest | OrderModifyRequest,
    *,
    order_type: Optional[OrderType] = None,
    side: Optional[OrderSide] = None,
) -> None:
    eff_type = order_type or getattr(req, "order_type", OrderType.MARKET)
    eff_side = side or getattr(req, "side", OrderSide.BUY)
    if eff_type == OrderType.LIMIT and req.limit_price is None:
        raise DomainValidationError("limit_price is required for LIMIT orders.")
    if eff_type == OrderType.STOP and req.stop_price is None:
        raise DomainValidationError("stop_price is required for STOP orders.")
    if eff_type == OrderType.STOP_LIMIT:
        if req.stop_price is None or req.limit_price is None:
            raise DomainValidationError(
                "Both stop_price and limit_price are required for STOP_LIMIT orders."
            )
        if eff_side == OrderSide.BUY and req.limit_price < req.stop_price:
            raise DomainValidationError(
                "For BUY STOP_LIMIT orders, limit_price must be >= stop_price."
            )
        if eff_side == OrderSide.SELL and req.limit_price > req.stop_price:
            raise DomainValidationError(
                "For SELL STOP_LIMIT orders, limit_price must be <= stop_price."
            )
    if getattr(req, "order_mode", "REGULAR") == "BRACKET":
        if req.planned_sl is None or req.planned_target is None:
            raise DomainValidationError(
                "Bracket orders require both Stop Loss (planned_sl) and Target (planned_target)."
            )
    elif getattr(req, "order_mode", "REGULAR") == "COVER":
        if req.planned_sl is None:
            raise DomainValidationError("Cover orders require a Stop Loss price (planned_sl).")


def _evaluate_trigger_and_fill(
    *,
    order_type: OrderType,
    side: OrderSide,
    quote_price: Decimal,
    limit_price: Optional[Decimal],
    stop_price: Optional[Decimal],
    slippage_bps: Decimal,
    already_triggered: bool = False,
) -> tuple[bool, Decimal, Decimal]:
    """Determine if order executes at `quote_price` and return `(triggers, fill_price, per_unit_slippage)`."""
    if order_type == OrderType.MARKET:
        fill_price, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
        return True, fill_price, per_unit_slip

    if order_type == OrderType.LIMIT:
        if limit_price is None:
            raise DomainValidationError("limit_price is required for LIMIT orders.")
        lim = _q4(limit_price)
        if side == OrderSide.BUY:
            if quote_price <= lim:
                raw_fill, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
                if raw_fill > lim:
                    return True, lim, max(ZERO_4DP, _q4(lim - quote_price))
                return True, raw_fill, per_unit_slip
            return False, lim, ZERO_4DP
        if quote_price >= lim:
            raw_fill, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
            if raw_fill < lim:
                return True, lim, max(ZERO_4DP, _q4(quote_price - lim))
            return True, raw_fill, per_unit_slip
        return False, lim, ZERO_4DP

    if order_type == OrderType.STOP_LIMIT:
        if stop_price is None or limit_price is None:
            raise DomainValidationError(
                "Both stop_price and limit_price are required for STOP_LIMIT orders."
            )
        stp = _q4(stop_price)
        lim = _q4(limit_price)
        if side == OrderSide.BUY:
            is_triggered = already_triggered or quote_price >= stp
            if is_triggered and quote_price <= lim:
                raw_fill, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
                if raw_fill > lim:
                    return True, lim, max(ZERO_4DP, _q4(lim - quote_price))
                return True, raw_fill, per_unit_slip
            return False, lim, ZERO_4DP
        is_triggered = already_triggered or quote_price <= stp
        if is_triggered and quote_price >= lim:
            raw_fill, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
            if raw_fill < lim:
                return True, lim, max(ZERO_4DP, _q4(quote_price - lim))
            return True, raw_fill, per_unit_slip
        return False, lim, ZERO_4DP

    # OrderType.STOP
    if stop_price is None:
        raise DomainValidationError("stop_price is required for STOP orders.")
    stp = _q4(stop_price)
    if side == OrderSide.BUY:
        if already_triggered or quote_price >= stp:
            fill_price, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
            return True, fill_price, per_unit_slip
        fill_price, per_unit_slip = apply_slippage(stp, side, slippage_bps)
        return False, fill_price, per_unit_slip

    if already_triggered or quote_price <= stp:
        fill_price, per_unit_slip = apply_slippage(quote_price, side, slippage_bps)
        return True, fill_price, per_unit_slip
    fill_price, per_unit_slip = apply_slippage(stp, side, slippage_bps)
    return False, fill_price, per_unit_slip


class PaperExecutionService:
    """Simulated NSE equity execution engine with atomic DB accounting."""

    def __init__(
        self,
        repo: TradingRepository,
        market_service: MarketDataService,
    ) -> None:
        self._repo = repo
        self._market = market_service

    def _fetch_quotes_for_positions(
        self, positions: Sequence[dict[str, Any]]
    ) -> dict[tuple[str, str], QuoteSnapshot]:
        if not positions:
            return {}
        items = [
            (str(pos["symbol"]), Exchange(pos["exchange"]))
            for pos in positions
        ]
        return self._market.get_quotes_batch(items)

    @staticmethod
    def _compute_open_reservations(
        open_orders: Sequence[OrderRecord],
        portfolio_profile: ChargeProfile,
        *,
        exclude_order_id: Optional[str] = None,
    ) -> tuple[Decimal, dict[tuple[str, str, str], Decimal]]:
        reserved_cash = ZERO_2DP
        reserved_sells: dict[tuple[str, str, str], Decimal] = {}

        for order in open_orders:
            if exclude_order_id is not None and order.id == exclude_order_id:
                continue
            if order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL):
                continue
            rem_qty = _q4(order.quantity - order.filled_quantity)
            if rem_qty <= ZERO_4DP:
                continue

            if order.side == OrderSide.BUY:
                if order.limit_price is not None:
                    ref_price = order.limit_price
                elif order.stop_price is not None:
                    ref_price, _ = apply_slippage(
                        order.stop_price, OrderSide.BUY, order.slippage_bps
                    )
                elif order.executions:
                    ref_price = order.executions[-1].fill_price
                else:
                    ref_price = None
                if ref_price is not None and ref_price > ZERO_4DP:
                    profile = _SEGMENT_TO_PROFILE.get(order.segment, portfolio_profile)
                    est_turnover = _q2(rem_qty * ref_price)
                    est_fees = statutory_charges_total(
                        calculate_order_charges(
                            est_turnover,
                            OrderSide.BUY,
                            profile,
                            exchange=order.exchange,
                        )
                    )
                    reserved_cash += _q2(est_turnover + est_fees)
            else:
                key = (order.symbol, order.exchange.value, order.segment.value)
                reserved_sells[key] = _q4(reserved_sells.get(key, ZERO_4DP) + rem_qty)

        return _q2(reserved_cash), reserved_sells

    def build_portfolio_summary(
        self, user_id: str, portfolio_id: str
    ) -> tuple[PortfolioSummary, list[PositionView], list[str]]:
        """Compute live mark-to-market portfolio summary, position views, and risk warnings."""
        portfolio = self._repo.get_portfolio(user_id, portfolio_id)
        positions = self._repo.list_positions(user_id, portfolio_id)
        executions = self._repo.list_executions(user_id, portfolio_id)
        latest_reset_at = self._repo.get_latest_reset_at(user_id, portfolio_id)
        funds_agg = self._repo.get_funds_aggregates(
            user_id, portfolio_id, since=latest_reset_at
        )
        open_orders = [
            o
            for o in self._repo.list_orders(user_id, portfolio_id=portfolio_id)
            if o.status in (OrderStatus.OPEN, OrderStatus.PARTIAL)
        ]
        reserved_cash, _ = self._compute_open_reservations(
            open_orders, portfolio["charge_profile"]
        )

        quotes = self._fetch_quotes_for_positions(positions)
        strategy_names: dict[str, str] = (
            {s.id: s.name for s in self._repo.list_strategies(user_id)}
            if positions
            else {}
        )
        today_ist = datetime.now(IST).date()

        position_views: list[PositionView] = []
        invested_cost = ZERO_2DP
        market_value = ZERO_2DP

        for pos in positions:
            key = (str(pos["symbol"]), Exchange(pos["exchange"]).value)
            quote = quotes.get(key)
            qty = pos["quantity"]
            avg_price = pos["avg_entry_price"]
            if quote is not None:
                curr_price = quote.last_price
                pos_source = quote.source
                pos_freshness = quote.freshness_tier
            else:
                # Never halt portfolio valuation if a single illiquid ticker temporarily misses batch lookup
                curr_price = avg_price
                pos_source = "COST_BASIS_FALLBACK"
                pos_freshness = FreshnessTier.EOD_HISTORICAL

            pos_cost = _q2(qty * avg_price)
            pos_mv = _q2(qty * curr_price)
            pos_unrl = _q2(pos_mv - pos_cost)
            pos_unrl_pct = (
                _q2((pos_unrl / pos_cost) * HUNDRED)
                if pos_cost > ZERO_2DP
                else ZERO_2DP
            )

            invested_cost += pos_cost
            market_value += pos_mv

            entry_meta = get_catalog_entry(pos["symbol"])
            opened_at = pos["opened_at"]
            days_held = max(0, (today_ist - opened_at.astimezone(IST).date()).days)
            sid = pos.get("strategy_id")

            position_views.append(
                PositionView(
                    id=pos["id"],
                    portfolio_id=pos["portfolio_id"],
                    symbol=pos["symbol"],
                    company_name=(
                        entry_meta.company_name if entry_meta is not None else pos["symbol"]
                    ),
                    exchange=pos["exchange"],
                    segment=pos["segment"],
                    sector=pos["sector"],
                    quantity=qty,
                    avg_entry_price=avg_price,
                    open_buy_fees=pos["open_buy_fees"],
                    current_price=curr_price,
                    market_value=pos_mv,
                    unrealized_pnl=pos_unrl,
                    unrealized_pct=pos_unrl_pct,
                    planned_sl=pos["planned_sl"],
                    planned_target=pos["planned_target"],
                    opened_at=opened_at,
                    days_held=days_held,
                    intended_holding_months=pos.get("intended_holding_months"),
                    investment_thesis=str(pos.get("investment_thesis") or ""),
                    strategy_id=sid,
                    strategy_name=strategy_names.get(sid) if sid else None,
                    data_source=pos_source,
                    data_freshness=pos_freshness,
                )
            )

        active_executions = [
            ex
            for ex in executions
            if latest_reset_at is None or ex["executed_at"] > latest_reset_at
        ]
        invested_cost = _q2(invested_cost)
        market_value = _q2(market_value)
        unrealized_pnl = _q2(market_value - invested_cost)
        realized_pnl = _q2(sum((ex["realized_net_pnl"] for ex in active_executions), ZERO_2DP))
        total_fees_paid = _q2(sum((ex["total_charges"] for ex in active_executions), ZERO_2DP))
        cash_balance = _q2(portfolio["cash_balance"])
        available_cash = max(ZERO_2DP, _q2(cash_balance - reserved_cash))
        net_equity = _q2(cash_balance + market_value)

        net_capital = (
            portfolio["initial_capital"]
            + funds_agg["deposits"]
            - funds_agg["withdrawals"]
        )
        denom_capital = (
            net_capital if net_capital > ZERO_2DP else portfolio["initial_capital"]
        )
        net_return_pct = (
            _q2(((net_equity - denom_capital) / denom_capital) * HUNDRED)
            if denom_capital > ZERO_2DP
            else ZERO_2DP
        )

        today_ist = datetime.now(IST).date()
        today_realized_pnl = _q2(
            sum(
                (
                    ex["realized_net_pnl"]
                    for ex in active_executions
                    if ex["executed_at"].astimezone(IST).date() == today_ist
                ),
                ZERO_2DP,
            )
        )
        daily_limit_inr = (
            (net_equity * portfolio["daily_loss_limit_pct"] / HUNDRED)
            if net_equity > ZERO_2DP
            else ZERO_2DP
        )
        daily_loss_breached = (
            daily_limit_inr > ZERO_2DP and today_realized_pnl <= -daily_limit_inr
        )

        summary = PortfolioSummary(
            id=portfolio["id"],
            name=portfolio["name"],
            market=portfolio["market"],
            currency=portfolio["currency"],
            charge_profile=portfolio["charge_profile"],
            initial_capital=_q2(portfolio["initial_capital"]),
            cash_balance=cash_balance,
            reserved_cash=reserved_cash,
            available_cash=available_cash,
            invested_cost=invested_cost,
            market_value=market_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized_pnl,
            total_fees_paid=total_fees_paid,
            net_equity=net_equity,
            net_return_pct=net_return_pct,
            today_realized_pnl=today_realized_pnl,
            daily_loss_limit_pct=portfolio["daily_loss_limit_pct"],
            daily_loss_breached=daily_loss_breached,
            max_trade_risk_pct=portfolio["max_trade_risk_pct"],
            max_sector_exposure_pct=portfolio["max_sector_exposure_pct"],
            created_at=portfolio["created_at"],
        )

        risk_warnings: list[str] = []
        if daily_loss_breached:
            risk_warnings.append(
                f"Daily loss limit breached (today realized ₹{today_realized_pnl:,.2f} "
                f"<= -{portfolio['daily_loss_limit_pct']:.2f}% limit)."
            )

        closed_pnls = [
            ex["realized_net_pnl"]
            for ex in active_executions
            if ex["side"] == OrderSide.SELL
        ]
        streak, _ = detect_consecutive_losses(closed_pnls)
        if streak >= 3:
            risk_warnings.append(
                f"Consecutive loss tilt alert: {streak} losing trades in a row — consider reducing size."
            )

        if net_equity > ZERO_2DP:
            sector_mvs: dict[str, Decimal] = {}
            for pv in position_views:
                sector_mvs[pv.sector] = sector_mvs.get(pv.sector, ZERO_2DP) + pv.market_value
            for sector_name, mv in sorted(sector_mvs.items()):
                sec_pct = _q2((mv / net_equity) * HUNDRED)
                if sec_pct > portfolio["max_sector_exposure_pct"]:
                    risk_warnings.append(
                        f"Sector concentration: {sector_name} is {sec_pct:.2f}% of equity "
                        f"(limit {portfolio['max_sector_exposure_pct']:.2f}%)."
                    )

        no_sl_symbols = [pv.symbol for pv in position_views if pv.planned_sl is None]
        if no_sl_symbols:
            risk_warnings.append(
                f"Open positions missing planned stop-loss: {', '.join(no_sl_symbols)}."
            )

        return summary, position_views, risk_warnings

    def list_portfolio_summaries(self, user_id: str) -> list[PortfolioSummary]:
        portfolios = self._repo.list_portfolios(user_id)
        return [self.build_portfolio_summary(user_id, p["id"])[0] for p in portfolios]

    def get_workspace(
        self, user_id: str, portfolio_id: str
    ) -> PortfolioWorkspaceResponse:
        summary, positions, risk_warnings = self.build_portfolio_summary(
            user_id, portfolio_id
        )
        orders = self._repo.list_orders(user_id, portfolio_id=portfolio_id)
        ledger = self._repo.list_funds_ledger(user_id, portfolio_id=portfolio_id)
        return PortfolioWorkspaceResponse(
            summary=summary,
            positions=positions,
            orders=orders,
            ledger=ledger,
            risk_warnings=risk_warnings,
        )

    def preview_order(
        self, user_id: str, req: OrderPreviewRequest
    ) -> OrderPreviewResponse:
        """Compute verified quote, slippage, NSE statutory fees, and pre-trade risk guards."""
        _validate_order_request_prices(req)
        summary, position_views, _ = self.build_portfolio_summary(
            user_id, req.portfolio_id
        )
        clean_symbol, _, _ = normalize_symbol(req.symbol, req.exchange)
        eff_exchange = resolve_exchange(req.symbol, req.exchange)
        sector = get_sector(clean_symbol)
        eff_segment, charge_profile = _resolve_segment_and_profile(
            summary.charge_profile, req
        )

        quote = self._market.get_quote(clean_symbol, eff_exchange)

        atr14: Optional[Decimal] = None
        try:
            daily_bars = self._market.get_historical_bars(
                clean_symbol, eff_exchange, timeframe="1d", limit=30
            )
            if daily_bars:
                atr_series = compute_atr(daily_bars, period=14)
                atr14 = atr_series[-1] if atr_series else None
        except MarketDataUnavailableError:
            atr14 = None
        except Exception:
            atr14 = None

        triggers_now, est_fill, per_unit_slip = _evaluate_trigger_and_fill(
            order_type=req.order_type,
            side=req.side,
            quote_price=quote.last_price,
            limit_price=req.limit_price,
            stop_price=req.stop_price,
            slippage_bps=req.slippage_bps,
        )
        ref_price = (
            quote.last_price
            if (triggers_now or req.order_type == OrderType.MARKET)
            else _q4(req.limit_price or req.stop_price or quote.last_price)
        )

        gross_value = _q2(req.quantity * est_fill)
        slippage_cost = _q2(req.quantity * per_unit_slip)
        charges = calculate_order_charges(
            turnover=gross_value,
            side=req.side,
            charge_profile=charge_profile,
            slippage_cost=slippage_cost,
            exchange=eff_exchange,
        )
        statutory_fees = statutory_charges_total(charges)

        if req.side == OrderSide.BUY:
            net_cash_impact = _q2(-(gross_value + statutory_fees))
        else:
            net_cash_impact = _q2(gross_value - statutory_fees)

        executions = self._repo.list_executions(user_id, req.portfolio_id)
        recent_closed_pnls = [
            ex["realized_net_pnl"]
            for ex in executions
            if ex["side"] == OrderSide.SELL
        ]

        warnings = evaluate_pretrade_risk(
            portfolio=summary,
            side=req.side,
            symbol=clean_symbol,
            sector=sector,
            quantity=req.quantity,
            reference_price=est_fill,
            planned_sl=req.planned_sl,
            positions=position_views,
            recent_closed_pnls=recent_closed_pnls,
            atr14=atr14,
        )

        risk_inr: Optional[Decimal] = None
        risk_pct: Optional[Decimal] = None
        rr_ratio: Optional[Decimal] = None
        if req.side == OrderSide.BUY:
            risk_inr, risk_pct, rr_ratio = compute_trade_risk_metrics(
                entry_price=est_fill,
                quantity=req.quantity,
                planned_sl=req.planned_sl,
                planned_target=req.planned_target,
                equity=summary.net_equity,
            )

        open_orders = [
            o
            for o in self._repo.list_orders(user_id, portfolio_id=req.portfolio_id)
            if o.status in (OrderStatus.OPEN, OrderStatus.PARTIAL)
        ]
        reserved_cash, reserved_sells = self._compute_open_reservations(
            open_orders, summary.charge_profile
        )

        can_execute = True
        if req.side == OrderSide.BUY:
            required_cash = _q2(gross_value + statutory_fees)
            available_cash = _q2(summary.cash_balance - reserved_cash)
            if available_cash < required_cash:
                can_execute = False
                warnings.append(
                    f"Insufficient cash: need ₹{required_cash:,.2f}, "
                    f"available ₹{available_cash:,.2f}."
                )
        else:
            held_qty = sum(
                (
                    pv.quantity
                    for pv in position_views
                    if pv.symbol == clean_symbol
                    and pv.exchange == eff_exchange
                    and pv.segment == eff_segment
                ),
                ZERO_4DP,
            )
            reserved_qty = reserved_sells.get(
                (clean_symbol, eff_exchange.value, eff_segment.value), ZERO_4DP
            )
            available_qty = _q4(held_qty - reserved_qty)
            if available_qty < req.quantity:
                can_execute = False
                warnings.append(
                    f"Insufficient {eff_segment.value} holdings for {clean_symbol}: "
                    f"need {req.quantity}, available {available_qty}."
                )

        return OrderPreviewResponse(
            symbol=clean_symbol,
            reference_price=ref_price,
            estimated_fill_price=est_fill,
            gross_value=gross_value,
            charges=charges,
            net_cash_impact=net_cash_impact,
            risk_amount_inr=risk_inr,
            risk_pct_of_equity=risk_pct,
            reward_risk_ratio=rr_ratio,
            warnings=warnings,
            can_execute=can_execute,
            data_source=quote.source,
            data_freshness=quote.freshness_tier,
        )

    def _apply_execution_in_tx(
        self,
        tx: TxSession,
        *,
        user_id: str,
        portfolio: dict[str, Any],
        order_id: str,
        symbol: str,
        exchange: Exchange,
        segment: Segment,
        sector: str,
        side: OrderSide,
        charge_profile: ChargeProfile,
        fill_qty: Decimal,
        reference_price: Decimal,
        fill_price: Decimal,
        per_unit_slippage: Decimal,
        planned_sl: Optional[Decimal],
        planned_target: Optional[Decimal],
        intended_holding_months: Optional[int] = None,
        investment_thesis: str = "",
        strategy_id: Optional[str] = None,
        data_source: str,
        data_freshness: FreshnessTier,
        now_utc: datetime,
    ) -> tuple[Decimal, Decimal, Decimal]:
        """Execute a fill inside an active DB transaction, updating positions, cash, and ledger.

        Returns `(new_cash_balance, realized_gross_pnl, realized_net_pnl)`.
        """
        turnover = _q2(fill_qty * fill_price)
        slippage_cost = _q2(fill_qty * per_unit_slippage)
        charges = calculate_order_charges(
            turnover=turnover,
            side=side,
            charge_profile=charge_profile,
            slippage_cost=slippage_cost,
            exchange=exchange,
        )
        statutory_fees = statutory_charges_total(charges)
        current_cash = _q2(portfolio["cash_balance"])

        pos = self._repo.tx_get_position(
            tx,
            user_id,
            portfolio["id"],
            symbol,
            segment,
            exchange=exchange,
            lock=True,
        )

        if side == OrderSide.BUY:
            cash_debit = _q2(turnover + statutory_fees)
            if current_cash < cash_debit:
                raise InsufficientFundsError(
                    f"Insufficient cash balance (₹{current_cash:,.2f}) for ₹{cash_debit:,.2f} debit."
                )
            new_cash = _q2(current_cash - cash_debit)

            if pos is None:
                self._repo.tx_insert_position(
                    tx,
                    position_id=str(uuid.uuid4()),
                    portfolio_id=portfolio["id"],
                    user_id=user_id,
                    symbol=symbol,
                    exchange=exchange,
                    segment=segment,
                    sector=sector,
                    quantity=fill_qty,
                    avg_entry_price=fill_price,
                    open_buy_fees=statutory_fees,
                    planned_sl=planned_sl,
                    planned_target=planned_target,
                    intended_holding_months=intended_holding_months,
                    investment_thesis=investment_thesis,
                    strategy_id=strategy_id,
                    now_utc=now_utc,
                )
            else:
                old_cost = _q2(pos["quantity"] * pos["avg_entry_price"])
                new_qty = _q4(pos["quantity"] + fill_qty)
                new_avg = _q4((old_cost + turnover) / new_qty)
                new_fees = _q2(pos["open_buy_fees"] + statutory_fees)
                self._repo.tx_update_position(
                    tx,
                    position_id=pos["id"],
                    user_id=user_id,
                    quantity=new_qty,
                    avg_entry_price=new_avg,
                    open_buy_fees=new_fees,
                    planned_sl=planned_sl if planned_sl is not None else pos["planned_sl"],
                    planned_target=(
                        planned_target
                        if planned_target is not None
                        else pos["planned_target"]
                    ),
                    intended_holding_months=intended_holding_months,
                    investment_thesis=investment_thesis,
                    strategy_id=strategy_id,
                    now_utc=now_utc,
                )

            realized_gross = ZERO_2DP
            realized_net = ZERO_2DP
            self._repo.tx_update_portfolio_cash(
                tx,
                portfolio_id=portfolio["id"],
                user_id=user_id,
                cash_balance=new_cash,
                now_utc=now_utc,
            )
            self._repo.tx_insert_ledger_entry(
                tx,
                ledger_id=str(uuid.uuid4()),
                portfolio_id=portfolio["id"],
                user_id=user_id,
                entry_type="TRADE_DEBIT",
                amount=cash_debit,
                balance_after=new_cash,
                reference_id=order_id,
                note=f"BUY {fill_qty} {symbol} ({segment.value}) @ ₹{fill_price}",
                created_at=now_utc,
            )
        else:
            if pos is None or pos["quantity"] < fill_qty:
                held = pos["quantity"] if pos is not None else ZERO_4DP
                raise InsufficientHoldingsError(
                    f"Insufficient {exchange.value} {segment.value} holdings for {symbol}: held {held}, selling {fill_qty}."
                )

            pos_cost_before = _q2(pos["quantity"] * pos["avg_entry_price"])
            rem_qty = _q4(pos["quantity"] - fill_qty)
            if rem_qty <= ZERO_4DP:
                rem_cost_after = ZERO_2DP
                allocated_buy_fees = _q2(pos["open_buy_fees"])
            else:
                rem_cost_after = _q2(rem_qty * pos["avg_entry_price"])
                allocated_buy_fees = _q2(
                    pos["open_buy_fees"] * fill_qty / pos["quantity"]
                )
                rem_buy_fees = _q2(pos["open_buy_fees"] - allocated_buy_fees)

            sold_cost = _q2(pos_cost_before - rem_cost_after)
            realized_gross = _q2(turnover - sold_cost)
            realized_net = _q2(realized_gross - allocated_buy_fees - statutory_fees)

            cash_credit = _q2(turnover - statutory_fees)
            new_cash = _q2(current_cash + cash_credit)
            if new_cash < ZERO_2DP:
                raise InsufficientFundsError(
                    "Cash balance cannot become negative after exit charges."
                )

            if rem_qty <= ZERO_4DP:
                self._repo.tx_delete_position(
                    tx, position_id=pos["id"], user_id=user_id
                )
            else:
                self._repo.tx_update_position(
                    tx,
                    position_id=pos["id"],
                    user_id=user_id,
                    quantity=rem_qty,
                    avg_entry_price=pos["avg_entry_price"],
                    open_buy_fees=rem_buy_fees,
                    planned_sl=pos["planned_sl"],
                    planned_target=pos["planned_target"],
                    now_utc=now_utc,
                )

            self._repo.tx_update_portfolio_cash(
                tx,
                portfolio_id=portfolio["id"],
                user_id=user_id,
                cash_balance=new_cash,
                now_utc=now_utc,
            )
            self._repo.tx_insert_ledger_entry(
                tx,
                ledger_id=str(uuid.uuid4()),
                portfolio_id=portfolio["id"],
                user_id=user_id,
                entry_type="TRADE_CREDIT",
                amount=cash_credit,
                balance_after=new_cash,
                reference_id=order_id,
                note=f"SELL {fill_qty} {symbol} ({segment.value}) @ ₹{fill_price}",
                created_at=now_utc,
            )

        self._repo.tx_insert_execution(
            tx,
            execution_id=str(uuid.uuid4()),
            order_id=order_id,
            portfolio_id=portfolio["id"],
            user_id=user_id,
            symbol=symbol,
            side=side,
            fill_qty=fill_qty,
            reference_price=reference_price,
            fill_price=fill_price,
            slippage_cost=charges.slippage_cost,
            brokerage_fee=charges.brokerage,
            stt_fee=charges.stt,
            exchange_fee=charges.exchange_fee,
            sebi_fee=charges.sebi_fee,
            stamp_duty=charges.stamp_duty,
            gst_fee=charges.gst,
            total_charges=statutory_fees,
            realized_gross_pnl=realized_gross,
            realized_net_pnl=realized_net,
            data_source=data_source,
            data_freshness=data_freshness,
            executed_at=now_utc,
        )
        portfolio["cash_balance"] = new_cash
        return new_cash, realized_gross, realized_net

    @staticmethod
    def _assert_idempotency_parity(
        existing: OrderRecord,
        *,
        clean_symbol: str,
        eff_exchange: Exchange,
        req: OrderPlaceRequest,
    ) -> None:
        if (
            existing.symbol != clean_symbol
            or existing.exchange != eff_exchange
            or existing.side != req.side
            or existing.order_type != req.order_type
            or existing.quantity != _q4(req.quantity)
        ):
            raise ConflictError(
                f"Idempotency key '{req.idempotency_key}' was already used for a different order payload."
            )

    def place_order(self, user_id: str, req: OrderPlaceRequest) -> OrderRecord:
        """Place an idempotent paper order with atomic cash/position/ledger/journal updates."""
        _validate_order_request_prices(req)
        clean_symbol, _, _ = normalize_symbol(req.symbol, req.exchange)
        eff_exchange = resolve_exchange(req.symbol, req.exchange)

        existing = self._repo.get_order_by_idempotency(
            user_id, req.portfolio_id, req.idempotency_key
        )
        if existing is not None:
            self._assert_idempotency_parity(
                existing, clean_symbol=clean_symbol, eff_exchange=eff_exchange, req=req
            )
            return existing

        sector = get_sector(clean_symbol)

        quote = self._market.get_quote(clean_symbol, eff_exchange)
        now_utc = datetime.now(timezone.utc)

        strategy_id = req.strategy_id.strip() if req.strategy_id and req.strategy_id.strip() else None

        with self._repo.transaction() as tx:
            portfolio = self._repo.tx_lock_portfolio(tx, user_id, req.portfolio_id)

            existing_in_tx = self._repo.tx_get_order_by_idempotency(
                tx, user_id, req.portfolio_id, req.idempotency_key
            )
            if existing_in_tx is not None:
                self._assert_idempotency_parity(
                    existing_in_tx, clean_symbol=clean_symbol, eff_exchange=eff_exchange, req=req
                )
                return existing_in_tx

            if strategy_id is not None:
                self._repo.tx_verify_strategy(tx, user_id, strategy_id)

            eff_segment, charge_profile = _resolve_segment_and_profile(
                portfolio["charge_profile"], req
            )

            should_fill, fill_price, per_unit_slip = _evaluate_trigger_and_fill(
                order_type=req.order_type,
                side=req.side,
                quote_price=quote.last_price,
                limit_price=req.limit_price,
                stop_price=req.stop_price,
                slippage_bps=req.slippage_bps,
            )

            if not should_fill:
                fill_qty = ZERO_4DP
            elif req.max_fill_pct >= HUNDRED:
                fill_qty = _q4(req.quantity)
            else:
                fill_qty = _q4(req.quantity * req.max_fill_pct / HUNDRED)
                if fill_qty <= ZERO_4DP:
                    raise DomainValidationError(
                        "Requested max_fill_pct produces zero executable quantity."
                    )

            open_orders = self._repo.tx_list_open_orders(
                tx, user_id, req.portfolio_id, lock=True
            )
            reserved_cash, reserved_sells = self._compute_open_reservations(
                open_orders, portfolio["charge_profile"]
            )

            if req.side == OrderSide.BUY:
                available_cash = _q2(portfolio["cash_balance"] - reserved_cash)
                # Always validate funds against full requested quantity so partial fills never leave unfunded remainders
                check_qty = _q4(req.quantity)
                check_turnover = _q2(check_qty * fill_price)
                check_fees = statutory_charges_total(
                    calculate_order_charges(
                        check_turnover,
                        OrderSide.BUY,
                        charge_profile,
                        exchange=eff_exchange,
                    )
                )
                required_cash = _q2(check_turnover + check_fees)
                if available_cash < required_cash:
                    raise InsufficientFundsError(
                        f"Insufficient available cash: need ₹{required_cash:,.2f}, "
                        f"available ₹{available_cash:,.2f}."
                    )
            else:
                pos = self._repo.tx_get_position(
                    tx,
                    user_id,
                    req.portfolio_id,
                    clean_symbol,
                    eff_segment,
                    exchange=eff_exchange,
                    lock=True,
                )
                held_qty = pos["quantity"] if pos is not None else ZERO_4DP
                reserved_qty = reserved_sells.get(
                    (clean_symbol, eff_exchange.value, eff_segment.value), ZERO_4DP
                )
                available_qty = _q4(held_qty - reserved_qty)
                if available_qty < req.quantity:
                    raise InsufficientHoldingsError(
                        f"Insufficient {eff_exchange.value} {eff_segment.value} holdings for {clean_symbol}: "
                        f"need {req.quantity}, available {available_qty}."
                    )

            if fill_qty <= ZERO_4DP:
                status = OrderStatus.OPEN
            elif fill_qty >= _q4(req.quantity):
                status = OrderStatus.FILLED
            else:
                status = OrderStatus.PARTIAL

            # Once IOC fails to immediately execute, reject remaining unfilled balance cleanly
            if req.validity == "IOC" and status in (OrderStatus.OPEN, OrderStatus.PARTIAL):
                status = OrderStatus.CANCELLED if fill_qty > ZERO_4DP else OrderStatus.REJECTED

            order_id = str(uuid.uuid4())
            self._repo.tx_insert_order(
                tx,
                order_id=order_id,
                portfolio_id=req.portfolio_id,
                user_id=user_id,
                strategy_id=strategy_id,
                idempotency_key=req.idempotency_key,
                symbol=clean_symbol,
                exchange=eff_exchange,
                segment=eff_segment,
                side=req.side,
                order_type=req.order_type,
                quantity=req.quantity,
                filled_quantity=fill_qty,
                limit_price=req.limit_price,
                stop_price=req.stop_price,
                planned_sl=req.planned_sl,
                planned_target=req.planned_target,
                intended_holding_months=req.intended_holding_months,
                slippage_bps=req.slippage_bps,
                max_fill_pct=req.max_fill_pct,
                triggered=should_fill,
                validity=req.validity,
                order_mode=req.order_mode,
                status=status,
                rejection_reason=(
                    "Unfilled IOC order automatically expired."
                    if (req.validity == "IOC" and fill_qty <= ZERO_4DP)
                    else ""
                ),
                data_source=quote.source,
                data_freshness=quote.freshness_tier,
                now_utc=now_utc,
            )

            realized_net = ZERO_2DP
            pos_before_exit = (
                self._repo.tx_get_position(
                    tx,
                    user_id,
                    req.portfolio_id,
                    clean_symbol,
                    eff_segment,
                    exchange=eff_exchange,
                    lock=False,
                )
                if (fill_qty > ZERO_4DP and req.side == OrderSide.SELL)
                else None
            )

            if fill_qty > ZERO_4DP:
                _, _, realized_net = self._apply_execution_in_tx(
                    tx,
                    user_id=user_id,
                    portfolio=portfolio,
                    order_id=order_id,
                    symbol=clean_symbol,
                    exchange=eff_exchange,
                    segment=eff_segment,
                    sector=sector,
                    side=req.side,
                    charge_profile=charge_profile,
                    fill_qty=fill_qty,
                    reference_price=quote.last_price,
                    fill_price=fill_price,
                    per_unit_slippage=per_unit_slip,
                    planned_sl=req.planned_sl,
                    planned_target=req.planned_target,
                    intended_holding_months=req.intended_holding_months,
                    investment_thesis=req.thesis.strip() or req.entry_reason.strip(),
                    strategy_id=strategy_id,
                    data_source=quote.source,
                    data_freshness=quote.freshness_tier,
                    now_utc=now_utc,
                )

            if (
                req.thesis.strip()
                or req.entry_reason.strip()
                or req.exit_reason.strip()
                or req.risk_factors.strip()
                or req.market_conditions.strip()
                or req.intended_holding_months is not None
                or strategy_id is not None
                or bool(req.mistake_tags)
            ):
                r_mult: Optional[Decimal] = None
                if (
                    fill_qty > ZERO_4DP
                    and req.side == OrderSide.SELL
                    and pos_before_exit is not None
                ):
                    ref_sl = req.planned_sl or pos_before_exit.get("planned_sl")
                    entry_p = pos_before_exit["avg_entry_price"]
                    if ref_sl is not None and entry_p > ref_sl:
                        risk_amt = (entry_p - ref_sl) * fill_qty
                        if risk_amt > ZERO_4DP:
                            r_mult = _q2(realized_net / risk_amt)

                self._repo.tx_insert_journal_entry(
                    tx,
                    entry_id=str(uuid.uuid4()),
                    portfolio_id=req.portfolio_id,
                    user_id=user_id,
                    order_id=order_id,
                    strategy_id=strategy_id,
                    symbol=clean_symbol,
                    side=req.side,
                    entry_price=(
                        fill_price
                        if (fill_qty > ZERO_4DP and req.side == OrderSide.BUY)
                        else (
                            pos_before_exit["avg_entry_price"]
                            if pos_before_exit is not None
                            else None
                        )
                    ),
                    exit_price=(
                        fill_price
                        if (fill_qty > ZERO_4DP and req.side == OrderSide.SELL)
                        else None
                    ),
                    planned_sl=req.planned_sl,
                    planned_target=req.planned_target,
                    realized_net_pnl=(
                        realized_net
                        if (fill_qty > ZERO_4DP and req.side == OrderSide.SELL)
                        else None
                    ),
                    r_multiple=r_mult,
                    intended_holding_months=req.intended_holding_months,
                    conviction=req.conviction,
                    thesis=req.thesis.strip(),
                    entry_reason=req.entry_reason.strip(),
                    exit_reason=req.exit_reason.strip(),
                    risk_factors=req.risk_factors.strip(),
                    market_conditions=req.market_conditions.strip(),
                    exit_reflection="",
                    emotional_state=req.emotional_state,
                    mistake_tags=list(dict.fromkeys(t.strip() for t in req.mistake_tags if t.strip())),
                    screenshot_paths=[],
                    now_utc=now_utc,
                )

            return self._repo.tx_get_order(tx, user_id, order_id)

    def cancel_order(self, user_id: str, order_id: str) -> OrderRecord:
        """Cancel an OPEN or PARTIAL resting order."""
        now_utc = datetime.now(timezone.utc)
        with self._repo.transaction() as tx:
            order = self._repo.tx_get_order(tx, user_id, order_id, lock=True)
            if order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL):
                raise DomainValidationError(
                    f"Cannot cancel order in status {order.status.value}."
                )
            self._repo.tx_update_order_status(
                tx,
                user_id=user_id,
                order_id=order_id,
                filled_quantity=order.filled_quantity,
                status=OrderStatus.CANCELLED,
                rejection_reason="",
                now_utc=now_utc,
            )
            return self._repo.tx_get_order(tx, user_id, order_id)

    def modify_order(
        self, user_id: str, order_id: str, req: OrderModifyRequest
    ) -> OrderRecord:
        """Modify price/quantity/SL/target on an OPEN or PARTIAL resting order safely."""
        now_utc = datetime.now(timezone.utc)
        fields_set = req.model_fields_set
        with self._repo.transaction() as tx:
            order = self._repo.tx_get_order(tx, user_id, order_id, lock=True)
            if order.status not in (OrderStatus.OPEN, OrderStatus.PARTIAL):
                raise DomainValidationError(
                    f"Cannot modify order in status {order.status.value}."
                )
            portfolio = self._repo.tx_lock_portfolio(tx, user_id, order.portfolio_id)

            new_qty = _q4(req.quantity) if ("quantity" in fields_set and req.quantity is not None) else order.quantity
            if new_qty <= order.filled_quantity:
                raise DomainValidationError(
                    f"Modified quantity ({new_qty}) must exceed already filled quantity ({order.filled_quantity})."
                )
            new_limit = req.limit_price if "limit_price" in fields_set else order.limit_price
            new_stop = req.stop_price if "stop_price" in fields_set else order.stop_price
            new_sl = req.planned_sl if "planned_sl" in fields_set else order.planned_sl
            new_target = req.planned_target if "planned_target" in fields_set else order.planned_target

            temp_preview = OrderModifyRequest(
                quantity=new_qty,
                limit_price=new_limit,
                stop_price=new_stop,
                planned_sl=new_sl,
                planned_target=new_target,
            )
            _validate_order_request_prices(
                temp_preview, order_type=order.order_type, side=order.side
            )

            open_orders = self._repo.tx_list_open_orders(
                tx, user_id, order.portfolio_id, lock=True
            )
            reserved_cash, reserved_sells = self._compute_open_reservations(
                open_orders,
                portfolio["charge_profile"],
                exclude_order_id=order.id,
            )
            rem_qty = _q4(new_qty - order.filled_quantity)
            if order.side == OrderSide.BUY:
                ref_price = new_limit
                if ref_price is None and new_stop is not None:
                    ref_price, _ = apply_slippage(new_stop, OrderSide.BUY, order.slippage_bps)
                if ref_price is None and order.executions:
                    ref_price = order.executions[-1].fill_price
                if ref_price is not None and ref_price > ZERO_4DP:
                    profile = _SEGMENT_TO_PROFILE[order.segment]
                    turnover = _q2(rem_qty * ref_price)
                    fees = statutory_charges_total(
                        calculate_order_charges(
                            turnover, OrderSide.BUY, profile, exchange=order.exchange
                        )
                    )
                    need_cash = _q2(turnover + fees)
                    avail = _q2(portfolio["cash_balance"] - reserved_cash)
                    if avail < need_cash:
                        raise InsufficientFundsError(
                            f"Insufficient available cash for modification: need ₹{need_cash:,.2f}, available ₹{avail:,.2f}."
                        )
            else:
                pos = self._repo.tx_get_position(
                    tx,
                    user_id,
                    order.portfolio_id,
                    order.symbol,
                    order.segment,
                    exchange=order.exchange,
                    lock=True,
                )
                held = pos["quantity"] if pos is not None else ZERO_4DP
                res_sell = reserved_sells.get(
                    (order.symbol, order.exchange.value, order.segment.value), ZERO_4DP
                )
                avail_qty = _q4(held - res_sell)
                if avail_qty < rem_qty:
                    raise InsufficientHoldingsError(
                        f"Insufficient {order.exchange.value} {order.segment.value} holdings: need {rem_qty}, available {avail_qty}."
                    )

            self._repo.tx_update_order_fields(
                tx,
                user_id=user_id,
                order_id=order_id,
                quantity=new_qty,
                limit_price=new_limit,
                stop_price=new_stop,
                planned_sl=new_sl,
                planned_target=new_target,
                now_utc=now_utc,
            )
            return self._repo.tx_get_order(tx, user_id, order_id)

    def update_position_meta(
        self,
        user_id: str,
        portfolio_id: str,
        position_id: str,
        req: PositionUpdateRequest,
    ) -> PositionView:
        """Update SL/Target/Thesis/Horizon on an active holding and return marked view."""
        self._repo.update_position_meta(user_id, portfolio_id, position_id, req)
        _, positions, _ = self.build_portfolio_summary(user_id, portfolio_id)
        for pv in positions:
            if pv.id == position_id:
                return pv
        raise NotFoundError(f"Position {position_id} not found.")

    def process_resting_orders(
        self,
        user_id: str,
        portfolio_id: Optional[str] = None,
        *,
        slippage_bps: Optional[Decimal] = None,
    ) -> list[OrderRecord]:
        """Evaluate OPEN/PARTIAL resting orders (and BRACKET/COVER OCO triggers) against live quotes."""
        if portfolio_id is not None:
            portfolio_ids = [self._repo.get_portfolio(user_id, portfolio_id)["id"]]
        else:
            portfolio_ids = [p["id"] for p in self._repo.list_portfolios(user_id)]

        updated_records: list[OrderRecord] = []

        for pid in portfolio_ids:
            all_orders = self._repo.list_orders(user_id, portfolio_id=pid)
            open_snapshot = [
                o for o in all_orders if o.status in (OrderStatus.OPEN, OrderStatus.PARTIAL)
            ]
            # Check open positions tied to FILLED BRACKET/COVER orders
            positions = self._repo.list_positions(user_id, pid)
            bracket_keys: dict[tuple[str, str, str], OrderRecord] = {}
            for ord_item in all_orders:
                if (
                    ord_item.side == OrderSide.BUY
                    and ord_item.status == OrderStatus.FILLED
                    and ord_item.order_mode in ("BRACKET", "COVER")
                ):
                    k = (ord_item.symbol, ord_item.exchange.value, ord_item.segment.value)
                    bracket_keys[k] = ord_item

            bracket_positions = [
                pos
                for pos in positions
                if (pos["symbol"], Exchange(pos["exchange"]).value, Segment(pos["segment"]).value)
                in bracket_keys
                and (pos.get("planned_sl") is not None or pos.get("planned_target") is not None)
            ]
            if not open_snapshot and not bracket_positions:
                continue

            quote_targets = [
                (order.symbol, order.exchange) for order in open_snapshot
            ] + [
                (str(pos["symbol"]), Exchange(pos["exchange"])) for pos in bracket_positions
            ]
            quotes = self._market.get_quotes_batch(quote_targets)

            now_utc = datetime.now(timezone.utc)
            updated_ids: list[str] = []

            with self._repo.transaction() as tx:
                portfolio = self._repo.tx_lock_portfolio(tx, user_id, pid)
                open_orders = self._repo.tx_list_open_orders(
                    tx, user_id, pid, lock=True
                )

                for order in open_orders:
                    rem_qty = _q4(order.quantity - order.filled_quantity)
                    if rem_qty <= ZERO_4DP:
                        continue

                    quote = quotes.get((order.symbol, order.exchange.value))
                    if quote is None:
                        continue

                    eff_slippage = (
                        slippage_bps if slippage_bps is not None else order.slippage_bps
                    )
                    if (
                        order.order_type == OrderType.MARKET
                        and order.status == OrderStatus.PARTIAL
                    ):
                        triggered = True
                        fill_price, per_unit_slip = apply_slippage(
                            quote.last_price, order.side, eff_slippage
                        )
                    else:
                        triggered, fill_price, per_unit_slip = _evaluate_trigger_and_fill(
                            order_type=order.order_type,
                            side=order.side,
                            quote_price=quote.last_price,
                            limit_price=order.limit_price,
                            stop_price=order.stop_price,
                            slippage_bps=eff_slippage,
                            already_triggered=order.triggered,
                        )

                    # Track two-stage stop trigger even if STOP_LIMIT gaps beyond limit
                    if (
                        not triggered
                        and not order.triggered
                        and order.stop_price is not None
                        and order.order_type in (OrderType.STOP, OrderType.STOP_LIMIT)
                    ):
                        crossed_stop = (
                            quote.last_price >= order.stop_price
                            if order.side == OrderSide.BUY
                            else quote.last_price <= order.stop_price
                        )
                        if crossed_stop:
                            self._repo.tx_update_order_status(
                                tx,
                                user_id=user_id,
                                order_id=order.id,
                                filled_quantity=order.filled_quantity,
                                status=order.status,
                                rejection_reason="",
                                now_utc=now_utc,
                                triggered=True,
                            )

                    if not triggered:
                        continue

                    charge_profile = _SEGMENT_TO_PROFILE[order.segment]
                    try:
                        self._apply_execution_in_tx(
                            tx,
                            user_id=user_id,
                            portfolio=portfolio,
                            order_id=order.id,
                            symbol=order.symbol,
                            exchange=order.exchange,
                            segment=order.segment,
                            sector=get_sector(order.symbol),
                            side=order.side,
                            charge_profile=charge_profile,
                            fill_qty=rem_qty,
                            reference_price=quote.last_price,
                            fill_price=fill_price,
                            per_unit_slippage=per_unit_slip,
                            planned_sl=order.planned_sl,
                            planned_target=order.planned_target,
                            intended_holding_months=order.intended_holding_months,
                            strategy_id=order.strategy_id,
                            data_source=quote.source,
                            data_freshness=quote.freshness_tier,
                            now_utc=now_utc,
                        )
                        self._repo.tx_update_order_status(
                            tx,
                            user_id=user_id,
                            order_id=order.id,
                            filled_quantity=_q4(order.quantity),
                            status=OrderStatus.FILLED,
                            rejection_reason="",
                            now_utc=now_utc,
                            triggered=True,
                        )
                        updated_ids.append(order.id)
                    except (InsufficientFundsError, InsufficientHoldingsError) as exc:
                        # Preserve partial execution record: cancel unfilled remainder instead of overwriting PARTIAL to REJECTED
                        next_status = (
                            OrderStatus.CANCELLED
                            if order.filled_quantity > ZERO_4DP
                            else OrderStatus.REJECTED
                        )
                        self._repo.tx_update_order_status(
                            tx,
                            user_id=user_id,
                            order_id=order.id,
                            filled_quantity=order.filled_quantity,
                            status=next_status,
                            rejection_reason=str(exc),
                            now_utc=now_utc,
                        )
                        updated_ids.append(order.id)

                # Evaluate active BRACKET / COVER auto SL/Target triggers
                for bp in bracket_positions:
                    b_exch = Exchange(bp["exchange"])
                    b_seg = Segment(bp["segment"])
                    b_sym = str(bp["symbol"])
                    parent_ord = bracket_keys.get((b_sym, b_exch.value, b_seg.value))
                    q = quotes.get((b_sym, b_exch.value))
                    if parent_ord is None or q is None:
                        continue
                    live_pos = self._repo.tx_get_position(
                        tx, user_id, pid, b_sym, b_seg, exchange=b_exch, lock=True
                    )
                    if live_pos is None or live_pos["quantity"] <= ZERO_4DP:
                        continue
                    sl_val = live_pos.get("planned_sl")
                    tgt_val = live_pos.get("planned_target")
                    trigger_reason: Optional[str] = None
                    if sl_val is not None and q.last_price <= sl_val:
                        trigger_reason = f"AUTO_BRACKET_SL triggered @ ₹{q.last_price}"
                    elif (
                        parent_ord.order_mode == "BRACKET"
                        and tgt_val is not None
                        and q.last_price >= tgt_val
                    ):
                        trigger_reason = f"AUTO_BRACKET_TARGET triggered @ ₹{q.last_price}"
                    if trigger_reason is None:
                        continue

                    exit_qty = live_pos["quantity"]
                    exit_fill, per_unit_slip = apply_slippage(
                        q.last_price, OrderSide.SELL, parent_ord.slippage_bps
                    )
                    auto_oid = str(uuid.uuid4())
                    self._repo.tx_insert_order(
                        tx,
                        order_id=auto_oid,
                        portfolio_id=pid,
                        user_id=user_id,
                        strategy_id=live_pos.get("strategy_id"),
                        idempotency_key=f"auto-oco-{auto_oid}",
                        symbol=b_sym,
                        exchange=b_exch,
                        segment=b_seg,
                        side=OrderSide.SELL,
                        order_type=OrderType.MARKET,
                        quantity=exit_qty,
                        filled_quantity=exit_qty,
                        limit_price=None,
                        stop_price=sl_val,
                        planned_sl=sl_val,
                        planned_target=tgt_val,
                        intended_holding_months=live_pos.get("intended_holding_months"),
                        slippage_bps=parent_ord.slippage_bps,
                        max_fill_pct=HUNDRED,
                        triggered=True,
                        validity="DAY",
                        order_mode=parent_ord.order_mode,
                        status=OrderStatus.FILLED,
                        rejection_reason=trigger_reason,
                        data_source=q.source,
                        data_freshness=q.freshness_tier,
                        now_utc=now_utc,
                    )
                    try:
                        self._apply_execution_in_tx(
                            tx,
                            user_id=user_id,
                            portfolio=portfolio,
                            order_id=auto_oid,
                            symbol=b_sym,
                            exchange=b_exch,
                            segment=b_seg,
                            sector=get_sector(b_sym),
                            side=OrderSide.SELL,
                            charge_profile=_SEGMENT_TO_PROFILE[b_seg],
                            fill_qty=exit_qty,
                            reference_price=q.last_price,
                            fill_price=exit_fill,
                            per_unit_slippage=per_unit_slip,
                            planned_sl=sl_val,
                            planned_target=tgt_val,
                            strategy_id=live_pos.get("strategy_id"),
                            data_source=q.source,
                            data_freshness=q.freshness_tier,
                            now_utc=now_utc,
                        )
                        updated_ids.append(auto_oid)
                    except (InsufficientFundsError, InsufficientHoldingsError):
                        pass

                for oid in updated_ids:
                    updated_records.append(self._repo.tx_get_order(tx, user_id, oid))

        return updated_records

    def build_portfolio_analytics(
        self,
        user_id: str,
        portfolio_id: str,
        *,
        ai_insights: Sequence[str] = (),
    ) -> PortfolioAnalyticsResponse:
        """Compute quantitative KPIs, equity curve, sector exposure, and strategy/mistake attribution."""
        portfolio = self._repo.get_portfolio(user_id, portfolio_id)
        summary, position_views, _ = self.build_portfolio_summary(
            user_id, portfolio_id
        )
        all_executions = self._repo.list_executions(user_id, portfolio_id)
        latest_reset_at = self._repo.get_latest_reset_at(user_id, portfolio_id)
        executions = [
            ex
            for ex in all_executions
            if latest_reset_at is None or ex["executed_at"] > latest_reset_at
        ]
        raw_orders = self._repo.list_raw_orders(user_id, portfolio_id)
        journal_entries = self._repo.list_journal_entries(
            user_id, portfolio_id=portfolio_id
        )
        strategy_names = {s.id: s.name for s in self._repo.list_strategies(user_id)}
        funds_agg = self._repo.get_funds_aggregates(
            user_id, portfolio_id, since=latest_reset_at
        )

        sell_executions = [
            ex for ex in executions if ex["side"] == OrderSide.SELL
        ]
        trade_pnls = [ex["realized_net_pnl"] for ex in sell_executions]
        total_costs_list = [ex["total_charges"] for ex in executions]

        # Build chronological equity curve from portfolio creation/latest reset + execution checkpoints + live MTM
        ledger_items = [
            item
            for item in reversed(self._repo.list_funds_ledger(user_id, portfolio_id, limit=1000))
            if latest_reset_at is None or item.created_at > latest_reset_at
        ]

        start_ts = latest_reset_at if latest_reset_at is not None else portfolio["created_at"]
        running_cash = portfolio["initial_capital"]
        open_qty: dict[str, Decimal] = {}
        last_price_by_sym: dict[str, Decimal] = {}
        equity_series: list[tuple[datetime, Decimal]] = [
            (start_ts, _q2(portfolio["initial_capital"]))
        ]
        # Cash-flow-neutral Time-Weighted Return (TWR) NAV series so deposits/withdrawals never distort Sharpe/drawdown
        twr_nav = portfolio["initial_capital"]
        twr_series: list[tuple[datetime, Decimal]] = [(start_ts, _q2(twr_nav))]

        events: list[tuple[datetime, str, Any]] = []
        for item in ledger_items:
            if item.entry_type in ("DEPOSIT", "WITHDRAW"):
                events.append((item.created_at, "LEDGER", item))
        for ex in executions:
            events.append((ex["executed_at"], "EXEC", ex))
        events.sort(key=lambda ev: ev[0])

        order_map: dict[str, dict[str, Any]] = {o["id"]: o for o in raw_orders}

        for ts, kind, obj in events:
            open_mv_before = sum(
                (
                    _q2(qty * last_price_by_sym.get(sym, ZERO_4DP))
                    for sym, qty in open_qty.items()
                ),
                ZERO_2DP,
            )
            eq_before = _q2(running_cash + open_mv_before)

            if kind == "LEDGER":
                if obj.entry_type == "DEPOSIT":
                    running_cash = _q2(running_cash + obj.amount)
                else:
                    running_cash = _q2(running_cash - obj.amount)
                open_mv_after = open_mv_before
                eq_after = _q2(running_cash + open_mv_after)
                equity_series.append((ts, eq_after))
                # Do not scale TWR NAV on external cash flows
                twr_series.append((ts, _q2(twr_nav)))
            else:
                ord_meta = order_map.get(obj["order_id"], {})
                sym_ex_key = f"{obj['symbol']}:{ord_meta.get('exchange', 'NSE')}:{ord_meta.get('segment', 'CNC')}"
                last_price_by_sym[sym_ex_key] = obj["fill_price"]
                turnover = _q2(obj["fill_qty"] * obj["fill_price"])
                if obj["side"] == OrderSide.BUY:
                    running_cash = _q2(running_cash - turnover - obj["total_charges"])
                    open_qty[sym_ex_key] = _q4(open_qty.get(sym_ex_key, ZERO_4DP) + obj["fill_qty"])
                else:
                    running_cash = _q2(running_cash + turnover - obj["total_charges"])
                    rem = _q4(open_qty.get(sym_ex_key, ZERO_4DP) - obj["fill_qty"])
                    if rem <= ZERO_4DP:
                        open_qty.pop(sym_ex_key, None)
                    else:
                        open_qty[sym_ex_key] = rem

                open_mv_after = sum(
                    (
                        _q2(qty * last_price_by_sym.get(sym, ZERO_4DP))
                        for sym, qty in open_qty.items()
                    ),
                    ZERO_2DP,
                )
                eq_after = _q2(running_cash + open_mv_after)
                equity_series.append((ts, eq_after))
                if eq_before > ZERO_2DP:
                    twr_nav = _q2(twr_nav * (eq_after / eq_before))
                twr_series.append((ts, _q2(twr_nav)))

        now_utc = datetime.now(timezone.utc)
        last_recorded_eq = equity_series[-1][1] if equity_series else portfolio["initial_capital"]
        if not equity_series or now_utc >= equity_series[-1][0]:
            equity_series.append((now_utc, summary.net_equity))
            if last_recorded_eq > ZERO_2DP:
                twr_nav = _q2(twr_nav * (summary.net_equity / last_recorded_eq))
            twr_series.append((now_utc, _q2(twr_nav)))

        effective_initial = (
            portfolio["initial_capital"]
            + funds_agg["deposits"]
            - funds_agg["withdrawals"]
        )
        if effective_initial <= ZERO_2DP:
            effective_initial = portfolio["initial_capital"]

        _, equity_curve = compute_performance_metrics(
            trade_pnls=trade_pnls,
            total_costs_list=total_costs_list,
            initial_capital=effective_initial,
            equity_series=equity_series,
            timeframe="1d",
        )
        metrics, _ = compute_performance_metrics(
            trade_pnls=trade_pnls,
            total_costs_list=total_costs_list,
            initial_capital=portfolio["initial_capital"],
            equity_series=twr_series,
            timeframe="1d",
        )

        sector_exposure: dict[str, Decimal] = {}
        asset_allocation: dict[str, Decimal] = {}
        if summary.net_equity > ZERO_2DP:
            sector_mv: dict[str, Decimal] = {}
            for pv in position_views:
                sector_mv[pv.sector] = sector_mv.get(pv.sector, ZERO_2DP) + pv.market_value
            for sec, mv in sorted(sector_mv.items()):
                sector_exposure[sec] = _q2((mv / summary.net_equity) * HUNDRED)

            eq_pct = _q2((summary.market_value / summary.net_equity) * HUNDRED)
            res_pct = _q2((summary.reserved_cash / summary.net_equity) * HUNDRED)
            free_cash_pct = max(ZERO_2DP, _q2(HUNDRED - eq_pct - res_pct))
            asset_allocation = {
                "Equity Holdings": eq_pct,
                "Free Virtual Cash": free_cash_pct,
                "Reserved Order Cash": res_pct,
            }

        current_streak, max_streak = detect_consecutive_losses(trade_pnls)

        order_strategy_map: dict[str, Optional[str]] = {
            o["id"]: o["strategy_id"] for o in raw_orders
        }
        for je in journal_entries:
            if je.order_id and je.strategy_id and not order_strategy_map.get(je.order_id):
                order_strategy_map[je.order_id] = je.strategy_id

        # Propagate BUY strategy_id onto SELL closes lacking explicit strategy_id
        active_strat_by_key: dict[tuple[str, str, str], Optional[str]] = {}
        for ex in sorted(executions, key=lambda e: e["executed_at"]):
            ord_meta = order_map.get(ex["order_id"], {})
            key = (ex["symbol"], str(ord_meta.get("exchange", "NSE")), str(ord_meta.get("segment", "CNC")))
            sid = order_strategy_map.get(ex["order_id"])
            if ex["side"] == OrderSide.BUY:
                if sid:
                    active_strat_by_key[key] = sid
            elif not sid and active_strat_by_key.get(key):
                order_strategy_map[ex["order_id"]] = active_strat_by_key[key]

        strat_buckets: dict[str, list[Decimal]] = {}
        for ex in sell_executions:
            sid = order_strategy_map.get(ex["order_id"]) or "UNASSIGNED"
            strat_buckets.setdefault(sid, []).append(ex["realized_net_pnl"])

        strategy_attribution: list[dict[str, Any]] = []
        for sid, pnls in strat_buckets.items():
            wins = sum(1 for p in pnls if p > ZERO_2DP)
            cnt = len(pnls)
            wr = _q2((Decimal(wins) / Decimal(cnt)) * HUNDRED) if cnt else ZERO_2DP
            strategy_attribution.append(
                {
                    "strategy_id": None if sid == "UNASSIGNED" else sid,
                    "strategy_name": (
                        "Unassigned"
                        if sid == "UNASSIGNED"
                        else strategy_names.get(sid, "Deleted Strategy")
                    ),
                    "trades": cnt,
                    "wins": wins,
                    "win_rate_pct": float(wr),
                    "net_pnl": float(_q2(sum(pnls, ZERO_2DP))),
                }
            )
        strategy_attribution.sort(key=lambda item: (-item["net_pnl"], -item["trades"]))

        order_pnl_map: dict[str, Decimal] = {}
        for ex in sell_executions:
            order_pnl_map[ex["order_id"]] = _q2(
                order_pnl_map.get(ex["order_id"], ZERO_2DP) + ex["realized_net_pnl"]
            )

        mistake_buckets: dict[str, list[Decimal]] = {}
        for je in journal_entries:
            if not je.mistake_tags:
                continue
            pnl = (
                je.realized_net_pnl
                if je.realized_net_pnl is not None
                else (
                    order_pnl_map.get(je.order_id, ZERO_2DP)
                    if je.order_id
                    else ZERO_2DP
                )
            )
            for tag in je.mistake_tags:
                mistake_buckets.setdefault(tag, []).append(pnl)

        mistake_cost_breakdown: list[dict[str, Any]] = []
        for tag, pnls in mistake_buckets.items():
            net_sum = _q2(sum(pnls, ZERO_2DP))
            cost_inr = _q2(sum((abs(p) for p in pnls if p < ZERO_2DP), ZERO_2DP))
            mistake_cost_breakdown.append(
                {
                    "mistake_tag": tag,
                    "occurrences": len(pnls),
                    "net_pnl": float(net_sum),
                    "cost_inr": float(cost_inr),
                }
            )
        mistake_cost_breakdown.sort(
            key=lambda item: (-item["cost_inr"], -item["occurrences"], item["mistake_tag"])
        )

        stock_buckets: dict[str, list[Decimal]] = {}
        dow_buckets: dict[int, list[Decimal]] = {i: [] for i in range(5)}
        for ex in sell_executions:
            sym_key = str(ex["symbol"])
            stock_buckets.setdefault(sym_key, []).append(ex["realized_net_pnl"])
            wd = ex["executed_at"].astimezone(IST).weekday()
            if wd in dow_buckets:
                dow_buckets[wd].append(ex["realized_net_pnl"])

        stock_attribution: list[dict[str, Any]] = []
        for sym_key, pnls in stock_buckets.items():
            wins = sum(1 for p in pnls if p > ZERO_2DP)
            cnt = len(pnls)
            wr = _q2((Decimal(wins) / Decimal(cnt)) * HUNDRED) if cnt else ZERO_2DP
            entry_meta = get_catalog_entry(sym_key)
            stock_attribution.append(
                {
                    "symbol": sym_key,
                    "company_name": entry_meta.company_name if entry_meta else sym_key,
                    "trades": cnt,
                    "wins": wins,
                    "win_rate_pct": float(wr),
                    "net_pnl": float(_q2(sum(pnls, ZERO_2DP))),
                }
            )
        stock_attribution.sort(key=lambda item: (-item["net_pnl"], -item["trades"]))

        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri"]
        day_of_week_attribution: list[dict[str, Any]] = []
        for idx, day_label in enumerate(day_names):
            pnls = dow_buckets[idx]
            cnt = len(pnls)
            wins = sum(1 for p in pnls if p > ZERO_2DP)
            wr = _q2((Decimal(wins) / Decimal(cnt)) * HUNDRED) if cnt else ZERO_2DP
            day_of_week_attribution.append(
                {
                    "day": day_label,
                    "trades": cnt,
                    "wins": wins,
                    "win_rate_pct": float(wr),
                    "net_pnl": float(_q2(sum(pnls, ZERO_2DP))),
                }
            )

        return PortfolioAnalyticsResponse(
            portfolio_id=portfolio_id,
            metrics=metrics,
            equity_curve=equity_curve,
            sector_exposure=sector_exposure,
            asset_allocation=asset_allocation,
            consecutive_losses=current_streak,
            max_consecutive_losses=max_streak,
            strategy_attribution=strategy_attribution,
            stock_attribution=stock_attribution,
            day_of_week_attribution=day_of_week_attribution,
            mistake_cost_breakdown=mistake_cost_breakdown,
            ai_insights=list(ai_insights),
        )

    def get_trade_history(
        self,
        user_id: str,
        portfolio_id: str,
        *,
        symbol: Optional[str] = None,
        exact_symbol: bool = False,
        side: Optional[OrderSide] = None,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        sort_by: str = "executed_at",
        sort_dir: str = "desc",
    ) -> TradeHistoryResponse:
        # Replay full portfolio execution ledger chronologically across RESET boundaries
        all_rows = self._repo.get_trade_history_rows(
            user_id,
            portfolio_id,
            symbol=symbol,
            exact_symbol=exact_symbol,
            limit=50000,
        )
        reset_points = self._repo.get_reset_timestamps(user_id, portfolio_id)
        reset_idx = 0
        lot_state: dict[tuple[str, str, str], dict[str, Any]] = {}
        derived_by_trade_id: dict[str, dict[str, Any]] = {}
        for row in sorted(all_rows, key=lambda r: r["executed_at"]):
            ex_dt = row["executed_at"]
            while reset_idx < len(reset_points) and ex_dt > reset_points[reset_idx]:
                lot_state.clear()
                reset_idx += 1

            lot_key = (
                str(row["symbol"]),
                Exchange(row["exchange"]).value,
                Segment(row["segment"]).value,
            )
            state = lot_state.setdefault(
                lot_key,
                {
                    "qty": ZERO_4DP,
                    "cost": ZERO_2DP,
                    "opened_at": None,
                },
            )
            ex_qty = row["quantity"]
            ex_px = row["execution_price"]

            if row["side"] == OrderSide.BUY:
                if state["qty"] <= ZERO_4DP:
                    state["opened_at"] = ex_dt
                lot_cost = _q2(ex_qty * ex_px)
                state["cost"] = _q2(state["cost"] + lot_cost)
                state["qty"] = _q4(state["qty"] + ex_qty)
                derived_by_trade_id[row["trade_id"]] = {
                    "entry_price": ex_px,
                    "exit_price": None,
                    "invested_value": lot_cost,
                    "exit_value": ZERO_2DP,
                    "pnl_pct": None,
                    "entry_at": ex_dt,
                    "holding_days": None,
                    "holding_period_label": "",
                }
            else:
                held_qty = state["qty"]
                avg_entry = _q4(state["cost"] / held_qty) if held_qty > ZERO_4DP else ZERO_4DP
                sold_cost = _q2(avg_entry * ex_qty) if avg_entry > ZERO_4DP else ZERO_2DP
                exit_val = _q2(ex_qty * ex_px)
                entry_dt = state["opened_at"] or ex_dt
                hold_days = max(
                    0,
                    (ex_dt.astimezone(IST).date() - entry_dt.astimezone(IST).date()).days,
                )
                if hold_days == 0:
                    hold_label = "Same day (0d)"
                elif hold_days == 1:
                    hold_label = "1 day"
                elif hold_days >= 30:
                    hold_label = f"{hold_days / 30:.1f} mo ({hold_days}d)"
                else:
                    hold_label = f"{hold_days} days"

                pnl_pct = (
                    _q2((row["realized_net_pnl"] / sold_cost) * HUNDRED)
                    if sold_cost > ZERO_2DP
                    else ZERO_2DP
                )
                derived_by_trade_id[row["trade_id"]] = {
                    "entry_price": avg_entry if avg_entry > ZERO_4DP else None,
                    "exit_price": ex_px,
                    "invested_value": sold_cost,
                    "exit_value": exit_val,
                    "pnl_pct": pnl_pct,
                    "entry_at": entry_dt,
                    "holding_days": hold_days,
                    "holding_period_label": hold_label,
                }
                rem_qty = _q4(held_qty - ex_qty)
                if rem_qty <= ZERO_4DP:
                    state["qty"] = ZERO_4DP
                    state["cost"] = ZERO_2DP
                    state["opened_at"] = None
                else:
                    state["qty"] = rem_qty
                    state["cost"] = _q2(rem_qty * avg_entry)

        rows = self._repo.get_trade_history_rows(
            user_id,
            portfolio_id,
            symbol=symbol,
            exact_symbol=exact_symbol,
            side=side,
            date_from=date_from,
            date_to=date_to,
            limit=50000,
        )
        trades: list[TradeHistoryItem] = []
        monthly_map: dict[str, dict[str, Any]] = {}
        yearly_map: dict[str, dict[str, Any]] = {}
        total_realized_pnl = ZERO_2DP
        total_gain_inr = ZERO_2DP
        total_loss_inr = ZERO_2DP
        total_closed_invested = ZERO_2DP
        total_charges = ZERO_2DP
        closed_trades_count = 0
        winning_trades_count = 0
        losing_trades_count = 0
        holding_days_sum = 0

        for row in rows:
            entry_meta = get_catalog_entry(row["symbol"])
            stock_name = entry_meta.company_name if entry_meta is not None else row["symbol"]
            extra = derived_by_trade_id.get(row["trade_id"], {})
            item = TradeHistoryItem(
                trade_id=row["trade_id"],
                order_id=row["order_id"],
                portfolio_id=row["portfolio_id"],
                stock_name=stock_name,
                symbol=row["symbol"],
                exchange=row["exchange"],
                segment=row["segment"],
                side=row["side"],
                order_type=row["order_type"],
                quantity=row["quantity"],
                execution_price=row["execution_price"],
                reference_price=row["reference_price"],
                entry_price=extra.get("entry_price"),
                exit_price=extra.get("exit_price"),
                invested_value=extra.get("invested_value", ZERO_2DP),
                exit_value=extra.get("exit_value", ZERO_2DP),
                slippage_cost=row["slippage_cost"],
                charges=row["charges"],
                realized_gross_pnl=row["realized_gross_pnl"],
                realized_net_pnl=row["realized_net_pnl"],
                pnl_pct=extra.get("pnl_pct"),
                entry_at=extra.get("entry_at"),
                holding_days=extra.get("holding_days"),
                holding_period_label=str(extra.get("holding_period_label") or ""),
                strategy_id=row["strategy_id"],
                strategy_name=row["strategy_name"],
                journal_id=row["journal_id"],
                notes=row["notes"],
                intended_holding_months=row["intended_holding_months"],
                data_source=row["data_source"],
                data_freshness=row["data_freshness"],
                executed_at=row["executed_at"],
            )
            trades.append(item)
            total_realized_pnl = _q2(total_realized_pnl + item.realized_net_pnl)
            total_charges = _q2(total_charges + item.charges)
            if item.side == OrderSide.SELL:
                closed_trades_count += 1
                total_closed_invested = _q2(total_closed_invested + item.invested_value)
                holding_days_sum += int(item.holding_days or 0)
                if item.realized_net_pnl > ZERO_2DP:
                    winning_trades_count += 1
                    total_gain_inr = _q2(total_gain_inr + item.realized_net_pnl)
                elif item.realized_net_pnl < ZERO_2DP:
                    losing_trades_count += 1
                    total_loss_inr = _q2(total_loss_inr + abs(item.realized_net_pnl))

            ist_dt = item.executed_at.astimezone(IST)
            month_key = ist_dt.strftime("%Y-%m")
            year_key = ist_dt.strftime("%Y")
            turnover = _q2(item.quantity * item.execution_price)
            for bucket_map, pkey in ((monthly_map, month_key), (yearly_map, year_key)):
                b = bucket_map.setdefault(
                    pkey,
                    {
                        "period": pkey,
                        "trades": 0,
                        "buy_trades": 0,
                        "sell_trades": 0,
                        "winning_exits": 0,
                        "losing_exits": 0,
                        "total_turnover": ZERO_2DP,
                        "total_charges": ZERO_2DP,
                        "realized_net_pnl": ZERO_2DP,
                    },
                )
                b["trades"] += 1
                if item.side == OrderSide.BUY:
                    b["buy_trades"] += 1
                else:
                    b["sell_trades"] += 1
                    if item.realized_net_pnl > ZERO_2DP:
                        b["winning_exits"] += 1
                    elif item.realized_net_pnl < ZERO_2DP:
                        b["losing_exits"] += 1
                b["total_turnover"] = _q2(b["total_turnover"] + turnover)
                b["total_charges"] = _q2(b["total_charges"] + item.charges)
                b["realized_net_pnl"] = _q2(b["realized_net_pnl"] + item.realized_net_pnl)

        reverse = sort_dir.strip().lower() != "asc"
        key_fn_map = {
            "executed_at": lambda t: t.executed_at,
            "realized_net_pnl": lambda t: t.realized_net_pnl,
            "pnl_pct": lambda t: t.pnl_pct if t.pnl_pct is not None else Decimal("-999999"),
            "holding_days": lambda t: t.holding_days if t.holding_days is not None else -1,
            "execution_price": lambda t: t.execution_price,
            "quantity": lambda t: t.quantity,
            "symbol": lambda t: t.symbol,
        }
        key_fn = key_fn_map.get(sort_by, key_fn_map["executed_at"])
        trades.sort(key=key_fn, reverse=reverse)

        win_rate_pct = (
            _q2((Decimal(winning_trades_count) / Decimal(closed_trades_count)) * HUNDRED)
            if closed_trades_count > 0
            else ZERO_2DP
        )
        overall_return_pct = (
            _q2((total_realized_pnl / total_closed_invested) * HUNDRED)
            if total_closed_invested > ZERO_2DP
            else ZERO_2DP
        )
        avg_holding_days = (
            Decimal(str(round(holding_days_sum / closed_trades_count, 1)))
            if closed_trades_count > 0
            else Decimal("0.0")
        )

        monthly_summaries = [
            PeriodPnlSummary(**monthly_map[k])
            for k in sorted(monthly_map.keys(), reverse=True)
        ]
        yearly_summaries = [
            PeriodPnlSummary(**yearly_map[k])
            for k in sorted(yearly_map.keys(), reverse=True)
        ]
        return TradeHistoryResponse(
            portfolio_id=portfolio_id,
            total_count=len(trades),
            closed_trades_count=closed_trades_count,
            winning_trades_count=winning_trades_count,
            losing_trades_count=losing_trades_count,
            win_rate_pct=win_rate_pct,
            avg_holding_days=avg_holding_days,
            total_gain_inr=total_gain_inr,
            total_loss_inr=total_loss_inr,
            total_realized_pnl=total_realized_pnl,
            overall_return_pct=overall_return_pct,
            total_charges=total_charges,
            trades=trades,
            monthly_summaries=monthly_summaries,
            yearly_summaries=yearly_summaries,
        )

    def reset_portfolio(
        self, user_id: str, portfolio_id: str, req: PortfolioResetRequest
    ) -> PortfolioResetResponse:
        if req.confirm_text.strip().upper() != "RESET":
            raise DomainValidationError(
                "Type RESET in confirm_text to confirm resetting this virtual portfolio."
            )
        counts = self._repo.reset_portfolio(
            user_id,
            portfolio_id,
            new_initial_capital=req.new_initial_capital,
            clear_open_positions=req.clear_open_positions,
        )
        summary, _, _ = self.build_portfolio_summary(user_id, portfolio_id)
        return PortfolioResetResponse(
            portfolio=summary,
            archived_positions=counts["archived_positions"],
            cancelled_orders=counts["cancelled_orders"],
            preserved_trade_count=counts["preserved_trade_count"],
            message=(
                f"Virtual portfolio reset to ₹{summary.initial_capital:,.2f}. "
                f"{counts['preserved_trade_count']} historical executions and all journal entries preserved."
            ),
        )
