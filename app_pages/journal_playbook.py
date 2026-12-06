"""Unified Trading Journal & Strategy Playbook Hub."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.db import delete_strategy, get_strategies, get_trade_log
from core.engine import (
    compute_daily_pnl_summary,
    compute_outcome_breakdown,
    compute_r_multiple,
)
from core.market_data import build_echarts_daily_pnl_option
from core.ui import (
    DB_PATH,
    card_header,
    format_inr,
    open_strategy_editor_drawer,
    open_trade_journal_drawer,
    render_futuristic_kpi_cards,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

strategies = get_strategies(DB_PATH, user_id)
strategy_names = [str(s["name"]) for s in strategies] or ["Breakout", "Swing", "Discretionary"]
trade_log = get_trade_log(DB_PATH, user_id)

with st.container(horizontal=True, vertical_alignment="center"):
    view_mode = st.segmented_control(
        "Journal workspace",
        options=["Trading Journal", "Strategy Playbook"],
        default="Trading Journal",
        required=True,
        label_visibility="collapsed",
        key="journal_hub_mode",
    )
    st.space("stretch")
    if view_mode == "Strategy Playbook":
        if st.button(
            "New strategy",
            type="primary",
            icon=":material/add:",
            key="jp_new_strat_btn",
        ):
            open_strategy_editor_drawer(user_id, None)

if view_mode == "Trading Journal":
    with st.container(border=True):
        hdr = card_header(
            "Trading journal & execution log",
            "Click Open on any trade to edit thesis notes, execution tags, and lessons learned",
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

            render_futuristic_kpi_cards(
                [
                    {
                        "label": "Matching Entries",
                        "value": str(len(filtered)),
                        "sub": "BUY + SELL executions",
                        "delta": "",
                    },
                    {
                        "label": "Closed Trades",
                        "value": str(len(closed_filtered)),
                        "sub": f"{win_count} winners",
                        "delta": "",
                    },
                    {
                        "label": "Filtered Win Rate",
                        "value": f"{win_rate:.1f}%",
                        "sub": "Closed outcomes",
                        "delta": "",
                        "tone": "up" if win_rate >= 50.0 else "",
                    },
                    {
                        "label": "Filtered Net P&L",
                        "value": format_inr(net_sum),
                        "sub": "After fees",
                        "delta": "",
                        "tone": "up" if net_sum >= 0 else "down",
                    },
                ]
            )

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

                st.dataframe(
                    pd.DataFrame(journal_rows),
                    hide_index=True,
                    height=420,
                    alt="Trading journal table with R-multiples, P&L, strategy tags, and editable notes",
                    column_config={
                        "Journal": st.column_config.ButtonColumn(
                            "Entry", key="journal_open_btn", type="secondary"
                        ),
                        "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                        "Price": st.column_config.NumberColumn("Fill (₹)", format="₹%.2f"),
                        "Net P&L": st.column_config.NumberColumn("Net P&L (₹)", format="₹%.2f"),
                        "R-Mult": st.column_config.NumberColumn("R-Mult", format="%.2fR"),
                        "Strategy": st.column_config.MultiselectColumn("Strategy", color="auto"),
                        "Tag": st.column_config.MultiselectColumn("Outcome", color="auto"),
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

            if closed_filtered:
                d1, d2 = st.columns([1.2, 1.0], gap="medium")
                with d1:
                    with st.container(border=True, height="stretch"):
                        card_header("Daily realized P&L", "Session profit and loss")
                        daily_df = compute_daily_pnl_summary(closed_filtered)
                        st.echarts_chart(
                            build_echarts_daily_pnl_option(daily_df),
                            height=275,
                            alt="Daily net profit and loss bar chart across trading sessions",
                        )
                with d2:
                    with st.container(border=True, height="stretch"):
                        card_header("Execution discipline", "P&L impact by outcome tag")
                        outcome_df = compute_outcome_breakdown(closed_filtered)
                        st.dataframe(
                            outcome_df,
                            hide_index=True,
                            height=275,
                            alt="Net P&L and win rate grouped by execution outcome tag",
                            column_config={
                                "Win Rate (%)": st.column_config.NumberColumn("Win %", format="%.1f%%"),
                                "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                                "Avg P&L (₹)": st.column_config.NumberColumn("Avg P&L", format="₹%.2f"),
                            },
                        )
else:
    closed_trades = [t for t in trade_log if t["side"] == "SELL"]
    if not strategies:
        st.info("No strategies in your playbook yet. Click 'New strategy' above to add one.")
    else:
        with st.grid(2, gap="medium"):
            for strat in strategies:
                sid = int(strat["id"])
                name = str(strat["name"])
                matching = [t for t in closed_trades if str(t["strategy_tag"]) == name]
                wins = [float(t["net_pnl"]) for t in matching if float(t["net_pnl"]) > 0]
                net_pnl = sum(float(t["net_pnl"]) for t in matching)
                win_rate = (len(wins) / len(matching) * 100.0) if matching else 0.0

                with st.container(border=True, height="stretch"):
                    with st.container(horizontal=True, vertical_alignment="center"):
                        st.markdown(f"**{name}**")
                        st.markdown(
                            f":blue-badge[{strat['timeframe']}] :green-badge[R:R {strat['target_rr']}]"
                        )
                        st.space("stretch")
                        action = st.menu_button(
                            ":material/more_vert:",
                            options=[":material/edit: Edit notes", ":material/delete: Delete"],
                            type="tertiary",
                            key=f"strat_menu_{sid}",
                            help="Strategy actions",
                        )

                    if action == ":material/edit: Edit notes":
                        open_strategy_editor_drawer(user_id, strat)
                    elif action == ":material/delete: Delete":
                        delete_strategy(DB_PATH, user_id, sid)
                        st.toast(f"Deleted strategy '{name}'")
                        st.rerun()

                    pnl_color = "green" if net_pnl >= 0 else "red"
                    st.markdown(
                        f"Trades: **{len(matching)}** · Win rate: **{win_rate:.1f}%** · "
                        f"Net P&L: :{pnl_color}-badge[{format_inr(net_pnl)}]"
                    )
                    st.markdown(strat["playbook_notes"] or "_No playbook notes added yet._")
                    st.space("stretch")
                    st.caption(f"Updated {str(strat['updated_at'])[:16].replace('T', ' ')}")
