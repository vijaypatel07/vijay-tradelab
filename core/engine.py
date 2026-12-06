"""Paper-trading order execution engine, SL/Target backfill, journal helpers, and analytics."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from core.charges import ChargeMode, calculate_indian_charges
from core.db import IST, now_ist_iso, transaction

DEFAULT_STRATEGIES = [
    "Breakout",
    "EMA Crossover",
    "Support Bounce",
    "RSI Oversold",
    "Swing",
    "Discretionary",
    "Custom",
]

SETUP_OUTCOME_TAGS = [
    "Followed Plan",
    "Textbook Setup",
    "Early Exit",
    "Late Entry / FOMO",
    "Moved Stop-Loss",
    "Oversized",
    "Market Reversal",
]

# Static sector lookup for popular NSE symbols to keep dashboard valuation fast offline
NSE_SECTOR_MAP: dict[str, str] = {
    "RELIANCE.NS": "Energy",
    "ONGC.NS": "Energy",
    "NTPC.NS": "Utilities",
    "POWERGRID.NS": "Utilities",
    "TCS.NS": "IT",
    "INFY.NS": "IT",
    "WIPRO.NS": "IT",
    "HCLTECH.NS": "IT",
    "TECHM.NS": "IT",
    "HDFCBANK.NS": "Banking & Finance",
    "ICICIBANK.NS": "Banking & Finance",
    "SBIN.NS": "Banking & Finance",
    "KOTAKBANK.NS": "Banking & Finance",
    "AXISBANK.NS": "Banking & Finance",
    "BAJFINANCE.NS": "Banking & Finance",
    "ITC.NS": "FMCG",
    "HINDUNILVR.NS": "FMCG",
    "NESTLEIND.NS": "FMCG",
    "TITAN.NS": "Consumer",
    "TRENT.NS": "Consumer",
    "ZOMATO.NS": "Consumer Tech",
    "ASIANPAINT.NS": "Materials",
    "TATASTEEL.NS": "Metals",
    "JSWSTEEL.NS": "Metals",
    "HINDALCO.NS": "Metals",
    "SUNPHARMA.NS": "Pharma",
    "DRREDDY.NS": "Pharma",
    "CIPLA.NS": "Pharma",
    "TATAMOTORS.NS": "Auto",
    "MARUTI.NS": "Auto",
    "M&M.NS": "Auto",
    "LT.NS": "Infrastructure",
    "ADANIENT.NS": "Conglomerate",
    "ADANIPORTS.NS": "Infrastructure",
    "BEL.NS": "Defence",
    "BHARTIARTL.NS": "Telecom",
}


class InsufficientFundsError(ValueError):
    """Raised when virtual cash is insufficient to execute a buy order."""


class InsufficientHoldingsError(ValueError):
    """Raised when held quantity is less than requested sell quantity."""


@dataclass(frozen=True)
class OrderExecutionResult:
    """Summary returned after a buy or sell order executes."""

    trade_id: int
    symbol: str
    side: str
    quantity: int
    price: float
    charges: float
    gross_pnl: float
    net_pnl: float
    cash_balance: float
    exit_reason: str
    executed_at: str


@dataclass(frozen=True)
class TriggeredExit:
    """Represents an automated stop-loss or target exit detected from session candles."""

    symbol: str
    quantity: int
    entry_price: float
    exit_price: float
    exit_reason: str
    net_pnl: float
    triggered_at: str


def parse_timestamp(value: str | datetime | pd.Timestamp) -> datetime:
    """Parse an ISO timestamp string or datetime/Timestamp into an IST-aware datetime."""
    if isinstance(value, pd.Timestamp):
        dt = value.to_pydatetime()
    elif isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def get_symbol_sector(symbol: str) -> str:
    """Return a clean sector label for an NSE/BSE symbol."""
    clean = symbol.strip().upper()
    if clean in NSE_SECTOR_MAP:
        return NSE_SECTOR_MAP[clean]
    if clean.endswith(".BO"):
        ns_variant = f"{clean[:-3]}.NS"
        if ns_variant in NSE_SECTOR_MAP:
            return NSE_SECTOR_MAP[ns_variant]
    return "Other Equity"


def compute_risk_reward_metrics(
    entry_price: float,
    quantity: int,
    stop_loss: float | None,
    target_price: float | None,
) -> dict[str, float | None]:
    """Compute planned INR risk, reward, and Risk:Reward ratio for a long trade."""
    risk_inr: float | None = None
    reward_inr: float | None = None
    rr_ratio: float | None = None

    if entry_price > 0 and quantity > 0:
        if stop_loss is not None and 0 < stop_loss < entry_price:
            risk_inr = round((entry_price - stop_loss) * quantity, 2)
        if target_price is not None and target_price > entry_price:
            reward_inr = round((target_price - entry_price) * quantity, 2)
        if risk_inr and reward_inr:
            rr_ratio = round(reward_inr / risk_inr, 2)

    return {
        "risk_inr": risk_inr,
        "reward_inr": reward_inr,
        "rr_ratio": rr_ratio,
    }


def compute_r_multiple(
    entry_price: float | None,
    exit_price: float,
    stop_loss: float | None,
) -> float | None:
    """Compute realized R-multiple when entry price and stop-loss are available."""
    if entry_price is None or stop_loss is None:
        return None
    risk_per_share = float(entry_price) - float(stop_loss)
    if risk_per_share <= 0:
        return None
    return round((float(exit_price) - float(entry_price)) / risk_per_share, 2)


def compute_position_size_for_risk(
    entry_price: float,
    stop_loss: float,
    max_risk_inr: float,
    available_cash: float,
) -> int:
    """Suggest integer share quantity bounded by risk budget and available cash."""
    if entry_price <= 0 or stop_loss <= 0 or stop_loss >= entry_price or max_risk_inr <= 0:
        return 0
    risk_per_share = entry_price - stop_loss
    qty_by_risk = int(max_risk_inr // risk_per_share)
    qty_by_cash = int(available_cash // entry_price) if available_cash > 0 else 0
    return max(0, min(qty_by_risk, qty_by_cash))


def execute_buy(
    db_path: str | Path,
    user_id: int,
    symbol: str,
    quantity: int,
    price: float,
    stop_loss: float | None = None,
    target_price: float | None = None,
    strategy_tag: str = "Breakout",
    notes: str = "",
    conviction: int = 3,
    charge_mode: ChargeMode | None = None,
    executed_at: str | None = None,
) -> OrderExecutionResult:
    """Atomically execute a paper BUY order and update wallet, position, and trade journal."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("Symbol cannot be empty.")
    if quantity <= 0:
        raise ValueError("Quantity must be a positive integer.")
    if price <= 0:
        raise ValueError("Execution price must be greater than zero.")
    if stop_loss is not None and (stop_loss <= 0 or stop_loss >= price):
        raise ValueError("Stop-loss must be positive and below the entry price.")
    if target_price is not None and target_price <= price:
        raise ValueError("Target price must be above the entry price.")

    ts = executed_at or now_ist_iso()
    clean_strategy = strategy_tag.strip() or "Discretionary"
    clean_notes = notes.strip()
    clean_conv = max(1, min(5, int(conviction)))
    turnover = round(float(quantity) * float(price), 2)

    with transaction(db_path) as conn:
        user_row = conn.execute(
            "SELECT charge_mode FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if user_row is None:
            raise ValueError(f"User {user_id} not found.")
        effective_mode: ChargeMode = charge_mode or user_row["charge_mode"]

        charges = calculate_indian_charges(turnover, "BUY", effective_mode)
        total_debit = round(turnover + charges.total, 2)

        wallet_row = conn.execute(
            "SELECT cash_balance FROM wallets WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if wallet_row is None:
            raise ValueError(f"Wallet not found for user {user_id}.")

        cash_before = float(wallet_row["cash_balance"])
        if cash_before < total_debit:
            raise InsufficientFundsError(
                f"Insufficient cash: need ₹{total_debit:,.2f} (incl. ₹{charges.total:,.2f} charges), "
                f"available ₹{cash_before:,.2f}."
            )

        new_cash = round(cash_before - total_debit, 2)
        conn.execute(
            "UPDATE wallets SET cash_balance = ?, updated_at = ? WHERE user_id = ?",
            (new_cash, ts, user_id),
        )

        pos_row = conn.execute(
            "SELECT * FROM positions WHERE user_id = ? AND symbol = ?",
            (user_id, clean_symbol),
        ).fetchone()

        if pos_row is None:
            conn.execute(
                """
                INSERT INTO positions (
                    user_id, symbol, quantity, avg_entry_price, total_buy_charges,
                    stop_loss, target_price, strategy_tag, trade_notes, conviction,
                    opened_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    clean_symbol,
                    int(quantity),
                    round(float(price), 4),
                    charges.total,
                    stop_loss,
                    target_price,
                    clean_strategy,
                    clean_notes,
                    clean_conv,
                    ts,
                    ts,
                ),
            )
        else:
            old_qty = int(pos_row["quantity"])
            old_avg = float(pos_row["avg_entry_price"])
            new_qty = old_qty + int(quantity)
            new_avg = round(((old_qty * old_avg) + (int(quantity) * float(price))) / new_qty, 4)
            new_buy_charges = round(float(pos_row["total_buy_charges"]) + charges.total, 2)
            updated_sl = stop_loss if stop_loss is not None else pos_row["stop_loss"]
            updated_tgt = target_price if target_price is not None else pos_row["target_price"]
            updated_notes = clean_notes or str(pos_row["trade_notes"])

            conn.execute(
                """
                UPDATE positions
                SET quantity = ?, avg_entry_price = ?, total_buy_charges = ?,
                    stop_loss = ?, target_price = ?, strategy_tag = ?,
                    trade_notes = ?, conviction = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_qty,
                    new_avg,
                    new_buy_charges,
                    updated_sl,
                    updated_tgt,
                    clean_strategy,
                    updated_notes,
                    clean_conv,
                    ts,
                    pos_row["id"],
                ),
            )

        cur = conn.execute(
            """
            INSERT INTO trade_log (
                user_id, symbol, side, quantity, price, entry_price,
                gross_pnl, charges, net_pnl, stop_loss, target_price,
                strategy_tag, notes, lesson_notes, setup_tag, conviction,
                exit_reason, entry_timestamp, executed_at
            )
            VALUES (?, ?, 'BUY', ?, ?, ?, 0.0, ?, 0.0, ?, ?, ?, ?, '', '', ?, 'MANUAL', ?, ?)
            """,
            (
                user_id,
                clean_symbol,
                int(quantity),
                round(float(price), 4),
                round(float(price), 4),
                charges.total,
                stop_loss,
                target_price,
                clean_strategy,
                clean_notes,
                clean_conv,
                ts,
                ts,
            ),
        )
        trade_id = int(cur.lastrowid)

    return OrderExecutionResult(
        trade_id=trade_id,
        symbol=clean_symbol,
        side="BUY",
        quantity=int(quantity),
        price=round(float(price), 4),
        charges=charges.total,
        gross_pnl=0.0,
        net_pnl=0.0,
        cash_balance=new_cash,
        exit_reason="MANUAL",
        executed_at=ts,
    )


def execute_sell(
    db_path: str | Path,
    user_id: int,
    symbol: str,
    quantity: int,
    price: float,
    strategy_tag: str | None = None,
    notes: str = "",
    lesson_notes: str = "",
    setup_tag: str = "",
    conviction: int | None = None,
    charge_mode: ChargeMode | None = None,
    exit_reason: str = "MANUAL",
    executed_at: str | None = None,
) -> OrderExecutionResult:
    """Atomically execute a paper SELL order, realize P&L, and record journal exit notes."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("Symbol cannot be empty.")
    if quantity <= 0:
        raise ValueError("Quantity must be a positive integer.")
    if price <= 0:
        raise ValueError("Execution price must be greater than zero.")

    ts = executed_at or now_ist_iso()
    turnover = round(float(quantity) * float(price), 2)

    with transaction(db_path) as conn:
        user_row = conn.execute(
            "SELECT charge_mode FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if user_row is None:
            raise ValueError(f"User {user_id} not found.")
        effective_mode: ChargeMode = charge_mode or user_row["charge_mode"]

        pos_row = conn.execute(
            "SELECT * FROM positions WHERE user_id = ? AND symbol = ?",
            (user_id, clean_symbol),
        ).fetchone()
        if pos_row is None:
            raise InsufficientHoldingsError(f"No open position held in {clean_symbol}.")

        held_qty = int(pos_row["quantity"])
        if quantity > held_qty:
            raise InsufficientHoldingsError(
                f"Cannot sell {quantity} shares of {clean_symbol}; only {held_qty} held."
            )

        avg_entry = float(pos_row["avg_entry_price"])
        total_buy_charges = float(pos_row["total_buy_charges"])
        allocated_buy_charges = round(total_buy_charges * (quantity / held_qty), 2)
        remaining_buy_charges = round(max(0.0, total_buy_charges - allocated_buy_charges), 2)

        sell_charges = calculate_indian_charges(turnover, "SELL", effective_mode)
        total_round_trip_charges = round(allocated_buy_charges + sell_charges.total, 2)
        gross_pnl = round((float(price) - avg_entry) * int(quantity), 2)
        net_pnl = round(gross_pnl - total_round_trip_charges, 2)
        net_proceeds = round(turnover - sell_charges.total, 2)

        wallet_row = conn.execute(
            "SELECT cash_balance FROM wallets WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if wallet_row is None:
            raise ValueError(f"Wallet not found for user {user_id}.")

        new_cash = round(float(wallet_row["cash_balance"]) + net_proceeds, 2)
        conn.execute(
            "UPDATE wallets SET cash_balance = ?, updated_at = ? WHERE user_id = ?",
            (new_cash, ts, user_id),
        )

        if quantity == held_qty:
            conn.execute("DELETE FROM positions WHERE id = ?", (pos_row["id"],))
        else:
            conn.execute(
                """
                UPDATE positions
                SET quantity = ?, total_buy_charges = ?, updated_at = ?
                WHERE id = ?
                """,
                (held_qty - int(quantity), remaining_buy_charges, ts, pos_row["id"]),
            )

        eff_strategy = (strategy_tag or "").strip() or str(pos_row["strategy_tag"])
        eff_notes = notes.strip() or str(pos_row["trade_notes"])
        eff_conv = max(
            1,
            min(
                5,
                int(conviction if conviction is not None else (pos_row["conviction"] or 3)),
            ),
        )

        cur = conn.execute(
            """
            INSERT INTO trade_log (
                user_id, symbol, side, quantity, price, entry_price,
                gross_pnl, charges, net_pnl, stop_loss, target_price,
                strategy_tag, notes, lesson_notes, setup_tag, conviction,
                exit_reason, entry_timestamp, executed_at
            )
            VALUES (?, ?, 'SELL', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                clean_symbol,
                int(quantity),
                round(float(price), 4),
                round(avg_entry, 4),
                gross_pnl,
                total_round_trip_charges,
                net_pnl,
                pos_row["stop_loss"],
                pos_row["target_price"],
                eff_strategy,
                eff_notes,
                lesson_notes.strip(),
                setup_tag.strip(),
                eff_conv,
                exit_reason,
                str(pos_row["opened_at"]),
                ts,
            ),
        )
        trade_id = int(cur.lastrowid)

    return OrderExecutionResult(
        trade_id=trade_id,
        symbol=clean_symbol,
        side="SELL",
        quantity=int(quantity),
        price=round(float(price), 4),
        charges=total_round_trip_charges,
        gross_pnl=gross_pnl,
        net_pnl=net_pnl,
        cash_balance=new_cash,
        exit_reason=exit_reason,
        executed_at=ts,
    )


def _filter_candles_after_entry(df: pd.DataFrame, opened_at: datetime) -> pd.DataFrame:
    """Filter OHLC candles to bars occurring after position entry time."""
    if df is None or df.empty:
        return pd.DataFrame()

    idx = pd.DatetimeIndex(df.index)
    if idx.tz is None:
        idx = idx.tz_localize(IST)
    else:
        idx = idx.tz_convert(IST)

    normalized = df.copy()
    normalized.index = idx

    is_daily_bars = bool((idx.hour == 0).all() and (idx.minute == 0).all())
    if is_daily_bars:
        opened_date = opened_at.date()
        pre_open_entry = (opened_at.hour, opened_at.minute) < (9, 15)
        if pre_open_entry:
            mask = idx.date >= opened_date
        else:
            mask = idx.date > opened_date
    else:
        mask = idx >= opened_at

    return normalized.loc[mask].sort_index()


def check_and_trigger_sl_targets(
    db_path: str | Path,
    user_id: int,
    candle_fetcher: Callable[[str, str], pd.DataFrame],
    charge_mode: ChargeMode | None = None,
) -> list[TriggeredExit]:
    """Check session high/low candles for open positions and auto-close hit SL or Target."""
    with transaction(db_path) as conn:
        rows = conn.execute(
            """
            SELECT symbol, quantity, avg_entry_price, stop_loss, target_price, opened_at
            FROM positions
            WHERE user_id = ? AND (stop_loss IS NOT NULL OR target_price IS NOT NULL)
            """,
            (user_id,),
        ).fetchall()

    triggered: list[TriggeredExit] = []
    for row in rows:
        symbol = str(row["symbol"])
        sl = float(row["stop_loss"]) if row["stop_loss"] is not None else None
        tgt = float(row["target_price"]) if row["target_price"] is not None else None
        opened_at_str = str(row["opened_at"])
        opened_dt = parse_timestamp(opened_at_str)

        try:
            candles = candle_fetcher(symbol, opened_at_str)
        except Exception:
            continue

        post_entry = _filter_candles_after_entry(candles, opened_dt)
        if post_entry.empty:
            continue

        hit_price: float | None = None
        hit_reason: str | None = None
        hit_ts: str | None = None

        for bar_ts, bar in post_entry.iterrows():
            bar_low = float(bar["Low"])
            bar_high = float(bar["High"])
            sl_hit = sl is not None and bar_low <= sl
            tgt_hit = tgt is not None and bar_high >= tgt

            if sl_hit:
                hit_price = sl
                hit_reason = "AUTO_SL"
                hit_ts = parse_timestamp(bar_ts).isoformat(timespec="seconds")
                break
            if tgt_hit:
                hit_price = tgt
                hit_reason = "AUTO_TARGET"
                hit_ts = parse_timestamp(bar_ts).isoformat(timespec="seconds")
                break

        if hit_price is not None and hit_reason is not None and hit_ts is not None:
            result = execute_sell(
                db_path=db_path,
                user_id=user_id,
                symbol=symbol,
                quantity=int(row["quantity"]),
                price=hit_price,
                lesson_notes=f"Auto-closed via session candle high/low check ({hit_reason}).",
                charge_mode=charge_mode,
                exit_reason=hit_reason,
                executed_at=hit_ts,
            )
            triggered.append(
                TriggeredExit(
                    symbol=symbol,
                    quantity=result.quantity,
                    entry_price=float(row["avg_entry_price"]),
                    exit_price=hit_price,
                    exit_reason=hit_reason,
                    net_pnl=result.net_pnl,
                    triggered_at=hit_ts,
                )
            )

    return triggered


def enrich_open_positions(
    positions: list[dict[str, Any]],
    ltp_map: dict[str, float],
) -> list[dict[str, Any]]:
    """Attach live LTP, market value, sector, and unrealized P&L to open positions."""
    enriched: list[dict[str, Any]] = []
    for pos in positions:
        sym = str(pos["symbol"])
        qty = int(pos["quantity"])
        avg = float(pos["avg_entry_price"])
        ltp = float(ltp_map.get(sym, avg))
        invested = round(qty * avg, 2)
        market_value = round(qty * ltp, 2)
        unrealized_pnl = round((ltp - avg) * qty, 2)
        unrealized_pct = round(((ltp - avg) / avg) * 100.0, 2) if avg > 0 else 0.0
        enriched.append(
            {
                **pos,
                "sector": get_symbol_sector(sym),
                "ltp": round(ltp, 2),
                "invested_value": invested,
                "market_value": market_value,
                "unrealized_pnl": unrealized_pnl,
                "unrealized_pct": unrealized_pct,
            }
        )
    return enriched


def compute_equity_curve(
    closed_trades: list[dict[str, Any]],
    starting_capital: float,
) -> pd.DataFrame:
    """Build trade-by-trade equity and drawdown series from closed SELL trades."""
    columns = [
        "trade_num",
        "executed_at",
        "symbol",
        "strategy_tag",
        "net_pnl",
        "equity",
        "peak_equity",
        "drawdown_inr",
        "drawdown_pct",
    ]
    if not closed_trades:
        return pd.DataFrame(columns=columns)

    ordered = sorted(closed_trades, key=lambda t: (str(t["executed_at"]), int(t.get("id", 0))))
    equity = float(starting_capital)
    peak = float(starting_capital)
    rows: list[dict[str, Any]] = []

    for idx, trade in enumerate(ordered, start=1):
        net_pnl = float(trade["net_pnl"])
        equity = round(equity + net_pnl, 2)
        peak = max(peak, equity)
        dd_inr = round(equity - peak, 2)
        dd_pct = round((dd_inr / peak) * 100.0, 2) if peak > 0 else 0.0
        rows.append(
            {
                "trade_num": idx,
                "executed_at": str(trade["executed_at"]),
                "symbol": str(trade["symbol"]),
                "strategy_tag": str(trade["strategy_tag"]),
                "net_pnl": round(net_pnl, 2),
                "equity": equity,
                "peak_equity": round(peak, 2),
                "drawdown_inr": dd_inr,
                "drawdown_pct": dd_pct,
            }
        )

    return pd.DataFrame(rows, columns=columns)


def compute_analytics_summary(
    closed_trades: list[dict[str, Any]],
    enriched_positions: list[dict[str, Any]],
    starting_capital: float,
    cash_balance: float,
    net_deposits: float = 0.0,
) -> dict[str, Any]:
    """Compute portfolio & performance KPIs across closed trades and live positions."""
    invested_value = round(sum(p["invested_value"] for p in enriched_positions), 2)
    holdings_market_value = round(sum(p["market_value"] for p in enriched_positions), 2)
    unrealized_pnl = round(sum(p["unrealized_pnl"] for p in enriched_positions), 2)
    total_equity = round(float(cash_balance) + holdings_market_value, 2)
    contributed_capital = round(float(starting_capital) + float(net_deposits), 2)
    total_return_pct = (
        round(((total_equity - contributed_capital) / contributed_capital) * 100.0, 2)
        if contributed_capital > 0
        else 0.0
    )

    realized_gross = round(sum(float(t["gross_pnl"]) for t in closed_trades), 2)
    realized_net = round(sum(float(t["net_pnl"]) for t in closed_trades), 2)
    total_charges = round(sum(float(t["charges"]) for t in closed_trades), 2)

    wins = [t for t in closed_trades if float(t["net_pnl"]) > 0]
    losses = [t for t in closed_trades if float(t["net_pnl"]) < 0]
    breakeven = [t for t in closed_trades if float(t["net_pnl"]) == 0]

    total_closed = len(closed_trades)
    win_rate = round((len(wins) / total_closed) * 100.0, 2) if total_closed > 0 else 0.0

    gross_profit = sum(float(t["net_pnl"]) for t in wins)
    gross_loss_abs = abs(sum(float(t["net_pnl"]) for t in losses))
    avg_winner = round(gross_profit / len(wins), 2) if wins else 0.0
    avg_loser = round(-gross_loss_abs / len(losses), 2) if losses else 0.0

    if gross_loss_abs > 0:
        profit_factor: float | None = round(gross_profit / gross_loss_abs, 2)
    elif gross_profit > 0:
        profit_factor = float("inf")
    else:
        profit_factor = 0.0

    curve = compute_equity_curve(closed_trades, starting_capital)
    max_dd_inr = round(abs(float(curve["drawdown_inr"].min())), 2) if not curve.empty else 0.0
    max_dd_pct = round(abs(float(curve["drawdown_pct"].min())), 2) if not curve.empty else 0.0

    def _avg_hold_hours(items: list[dict[str, Any]]) -> float:
        durations: list[float] = []
        for item in items:
            entry_ts = item.get("entry_timestamp")
            exit_ts = item.get("executed_at")
            if entry_ts and exit_ts:
                try:
                    delta = parse_timestamp(exit_ts) - parse_timestamp(entry_ts)
                    durations.append(max(0.0, delta.total_seconds() / 3600.0))
                except ValueError:
                    continue
        return round(sum(durations) / len(durations), 2) if durations else 0.0

    return {
        "starting_capital": round(starting_capital, 2),
        "cash_balance": round(cash_balance, 2),
        "invested_value": invested_value,
        "holdings_market_value": holdings_market_value,
        "total_equity": total_equity,
        "total_return_pct": total_return_pct,
        "unrealized_pnl": unrealized_pnl,
        "realized_gross_pnl": realized_gross,
        "realized_net_pnl": realized_net,
        "total_charges_paid": total_charges,
        "total_closed_trades": total_closed,
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "breakeven_trades": len(breakeven),
        "win_rate_pct": win_rate,
        "avg_winner": avg_winner,
        "avg_loser": avg_loser,
        "profit_factor": profit_factor,
        "max_drawdown_inr": max_dd_inr,
        "max_drawdown_pct": max_dd_pct,
        "avg_win_hold_hours": _avg_hold_hours(wins),
        "avg_loss_hold_hours": _avg_hold_hours(losses),
    }


def compute_strategy_breakdown(closed_trades: list[dict[str, Any]]) -> pd.DataFrame:
    """Group closed trades by strategy_tag and summarize performance metrics."""
    columns = [
        "Strategy",
        "Trades",
        "Wins",
        "Losses",
        "Win Rate (%)",
        "Gross P&L (₹)",
        "Charges (₹)",
        "Net P&L (₹)",
        "Avg Win (₹)",
        "Avg Loss (₹)",
        "Profit Factor",
    ]
    if not closed_trades:
        return pd.DataFrame(columns=columns)

    grouped: dict[str, list[dict[str, Any]]] = {}
    for trade in closed_trades:
        tag = str(trade.get("strategy_tag") or "Discretionary")
        grouped.setdefault(tag, []).append(trade)

    rows: list[dict[str, Any]] = []
    for strategy, items in sorted(grouped.items()):
        wins = [float(t["net_pnl"]) for t in items if float(t["net_pnl"]) > 0]
        losses = [float(t["net_pnl"]) for t in items if float(t["net_pnl"]) < 0]
        gross_sum = round(sum(float(t["gross_pnl"]) for t in items), 2)
        charges_sum = round(sum(float(t["charges"]) for t in items), 2)
        net_sum = round(sum(float(t["net_pnl"]) for t in items), 2)
        win_rate = round((len(wins) / len(items)) * 100.0, 2)
        avg_win = round(sum(wins) / len(wins), 2) if wins else 0.0
        avg_loss = round(sum(losses) / len(losses), 2) if losses else 0.0
        loss_abs = abs(sum(losses))
        if loss_abs > 0:
            pf: float | str = round(sum(wins) / loss_abs, 2)
        elif sum(wins) > 0:
            pf = "∞"
        else:
            pf = 0.0

        rows.append(
            {
                "Strategy": strategy,
                "Trades": len(items),
                "Wins": len(wins),
                "Losses": len(losses),
                "Win Rate (%)": win_rate,
                "Gross P&L (₹)": gross_sum,
                "Charges (₹)": charges_sum,
                "Net P&L (₹)": net_sum,
                "Avg Win (₹)": avg_win,
                "Avg Loss (₹)": avg_loss,
                "Profit Factor": pf,
            }
        )

    df = pd.DataFrame(rows, columns=columns)
    return df.sort_values(by="Net P&L (₹)", ascending=False).reset_index(drop=True)


def compute_allocation(
    enriched_positions: list[dict[str, Any]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute stock-level and sector-level portfolio allocation DataFrames."""
    stock_cols = ["Symbol", "Sector", "Market Value (₹)", "Weight (%)"]
    sector_cols = ["Sector", "Market Value (₹)", "Weight (%)"]

    total_mv = sum(float(p["market_value"]) for p in enriched_positions)
    if not enriched_positions or total_mv <= 0:
        return pd.DataFrame(columns=stock_cols), pd.DataFrame(columns=sector_cols)

    stock_rows = [
        {
            "Symbol": str(p["symbol"]),
            "Sector": str(p["sector"]),
            "Market Value (₹)": round(float(p["market_value"]), 2),
            "Weight (%)": round((float(p["market_value"]) / total_mv) * 100.0, 2),
        }
        for p in enriched_positions
    ]
    stock_df = pd.DataFrame(stock_rows, columns=stock_cols).sort_values(
        by="Market Value (₹)", ascending=False
    )

    sector_df = (
        stock_df.groupby("Sector", as_index=False)["Market Value (₹)"]
        .sum()
        .sort_values(by="Market Value (₹)", ascending=False)
    )
    sector_df["Weight (%)"] = (
        (sector_df["Market Value (₹)"] / total_mv) * 100.0
    ).round(2)
    return stock_df.reset_index(drop=True), sector_df.reset_index(drop=True)


def compute_daily_pnl_summary(closed_trades: list[dict[str, Any]]) -> pd.DataFrame:
    """Aggregate realized net P&L and win rate by IST session date."""
    columns = ["Date", "Trades", "Wins", "Losses", "Net P&L (₹)", "Win Rate (%)"]
    if not closed_trades:
        return pd.DataFrame(columns=columns)

    by_day: dict[str, list[dict[str, Any]]] = {}
    for trade in closed_trades:
        day_str = parse_timestamp(trade["executed_at"]).strftime("%Y-%m-%d")
        by_day.setdefault(day_str, []).append(trade)

    rows: list[dict[str, Any]] = []
    for day_str in sorted(by_day.keys()):
        items = by_day[day_str]
        wins = sum(1 for t in items if float(t["net_pnl"]) > 0)
        losses = sum(1 for t in items if float(t["net_pnl"]) < 0)
        net_sum = round(sum(float(t["net_pnl"]) for t in items), 2)
        rows.append(
            {
                "Date": day_str,
                "Trades": len(items),
                "Wins": wins,
                "Losses": losses,
                "Net P&L (₹)": net_sum,
                "Win Rate (%)": round((wins / len(items)) * 100.0, 1),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def compute_outcome_breakdown(closed_trades: list[dict[str, Any]]) -> pd.DataFrame:
    """Summarize closed trades by execution/outcome tag (discipline vs mistakes)."""
    columns = ["Outcome Tag", "Trades", "Win Rate (%)", "Net P&L (₹)", "Avg P&L (₹)"]
    if not closed_trades:
        return pd.DataFrame(columns=columns)

    grouped: dict[str, list[dict[str, Any]]] = {}
    for trade in closed_trades:
        tag = str(trade.get("setup_tag") or "").strip() or "Untagged"
        grouped.setdefault(tag, []).append(trade)

    rows: list[dict[str, Any]] = []
    for tag, items in sorted(grouped.items()):
        wins = sum(1 for t in items if float(t["net_pnl"]) > 0)
        net_sum = round(sum(float(t["net_pnl"]) for t in items), 2)
        rows.append(
            {
                "Outcome Tag": tag,
                "Trades": len(items),
                "Win Rate (%)": round((wins / len(items)) * 100.0, 1),
                "Net P&L (₹)": net_sum,
                "Avg P&L (₹)": round(net_sum / len(items), 2),
            }
        )
    return pd.DataFrame(rows, columns=columns).sort_values(
        by="Net P&L (₹)", ascending=False
    ).reset_index(drop=True)


def place_limit_order(
    db_path: str | Path,
    user_id: int,
    symbol: str,
    side: str,
    quantity: int,
    limit_price: float,
    stop_loss: float | None = None,
    target_price: float | None = None,
    strategy_tag: str = "Breakout",
    notes: str = "",
    conviction: int = 3,
    charge_mode: ChargeMode | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    """Queue a paper LIMIT / GTT order that fills when session candles touch limit_price."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        raise ValueError("Symbol cannot be empty.")
    if side not in ("BUY", "SELL"):
        raise ValueError("Side must be BUY or SELL.")
    if quantity <= 0:
        raise ValueError("Quantity must be a positive integer.")
    if limit_price <= 0:
        raise ValueError("Limit price must be greater than zero.")
    if side == "BUY":
        if stop_loss is not None and (stop_loss <= 0 or stop_loss >= limit_price):
            raise ValueError("Stop-loss must be positive and below the BUY limit price.")
        if target_price is not None and target_price <= limit_price:
            raise ValueError("Target price must be above the BUY limit price.")

    ts = created_at or now_ist_iso()
    clean_strategy = strategy_tag.strip() or "Discretionary"
    clean_conv = max(1, min(5, int(conviction)))

    with transaction(db_path) as conn:
        user_row = conn.execute(
            "SELECT charge_mode FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if user_row is None:
            raise ValueError(f"User {user_id} not found.")
        effective_mode: ChargeMode = charge_mode or user_row["charge_mode"]

        if side == "BUY":
            turnover = round(float(quantity) * float(limit_price), 2)
            charges = calculate_indian_charges(turnover, "BUY", effective_mode)
            required_cash = round(turnover + charges.total, 2)
            wallet_row = conn.execute(
                "SELECT cash_balance FROM wallets WHERE user_id = ?", (user_id,)
            ).fetchone()
            cash_avail = float(wallet_row["cash_balance"]) if wallet_row else 0.0
            if cash_avail < required_cash:
                raise InsufficientFundsError(
                    f"Insufficient free cash to stage BUY limit: need ₹{required_cash:,.2f}, "
                    f"available ₹{cash_avail:,.2f}."
                )
        else:
            pos_row = conn.execute(
                "SELECT quantity FROM positions WHERE user_id = ? AND symbol = ?",
                (user_id, clean_symbol),
            ).fetchone()
            held = int(pos_row["quantity"]) if pos_row else 0
            if held < quantity:
                raise InsufficientHoldingsError(
                    f"Cannot stage SELL limit for {quantity} {clean_symbol}; only {held} held."
                )

        cur = conn.execute(
            """
            INSERT INTO pending_orders (
                user_id, symbol, side, quantity, limit_price, stop_loss, target_price,
                strategy_tag, notes, conviction, charge_mode, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (
                user_id,
                clean_symbol,
                side,
                int(quantity),
                round(float(limit_price), 4),
                stop_loss,
                target_price,
                clean_strategy,
                notes.strip(),
                clean_conv,
                effective_mode,
                ts,
                ts,
            ),
        )
        order_id = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM pending_orders WHERE id = ?", (order_id,)).fetchone()
        assert row is not None
        return dict(row)


def cancel_limit_order(db_path: str | Path, user_id: int, order_id: int) -> None:
    """Cancel an OPEN pending limit order belonging to user_id."""
    ts = now_ist_iso()
    with transaction(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE pending_orders
            SET status = 'CANCELLED', updated_at = ?
            WHERE id = ? AND user_id = ? AND status = 'OPEN'
            """,
            (ts, int(order_id), int(user_id)),
        )
        if cur.rowcount == 0:
            raise ValueError(f"Open limit order #{order_id} not found.")


def check_and_fill_pending_orders(
    db_path: str | Path,
    user_id: int,
    candle_fetcher: Callable[[str, str], pd.DataFrame],
) -> list[OrderExecutionResult]:
    """Check OPEN limit orders against post-placement candles and execute any triggered fills."""
    with transaction(db_path) as conn:
        open_rows = conn.execute(
            """
            SELECT * FROM pending_orders
            WHERE user_id = ? AND status = 'OPEN'
            ORDER BY created_at ASC, id ASC
            """,
            (user_id,),
        ).fetchall()

    filled_results: list[OrderExecutionResult] = []
    for row in open_rows:
        order_id = int(row["id"])
        symbol = str(row["symbol"])
        side = str(row["side"])
        qty = int(row["quantity"])
        limit_px = float(row["limit_price"])
        created_str = str(row["created_at"])
        created_dt = parse_timestamp(created_str)

        try:
            candles = candle_fetcher(symbol, created_str)
        except Exception:
            continue

        post_candles = _filter_candles_after_entry(candles, created_dt)
        if post_candles.empty:
            continue

        fill_ts: str | None = None
        for bar_ts, bar in post_candles.iterrows():
            bar_low = float(bar["Low"])
            bar_high = float(bar["High"])
            if side == "BUY" and bar_low <= limit_px:
                fill_ts = parse_timestamp(bar_ts).isoformat(timespec="seconds")
                break
            if side == "SELL" and bar_high >= limit_px:
                fill_ts = parse_timestamp(bar_ts).isoformat(timespec="seconds")
                break

        if fill_ts is None:
            continue

        try:
            if side == "BUY":
                res = execute_buy(
                    db_path=db_path,
                    user_id=user_id,
                    symbol=symbol,
                    quantity=qty,
                    price=limit_px,
                    stop_loss=row["stop_loss"],
                    target_price=row["target_price"],
                    strategy_tag=str(row["strategy_tag"]),
                    notes=str(row["notes"] or "Filled via BUY limit order."),
                    conviction=int(row["conviction"] or 3),
                    charge_mode=row["charge_mode"],
                    executed_at=fill_ts,
                )
            else:
                res = execute_sell(
                    db_path=db_path,
                    user_id=user_id,
                    symbol=symbol,
                    quantity=qty,
                    price=limit_px,
                    strategy_tag=str(row["strategy_tag"]),
                    lesson_notes=str(row["notes"] or "Filled via SELL limit order."),
                    conviction=int(row["conviction"] or 3),
                    charge_mode=row["charge_mode"],
                    exit_reason="LIMIT_FILL",
                    executed_at=fill_ts,
                )
        except ValueError:
            continue

        with transaction(db_path) as conn:
            conn.execute(
                "UPDATE pending_orders SET status = 'FILLED', updated_at = ? WHERE id = ?",
                (fill_ts, order_id),
            )
        filled_results.append(res)

    return filled_results


def compute_sip_projection(
    monthly_sip: float,
    annual_return_pct: float,
    years: int,
) -> pd.DataFrame:
    """Compute yearly compounding schedule for a monthly SIP investment."""
    columns = ["Year", "Invested (₹)", "Projected Value (₹)", "Est. Gain (₹)"]
    if monthly_sip <= 0 or years <= 0:
        return pd.DataFrame(columns=columns)

    monthly_rate = (float(annual_return_pct) / 100.0) / 12.0
    total_value = 0.0
    total_invested = 0.0
    rows: list[dict[str, Any]] = []

    for year in range(1, int(years) + 1):
        for _ in range(12):
            total_invested += float(monthly_sip)
            total_value = (total_value + float(monthly_sip)) * (1.0 + monthly_rate)
        rows.append(
            {
                "Year": f"Yr {year}",
                "Invested (₹)": round(total_invested, 2),
                "Projected Value (₹)": round(total_value, 2),
                "Est. Gain (₹)": round(total_value - total_invested, 2),
            }
        )
    return pd.DataFrame(rows, columns=columns)
