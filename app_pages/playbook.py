"""Strategy Playbook page: maintain strategy rules, notes, and live edge stats."""

from __future__ import annotations

from typing import Any

import streamlit as st

from core.db import delete_strategy, get_strategies, get_trade_log
from core.ui import DB_PATH, format_inr, open_strategy_editor_drawer

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

strategies = get_strategies(DB_PATH, user_id)
closed_trades = get_trade_log(DB_PATH, user_id, side="SELL")

with st.container(horizontal=True, vertical_alignment="center"):
    with st.container(gap=None):
        st.markdown("### Strategy playbook")
        st.caption(
            "Store setup criteria, risk rules, and notes for every strategy—shown automatically on your Trade Desk."
        )
    st.space("stretch")
    if st.button(
        "New strategy",
        type="primary",
        icon=":material/add:",
        key="new_strategy_btn",
    ):
        open_strategy_editor_drawer(user_id, None)

if not strategies:
    st.info("No strategies in your playbook yet. Click 'New strategy' to add one.")
    st.stop()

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
                st.markdown(f":blue-badge[{strat['timeframe']}] :green-badge[R:R {strat['target_rr']}]")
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

            pnl_badge_color = "green" if net_pnl >= 0 else "red"
            st.markdown(
                f"Closed trades: **{len(matching)}** · Win rate: **{win_rate:.1f}%** · "
                f"Net P&L: :{pnl_badge_color}-badge[{format_inr(net_pnl)}]"
            )
            st.markdown(strat["playbook_notes"] or "_No playbook notes added yet._")
            st.space("stretch")
            st.caption(f"Last updated {str(strat['updated_at'])[:16].replace('T', ' ')}")
