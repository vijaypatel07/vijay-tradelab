"""Portfolio & Strategy Analytics page powered by Apache ECharts."""

from __future__ import annotations

from typing import Any

import streamlit as st

from core.db import get_positions, get_trade_log, get_wallet_balance
from core.engine import (
    compute_allocation,
    compute_analytics_summary,
    compute_daily_pnl_summary,
    compute_equity_curve,
    compute_outcome_breakdown,
    compute_strategy_breakdown,
    enrich_open_positions,
)
from core.market_data import (
    build_echarts_allocation_option,
    build_echarts_daily_pnl_option,
    build_echarts_equity_option,
    build_echarts_strategy_bar_option,
)
from core.ui import (
    DB_PATH,
    cached_quote,
    card_header,
    format_inr,
    render_portfolio_kpi_grid,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

cash_balance = get_wallet_balance(DB_PATH, user_id)
positions = get_positions(DB_PATH, user_id)
closed_trades = get_trade_log(DB_PATH, user_id, side="SELL")

ltp_map: dict[str, float] = {}
for pos in positions:
    snap = cached_quote(pos["symbol"])
    if snap.get("ltp") is not None:
        ltp_map[pos["symbol"]] = float(snap["ltp"])

enriched = enrich_open_positions(positions, ltp_map)
summary = compute_analytics_summary(
    closed_trades=closed_trades,
    enriched_positions=enriched,
    starting_capital=float(user["starting_capital"]),
    cash_balance=cash_balance,
)

render_portfolio_kpi_grid(summary)

pf_display = (
    "∞"
    if summary["profit_factor"] == float("inf")
    else f"{summary['profit_factor']:.2f}"
)

with st.grid(6, min_column_width=145, gap="small"):
    st.metric("Closed trades", str(summary["total_closed_trades"]), border=True, height="stretch")
    st.metric("Win rate", f"{summary['win_rate_pct']:.1f}%", border=True, height="stretch")
    st.metric("Profit factor", pf_display, border=True, height="stretch")
    st.metric("Avg winner", format_inr(summary["avg_winner"]), border=True, height="stretch")
    st.metric("Avg loser", format_inr(summary["avg_loser"]), border=True, height="stretch")
    st.metric(
        "Max drawdown",
        format_inr(summary["max_drawdown_inr"]),
        delta=f"-{summary['max_drawdown_pct']:.2f}%" if summary["max_drawdown_pct"] > 0 else 0,
        delta_description="Peak to trough",
        border=True,
        height="stretch",
    )

with st.grid(3, min_column_width=180, gap="small"):
    st.metric(
        "Total fees paid",
        format_inr(summary["total_charges_paid"]),
        border=True,
        height="stretch",
    )
    st.metric(
        "Avg hold time (winners)",
        f"{summary['avg_win_hold_hours']:.2f} hrs",
        border=True,
        height="stretch",
    )
    st.metric(
        "Avg hold time (losers)",
        f"{summary['avg_loss_hold_hours']:.2f} hrs",
        border=True,
        height="stretch",
    )

curve_df = compute_equity_curve(closed_trades, float(user["starting_capital"]))
strat_df = compute_strategy_breakdown(closed_trades)
daily_df = compute_daily_pnl_summary(closed_trades)
outcome_df = compute_outcome_breakdown(closed_trades)

c1, c2 = st.columns([1.25, 1.0], gap="medium")
with c1:
    with st.container(border=True, height="stretch"):
        card_header("Equity curve & drawdown", "Realized capital progression")
        if not curve_df.empty:
            eq_opt = build_echarts_equity_option(curve_df)
            st.echarts_chart(
                eq_opt,
                height=340,
                alt=f"Realized equity curve across {len(curve_df)} closed trades ending at {format_inr(curve_df['equity'].iloc[-1])}",
            )
        else:
            st.caption("Close at least one trade to plot your equity curve and drawdown.")

with c2:
    with st.container(border=True, height="stretch"):
        card_header("Daily realized P&L", "Session profit vs loss")
        if not daily_df.empty:
            st.echarts_chart(
                build_echarts_daily_pnl_option(daily_df),
                height=340,
                alt="Daily realized profit and loss across trading dates",
            )
        else:
            st.caption("Daily P&L bars populate once trades are closed.")

s1, s2 = st.columns([1.15, 1.0], gap="medium")
with s1:
    with st.container(border=True, height="stretch"):
        card_header("Strategy net P&L & win rate", "Edge comparison across setups")
        if not strat_df.empty:
            st.echarts_chart(
                build_echarts_strategy_bar_option(strat_df),
                height=320,
                alt="Comparison of net profit and win rate across trading strategies",
            )
        else:
            st.caption("Strategy chart populates once trades are closed.")

with s2:
    with st.container(border=True, height="stretch"):
        card_header("Execution discipline", "Followed plan vs mistakes")
        if not outcome_df.empty:
            st.dataframe(
                outcome_df,
                hide_index=True,
                height=320,
                alt="Closed trade performance grouped by execution outcome tag",
                column_config={
                    "Win Rate (%)": st.column_config.NumberColumn("Win %", format="%.1f%%"),
                    "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                    "Avg P&L (₹)": st.column_config.NumberColumn("Avg P&L", format="₹%.2f"),
                },
            )
        else:
            st.caption("Tag closed trades in your Journal to track mistake cost.")

with st.container(border=True):
    card_header("Strategy breakdown", "Detailed metrics per strategy")
    if not strat_df.empty:
        st.dataframe(
            strat_df,
            hide_index=True,
            alt="Strategy performance metrics table grouped by strategy tag",
            column_config={
                "Win Rate (%)": st.column_config.NumberColumn("Win Rate", format="%.1f%%"),
                "Gross P&L (₹)": st.column_config.NumberColumn("Gross P&L", format="₹%.2f"),
                "Charges (₹)": st.column_config.NumberColumn("Charges", format="₹%.2f"),
                "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                "Avg Win (₹)": st.column_config.NumberColumn("Avg Win", format="₹%.2f"),
                "Avg Loss (₹)": st.column_config.NumberColumn("Avg Loss", format="₹%.2f"),
            },
        )
    else:
        st.caption("No closed trades recorded yet.")

stock_alloc, sector_alloc = compute_allocation(enriched)
with st.container(border=True):
    card_header("Active portfolio allocation", "Open exposure by stock and sector")
    if not stock_alloc.empty:
        a1, a2 = st.columns(2, gap="medium")
        with a1:
            st.caption("By stock")
            st.echarts_chart(
                build_echarts_allocation_option(stock_alloc, "Symbol", "Stock Allocation"),
                height=300,
                alt="Portfolio market value allocation by stock symbol",
            )
        with a2:
            st.caption("By sector")
            st.echarts_chart(
                build_echarts_allocation_option(sector_alloc, "Sector", "Sector Allocation"),
                height=300,
                alt="Portfolio market value allocation by Indian equity sector",
            )
    else:
        st.caption("Open a position on the Trade Desk to inspect stock and sector allocation.")
