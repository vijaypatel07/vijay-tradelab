"""Trading Journal page: review trade thoughts, R-multiples, daily P&L, and reflections."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.db import get_strategies, get_trade_log
from core.engine import (
    compute_daily_pnl_summary,
    compute_outcome_breakdown,
    compute_r_multiple,
)
from core.market_data import build_echarts_daily_pnl_option
from core.ui import DB_PATH, card_header, format_inr, open_trade_journal_drawer

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

trade_log = get_trade_log(DB_PATH, user_id)
strategies = get_strategies(DB_PATH, user_id)
strategy_names = [str(s["name"]) for s in strategies] or ["Breakout", "Swing", "Discretionary"]

with st.container(border=True):
    hdr = card_header(
        "Trading journal & execution log",
        "Click Open on any row to review or update entry thesis, execution tag, and lesson learned.",
    )

    if not trade_log:
        st.caption("No trades logged yet. Place a paper trade from the Trade Desk.")
    else:
        f1, f2, f3, f4 = st.columns([1.4, 1.0, 1.1, 1.5], vertical_alignment="bottom")
        with f1:
            search_term = (
                st.text_input(
                    "Search symbol or notes",
                    type="search",
                    placeholder="e.g. RELIANCE or breakout",
                    key="journal_search",
                )
                .strip()
                .lower()
            )
        with f2:
            side_filter = st.segmented_control(
                "Side",
                options=["All", "BUY", "SELL"],
                default="All",
                required=True,
                key="journal_side_filter",
            )
        with f3:
            outcome_filter = st.segmented_control(
                "Outcome",
                options=["All", "Wins", "Losses"],
                default="All",
                required=True,
                key="journal_outcome_filter",
            )
        with f4:
            all_strats = sorted({str(t["strategy_tag"]) for t in trade_log})
            selected_strats = st.multiselect(
                "Strategies",
                options=all_strats,
                placeholder="All strategies",
                key="journal_strat_filter",
            )

        filtered = list(reversed(trade_log))
        if search_term:
            filtered = [
                t
                for t in filtered
                if search_term in str(t["symbol"]).lower()
                or search_term in str(t.get("notes", "")).lower()
                or search_term in str(t.get("lesson_notes", "")).lower()
            ]
        if side_filter != "All":
            filtered = [t for t in filtered if t["side"] == side_filter]
        if outcome_filter == "Wins":
            filtered = [t for t in filtered if t["side"] == "SELL" and float(t["net_pnl"]) > 0]
        elif outcome_filter == "Losses":
            filtered = [t for t in filtered if t["side"] == "SELL" and float(t["net_pnl"]) < 0]
        if selected_strats:
            filtered = [t for t in filtered if str(t["strategy_tag"]) in selected_strats]

        closed_filtered = [t for t in filtered if t["side"] == "SELL"]
        net_sum = sum(float(t["net_pnl"]) for t in closed_filtered)
        win_count = sum(1 for t in closed_filtered if float(t["net_pnl"]) > 0)
        win_rate = (win_count / len(closed_filtered) * 100.0) if closed_filtered else 0.0

        with st.grid(4, min_column_width=150, gap="small"):
            st.metric("Matching entries", str(len(filtered)), border=True, height="stretch")
            st.metric("Closed trades", str(len(closed_filtered)), border=True, height="stretch")
            st.metric("Win rate", f"{win_rate:.1f}%", border=True, height="stretch")
            st.metric("Filtered net P&L", format_inr(net_sum), border=True, height="stretch")

        if not filtered:
            st.info("No journal entries match your current filters.")
        else:
            journal_rows = []
            for t in filtered:
                r_mult = (
                    compute_r_multiple(
                        t.get("entry_price"), float(t["price"]), t.get("stop_loss")
                    )
                    if t["side"] == "SELL"
                    else None
                )
                journal_rows.append(
                    {
                        "Journal": ":material/edit_note: Open",
                        "Time": str(t["executed_at"])[:16].replace("T", " "),
                        "Symbol": str(t["symbol"]),
                        "Side": str(t["side"]),
                        "Qty": int(t["quantity"]),
                        "Price": float(t["price"]),
                        "Net P&L": float(t["net_pnl"]) if t["side"] == "SELL" else None,
                        "R-Mult": r_mult,
                        "Strategy": [str(t["strategy_tag"])],
                        "Tag": [str(t["setup_tag"])] if t.get("setup_tag") else [],
                        "Rating": "★" * int(t.get("conviction") or 3),
                        "Thesis / Note": str(t.get("notes") or "—"),
                        "Lesson": str(t.get("lesson_notes") or "—"),
                    }
                )
            journal_df = pd.DataFrame(journal_rows)

            st.dataframe(
                journal_df,
                hide_index=True,
                height=440,
                alt="Trading journal table showing executed trades, net P&L, R-multiples, strategy tags, and editable notes",
                column_config={
                    "Journal": st.column_config.ButtonColumn(
                        "Entry",
                        key="journal_open_btn",
                        type="secondary",
                    ),
                    "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                    "Price": st.column_config.NumberColumn("Fill (₹)", format="₹%.2f"),
                    "Net P&L": st.column_config.NumberColumn("Net P&L (₹)", format="₹%.2f"),
                    "R-Mult": st.column_config.NumberColumn("R-Mult", format="%.2fR"),
                    "Strategy": st.column_config.MultiselectColumn("Strategy", color="auto"),
                    "Tag": st.column_config.MultiselectColumn("Outcome Tag", color="auto"),
                },
            )

            export_df = pd.DataFrame(filtered)
            hdr.download_button(
                "Export CSV",
                data=export_df.to_csv(index=False).encode("utf-8"),
                file_name=f"{user['username']}_trading_journal.csv",
                mime="text/csv",
                icon=":material/download:",
                type="tertiary",
            )

            click = st.session_state.get("journal_open_btn")
            if click is not None and isinstance(click.get("row"), int):
                r_idx = click["row"]
                if 0 <= r_idx < len(filtered):
                    open_trade_journal_drawer(user_id, filtered[r_idx], strategy_names)

        # Daily P&L & Execution Discipline Review
        if closed_filtered:
            d1, d2 = st.columns([1.2, 1.0], gap="medium")
            with d1:
                with st.container(border=True, height="stretch"):
                    card_header("Daily realized P&L", "Session-by-session breakdown")
                    daily_df = compute_daily_pnl_summary(closed_filtered)
                    st.echarts_chart(
                        build_echarts_daily_pnl_option(daily_df),
                        height=280,
                        alt="Daily net profit and loss bar chart across trading sessions",
                    )
            with d2:
                with st.container(border=True, height="stretch"):
                    card_header("Execution discipline", "P&L impact by outcome tag")
                    outcome_df = compute_outcome_breakdown(closed_filtered)
                    st.dataframe(
                        outcome_df,
                        hide_index=True,
                        height=280,
                        alt="Net P&L and win rate grouped by execution discipline tag",
                        column_config={
                            "Win Rate (%)": st.column_config.NumberColumn("Win %", format="%.1f%%"),
                            "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                            "Avg P&L (₹)": st.column_config.NumberColumn("Avg P&L", format="₹%.2f"),
                        },
                    )
