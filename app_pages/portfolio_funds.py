"""Investing Portfolio, Virtual Funds Ledger, and SIP Wealth Projector."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.db import (
    adjust_wallet_funds,
    get_funds_ledger,
    get_net_deposits,
    get_positions,
    get_trade_log,
    get_wallet_balance,
)
from core.engine import (
    compute_analytics_summary,
    compute_sip_projection,
    enrich_open_positions,
)
from core.market_data import build_echarts_sip_option
from core.ui import (
    DB_PATH,
    cached_quote,
    card_header,
    format_inr,
    render_futuristic_kpi_cards,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

cash_balance = get_wallet_balance(DB_PATH, user_id)
positions = get_positions(DB_PATH, user_id)
closed_trades = get_trade_log(DB_PATH, user_id, side="SELL")
ledger = get_funds_ledger(DB_PATH, user_id)
net_deposits = get_net_deposits(DB_PATH, user_id)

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
    net_deposits=net_deposits,
)

contributed = float(user["starting_capital"]) + net_deposits
render_futuristic_kpi_cards(
    [
        {
            "label": "Total Holdings Value",
            "value": format_inr(summary["holdings_market_value"]),
            "sub": f"Cost basis {format_inr(summary['invested_value'])}",
            "delta": f"{len(enriched)} stocks",
        },
        {
            "label": "Available Margin",
            "value": format_inr(summary["cash_balance"]),
            "sub": f"Net contributed {format_inr(contributed)}",
            "delta": "Ready to deploy",
        },
        {
            "label": "Unrealized Gain / Loss",
            "value": format_inr(summary["unrealized_pnl"]),
            "sub": "Open investments",
            "delta": f"{summary['total_return_pct']:+.2f}% total",
            "tone": "up" if summary["unrealized_pnl"] >= 0 else "down",
        },
        {
            "label": "Realized P&L",
            "value": format_inr(summary["realized_net_pnl"]),
            "sub": f"Net of {format_inr(summary['total_charges_paid'])} fees",
            "delta": f"{summary['total_closed_trades']} exits",
            "tone": "up" if summary["realized_net_pnl"] >= 0 else "down",
        },
    ]
)

# Holdings Table
with st.container(border=True):
    card_header("Equity holdings", "Click Buy/Sell to average up, book profit, or adjust position")
    if enriched:
        total_mv = max(1.0, float(summary["holdings_market_value"]))
        h_rows = [
            {
                "Action": ":material/bolt: Buy / Sell",
                "Symbol": p["symbol"],
                "Sector": p["sector"],
                "Qty": p["quantity"],
                "Avg Cost": p["avg_entry_price"],
                "LTP": p["ltp"],
                "Invested": p["invested_value"],
                "Current Val": p["market_value"],
                "P&L (₹)": p["unrealized_pnl"],
                "P&L %": p["unrealized_pct"],
                "Weight %": round((float(p["market_value"]) / total_mv) * 100.0, 2),
            }
            for p in enriched
        ]
        st.dataframe(
            pd.DataFrame(h_rows),
            hide_index=True,
            alt="Long-term and active equity holdings with market value, P&L and portfolio weights",
            column_config={
                "Action": st.column_config.ButtonColumn(
                    "Trade", key="holdings_trade_btn", type="tertiary"
                ),
                "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                "Avg Cost": st.column_config.NumberColumn("Avg Cost", format="₹%.2f"),
                "LTP": st.column_config.NumberColumn("LTP", format="₹%.2f"),
                "Invested": st.column_config.NumberColumn("Invested", format="₹%.2f"),
                "Current Val": st.column_config.NumberColumn("Cur Val", format="₹%.2f"),
                "P&L (₹)": st.column_config.NumberColumn("P&L (₹)", format="₹%.2f"),
                "P&L %": st.column_config.NumberColumn("P&L %", format="%.2f%%"),
                "Weight %": st.column_config.ProgressColumn(
                    "Weight", min_value=0, max_value=100, format="%.1f%%"
                ),
            },
        )
        h_click = st.session_state.get("holdings_trade_btn")
        if h_click is not None and isinstance(h_click.get("row"), int):
            r_idx = h_click["row"]
            if 0 <= r_idx < len(enriched):
                sym = str(enriched[r_idx]["symbol"])
                st.session_state["active_symbol"] = sym
                st.session_state["desk_symbol_picker"] = sym
                st.switch_page("app_pages/trade_desk.py")
    else:
        st.caption("No active holdings yet. Place an order on the Trade Desk to start investing.")

# Funds & SIP Planner
col_funds, col_sip = st.columns([1.0, 1.25], gap="medium")

with col_funds:
    with st.container(border=True, height="stretch"):
        card_header("Virtual funds & cash ledger", "Add virtual SIP capital or withdraw excess cash")
        with st.form("funds_adjust_form", border=False):
            c1, c2 = st.columns(2)
            with c1:
                tx_type = st.segmented_control(
                    "Action",
                    options=["DEPOSIT", "WITHDRAW"],
                    default="DEPOSIT",
                    required=True,
                )
            with c2:
                tx_amount = st.number_input(
                    "Amount (₹)",
                    min_value=1000.0,
                    max_value=50_000_000.0,
                    value=25_000.0,
                    step=5_000.0,
                )
            tx_note = st.text_input(
                "Note", placeholder="e.g. Monthly SIP top-up / Margin buffer"
            )
            submit_tx = st.form_submit_button(
                "Update virtual wallet",
                type="primary",
                icon=":material/account_balance_wallet:",
                width="stretch",
            )
        if submit_tx:
            try:
                new_bal = adjust_wallet_funds(
                    DB_PATH, user_id, tx_type, float(tx_amount), tx_note
                )
            except ValueError as exc:
                st.error(str(exc), icon=":material/error:")
            else:
                st.toast(
                    f"Wallet updated. New cash balance: {format_inr(new_bal)}",
                    icon=":material/check_circle:",
                )
                st.rerun()

        if ledger:
            ledger_df = pd.DataFrame(ledger)[
                ["created_at", "entry_type", "amount", "balance_after", "note"]
            ]
            ledger_df["created_at"] = ledger_df["created_at"].str.slice(0, 16).str.replace("T", " ")
            st.dataframe(
                ledger_df,
                hide_index=True,
                height=240,
                alt="Virtual cash deposit and withdrawal transaction ledger",
                column_config={
                    "created_at": st.column_config.TextColumn("Time"),
                    "entry_type": st.column_config.TextColumn("Type"),
                    "amount": st.column_config.NumberColumn("Amount (₹)", format="₹%.2f"),
                    "balance_after": st.column_config.NumberColumn("Balance (₹)", format="₹%.2f"),
                    "note": st.column_config.TextColumn("Note"),
                },
            )

with col_sip:
    with st.container(border=True, height="stretch"):
        card_header("SIP & long-term wealth simulator", "Plan monthly equity compounding goals")
        s1, s2, s3 = st.columns(3)
        with s1:
            monthly_sip = st.number_input(
                "Monthly SIP (₹)",
                min_value=500.0,
                max_value=5_000_000.0,
                value=15_000.0,
                step=2_500.0,
                key="sip_monthly_input",
            )
        with s2:
            exp_cagr = st.number_input(
                "Expected return (% p.a.)",
                min_value=1.0,
                max_value=40.0,
                value=14.0,
                step=0.5,
                key="sip_cagr_input",
            )
        with s3:
            years = st.number_input(
                "Horizon (years)",
                min_value=1,
                max_value=40,
                value=10,
                step=1,
                key="sip_years_input",
            )

        sip_df = compute_sip_projection(float(monthly_sip), float(exp_cagr), int(years))
        if not sip_df.empty:
            final_row = sip_df.iloc[-1]
            m1, m2, m3 = st.columns(3)
            m1.metric("Total invested", format_inr(float(final_row["Invested (₹)"])))
            m2.metric("Est. wealth gain", format_inr(float(final_row["Est. Gain (₹)"])))
            m3.metric("Projected corpus", format_inr(float(final_row["Projected Value (₹)"])))

            st.echarts_chart(
                build_echarts_sip_option(sip_df),
                height=265,
                alt=f"SIP compounding projection over {int(years)} years reaching {format_inr(float(final_row['Projected Value (₹)']))}",
            )
