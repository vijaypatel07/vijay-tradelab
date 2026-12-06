"""Decimal-accurate portfolio and backtest performance metrics computation."""

from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

from app.schemas.backtest import BacktestMetricsSummary, EquityPoint

TWO_DP = Decimal("0.01")
FOUR_DP = Decimal("0.0001")
ZERO_2DP = Decimal("0.00")
ZERO_4DP = Decimal("0.0000")
HUNDRED = Decimal("100")

# NSE regular session is 375 minutes/day across 252 trading days/year
TIMEFRAME_ANNUALIZATION: dict[str, int] = {
    "1m": 252 * 375,
    "5m": 252 * 75,
    "15m": 252 * 25,
    "30m": 252 * 13,
    "1h": 1575,
    "1d": 252,
    "1wk": 52,
    "1mo": 12,
}


def _q2(value: Decimal) -> Decimal:
    """Round a Decimal metric to 2 decimal places using ROUND_HALF_UP."""
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def _q4(value: Decimal) -> Decimal:
    """Round a risk-adjusted ratio to 4 decimal places using ROUND_HALF_UP."""
    return value.quantize(FOUR_DP, rounding=ROUND_HALF_UP)


def _safe_float_to_q4(value: float) -> Decimal:
    """Convert a finite float ratio safely to a 4dp Decimal, guarding NaN/Inf."""
    if not math.isfinite(value):
        return ZERO_4DP
    return _q4(Decimal(f"{value:.10f}"))


def _compute_sharpe_and_sortino(
    ordered_equity: list[tuple[datetime, Decimal]],
    initial_capital: Decimal,
    timeframe: str,
) -> tuple[Decimal, Decimal]:
    """Compute annualized Sharpe and Sortino ratios from chronological equity points.

    Uses periodic equity returns with zero risk-free rate and guards against
    fewer than 2 return periods or zero standard/downside deviation.
    """
    if not ordered_equity:
        return ZERO_4DP, ZERO_4DP

    equity_values = [eq for _, eq in ordered_equity]
    if initial_capital > Decimal("0") and equity_values[0] != initial_capital:
        equity_values = [initial_capital, *equity_values]

    if len(equity_values) < 3:
        # At least 3 equity levels are needed to produce >= 2 periodic returns for sample std dev.
        return ZERO_4DP, ZERO_4DP

    returns: list[float] = []
    for idx in range(1, len(equity_values)):
        prev_eq = equity_values[idx - 1]
        curr_eq = equity_values[idx]
        if prev_eq > Decimal("0"):
            ret = float((curr_eq - prev_eq) / prev_eq)
            if math.isfinite(ret):
                returns.append(ret)

    if len(returns) < 2:
        return ZERO_4DP, ZERO_4DP

    ann_periods = TIMEFRAME_ANNUALIZATION.get(timeframe.lower(), 252)
    sqrt_ann = math.sqrt(ann_periods)
    mean_ret = sum(returns) / len(returns)

    variance = sum((r - mean_ret) ** 2 for r in returns) / (len(returns) - 1)
    std_dev = math.sqrt(variance) if variance > 0.0 else 0.0
    if std_dev <= 1e-12:
        sharpe = ZERO_4DP
    else:
        sharpe = _safe_float_to_q4((mean_ret / std_dev) * sqrt_ann)

    # Target downside deviation (MAR = 0) over all periods avoids 1-loss division by zero.
    downside_sq = sum((min(0.0, r) ** 2) for r in returns) / len(returns)
    downside_dev = math.sqrt(downside_sq) if downside_sq > 0.0 else 0.0
    if downside_dev <= 1e-12:
        sortino = ZERO_4DP
    else:
        sortino = _safe_float_to_q4((mean_ret / downside_dev) * sqrt_ann)

    return sharpe, sortino


def compute_performance_metrics(
    trade_pnls: list[Decimal],
    total_costs_list: list[Decimal],
    initial_capital: Decimal,
    equity_series: list[tuple[datetime, Decimal]],
    timeframe: str = "1d",
) -> tuple[BacktestMetricsSummary, list[EquityPoint]]:
    """Compute exact trade KPIs, chronological drawdown curve, Sharpe, and Sortino.

    Notes:
    - `avg_loss` is expressed as a positive INR magnitude so
      `expectancy = (win_rate * avg_win) - (loss_rate * avg_loss)` holds identically.
    - `profit_factor` is `None` when `gross_loss == 0 and gross_profit > 0`, and
      `Decimal("0.00")` when there are zero trades (or zero gross profit and loss).
    - `EquityPoint.drawdown_pct` is `<= 0.00` (underwater curve from running peak),
      while `max_drawdown_pct` and `max_drawdown_inr` are non-negative magnitudes.
    """
    init_cap = Decimal(str(initial_capital))
    pnls = [Decimal(str(p)) for p in trade_pnls]
    costs = [Decimal(str(c)) for c in total_costs_list]

    total_trades = len(pnls)
    wins = [p for p in pnls if p > Decimal("0")]
    losses = [p for p in pnls if p < Decimal("0")]

    winning_trades = len(wins)
    losing_trades = len(losses)

    gross_profit = sum(wins, Decimal("0"))
    gross_loss = abs(sum(losses, Decimal("0")))

    if total_trades > 0:
        win_rate_frac = Decimal(winning_trades) / Decimal(total_trades)
        loss_rate_frac = Decimal(losing_trades) / Decimal(total_trades)
        win_rate_pct = _q2(win_rate_frac * HUNDRED)
    else:
        win_rate_frac = Decimal("0")
        loss_rate_frac = Decimal("0")
        win_rate_pct = ZERO_2DP

    avg_win_raw = (gross_profit / Decimal(winning_trades)) if winning_trades > 0 else Decimal("0")
    avg_loss_raw = (gross_loss / Decimal(losing_trades)) if losing_trades > 0 else Decimal("0")

    avg_win = _q2(avg_win_raw)
    avg_loss = _q2(avg_loss_raw)
    expectancy = _q2((win_rate_frac * avg_win_raw) - (loss_rate_frac * avg_loss_raw))

    profit_factor: Optional[Decimal]
    if total_trades == 0:
        profit_factor = ZERO_2DP
    elif gross_loss == Decimal("0"):
        profit_factor = None if gross_profit > Decimal("0") else ZERO_2DP
    else:
        profit_factor = _q2(gross_profit / gross_loss)

    ordered_equity = sorted(
        [(ts, Decimal(str(eq))) for ts, eq in equity_series],
        key=lambda item: item[0],
    )

    equity_curve: list[EquityPoint] = []
    peak_equity = init_cap
    max_dd_inr = Decimal("0")
    max_dd_pct = Decimal("0")

    for ts, eq in ordered_equity:
        if eq > peak_equity:
            peak_equity = eq
        dd_inr = peak_equity - eq
        if peak_equity > Decimal("0") and dd_inr > Decimal("0"):
            dd_pct_mag = (dd_inr / peak_equity) * HUNDRED
        else:
            dd_pct_mag = Decimal("0")

        if dd_inr > max_dd_inr:
            max_dd_inr = dd_inr
        if dd_pct_mag > max_dd_pct:
            max_dd_pct = dd_pct_mag

        underwater_pct = _q2(-dd_pct_mag) if dd_pct_mag > Decimal("0") else ZERO_2DP
        equity_curve.append(
            EquityPoint(
                ts=ts,
                equity=_q2(eq),
                drawdown_pct=underwater_pct,
            )
        )

    if ordered_equity:
        final_equity = _q2(ordered_equity[-1][1])
    else:
        final_equity = _q2(init_cap + sum(pnls, Decimal("0")))

    if init_cap > Decimal("0"):
        net_return_pct = _q2(((final_equity - init_cap) / init_cap) * HUNDRED)
    else:
        net_return_pct = ZERO_2DP

    total_costs = _q2(sum(costs, Decimal("0")))
    sharpe_ratio, sortino_ratio = _compute_sharpe_and_sortino(
        ordered_equity, init_cap, timeframe
    )

    summary = BacktestMetricsSummary(
        total_trades=total_trades,
        winning_trades=winning_trades,
        losing_trades=losing_trades,
        win_rate_pct=win_rate_pct,
        avg_win=avg_win,
        avg_loss=avg_loss,
        profit_factor=profit_factor,
        expectancy=expectancy,
        sharpe_ratio=sharpe_ratio,
        sortino_ratio=sortino_ratio,
        max_drawdown_pct=_q2(max_dd_pct),
        max_drawdown_inr=_q2(max_dd_inr),
        net_return_pct=net_return_pct,
        final_equity=final_equity,
        total_costs=total_costs,
    )
    return summary, equity_curve
