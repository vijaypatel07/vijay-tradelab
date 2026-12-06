"""Primary Trade Execution & Trading Journal Terminal (Market & Limit/GTT orders)."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from core.charges import VALID_CHARGE_MODES, calculate_indian_charges
from core.db import (
    add_to_watchlist,
    get_pending_orders,
    get_positions,
    get_strategies,
    get_wallet_balance,
    get_watchlist,
    remove_from_watchlist,
)
from core.engine import (
    SETUP_OUTCOME_TAGS,
    cancel_limit_order,
    compute_position_size_for_risk,
    compute_risk_reward_metrics,
    enrich_open_positions,
    execute_buy,
    execute_sell,
    get_symbol_sector,
    place_limit_order,
)
from core.market_data import POPULAR_NSE_STOCKS, normalize_indian_symbol
from core.ui import (
    DB_PATH,
    cached_quote,
    card_header,
    format_inr,
    open_exit_journal_dialog,
    open_position_edit_dialog,
    open_strategy_editor_drawer,
    render_stock_scorecard_html,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

watchlist = get_watchlist(DB_PATH, user_id)
positions = get_positions(DB_PATH, user_id)
open_orders = get_pending_orders(DB_PATH, user_id, status="OPEN")
strategies = get_strategies(DB_PATH, user_id)
strategy_map = {str(s["name"]): s for s in strategies}
strategy_names = list(strategy_map.keys()) or ["Breakout", "Swing", "Discretionary"]
cash_balance = get_wallet_balance(DB_PATH, user_id)

catalog = list(dict.fromkeys([*watchlist, *POPULAR_NSE_STOCKS]))
default_sym = watchlist[0] if watchlist else "RELIANCE.NS"
if "active_symbol" not in st.session_state or not st.session_state["active_symbol"]:
    st.session_state["active_symbol"] = default_sym

st.session_state.setdefault("desk_symbol_picker", str(st.session_state["active_symbol"]))
st.session_state.setdefault("desk_qty", 10)
st.session_state.setdefault("desk_order_side", "BUY")
st.session_state.setdefault("desk_order_type", "MARKET")

if st.session_state.pop("_clear_desk_journal_next_run", False):
    st.session_state["desk_journal_notes"] = ""


def _on_symbol_picker_change() -> None:
    picked = st.session_state.get("desk_symbol_picker")
    if picked:
        norm = normalize_indian_symbol(str(picked))
        if norm:
            st.session_state["active_symbol"] = norm


def _on_qty_pill_change() -> None:
    pill = st.session_state.get("desk_qty_preset")
    if pill is not None:
        st.session_state["desk_qty"] = int(pill)


def _apply_risk_qty(suggested_qty: int) -> None:
    if suggested_qty > 0:
        st.session_state["desk_qty"] = int(suggested_qty)


def _select_symbol_from_marketwatch() -> None:
    click = st.session_state.get("watch_select_btn")
    if click is not None and isinstance(click.get("row"), int):
        rows = st.session_state.get("_watch_symbols_snapshot", [])
        idx = click["row"]
        if 0 <= idx < len(rows):
            sym = rows[idx]
            st.session_state["active_symbol"] = sym
            st.session_state["desk_symbol_picker"] = sym


left_col, right_col = st.columns([1.05, 1.95], gap="medium")

with left_col:
    with st.container(border=True, key="watchlist_panel"):
        mw_hdr = card_header("Marketwatch", "Select stock to trade")
        list_mode = mw_hdr.segmented_control(
            "List source",
            options=["Pinned", "NIFTY"],
            default="Pinned",
            required=True,
            label_visibility="collapsed",
            key="mw_list_mode",
        )

        active_symbol = str(st.session_state["active_symbol"])
        if active_symbol not in catalog:
            catalog.insert(0, active_symbol)
        if st.session_state.get("desk_symbol_picker") not in catalog:
            st.session_state["desk_symbol_picker"] = active_symbol

        with st.container(horizontal=True, vertical_alignment="bottom"):
            st.selectbox(
                "Search or type NSE/BSE ticker",
                options=catalog,
                accept_new_options=True,
                key="desk_symbol_picker",
                on_change=_on_symbol_picker_change,
                placeholder="Type RELIANCE, TCS.BO, INFY...",
            )
            in_watch = active_symbol in watchlist
            if in_watch:
                if st.button(
                    "",
                    icon=":material/bookmark_remove:",
                    help="Remove from watchlist",
                    key="pin_toggle_btn",
                ):
                    remove_from_watchlist(DB_PATH, user_id, active_symbol)
                    st.rerun()
            else:
                if st.button(
                    "",
                    icon=":material/bookmark_add:",
                    help="Pin to watchlist",
                    key="pin_toggle_btn",
                ):
                    add_to_watchlist(DB_PATH, user_id, active_symbol)
                    st.toast(f"Pinned {active_symbol}")
                    st.rerun()

        display_syms = watchlist if list_mode == "Pinned" else POPULAR_NSE_STOCKS[:14]
        watch_rows: list[dict[str, Any]] = []
        for sym in display_syms:
            snap = cached_quote(sym)
            watch_rows.append(
                {
                    "Trade": ":material/bolt: Trade",
                    "Symbol": sym.replace(".NS", ""),
                    "LTP": snap.get("ltp"),
                    "Chg %": snap.get("change_pct"),
                }
            )
        st.session_state["_watch_symbols_snapshot"] = list(display_syms)

        if watch_rows:
            st.dataframe(
                pd.DataFrame(watch_rows),
                hide_index=True,
                height=525,
                alt="Marketwatch stock prices with quick trade action",
                column_config={
                    "Trade": st.column_config.ButtonColumn(
                        "Action",
                        on_click=_select_symbol_from_marketwatch,
                        key="watch_select_btn",
                        type="tertiary",
                    ),
                    "Symbol": st.column_config.TextColumn("Stock", pinned=True),
                    "LTP": st.column_config.NumberColumn("LTP (₹)", format="₹%.2f"),
                    "Chg %": st.column_config.NumberColumn("Chg", format="%.2f%%"),
                },
            )
        else:
            st.caption("No pinned stocks yet. Select a stock above and click the bookmark icon.")

with right_col:
    active_symbol = str(st.session_state["active_symbol"])
    quote = cached_quote(active_symbol)
    live_ltp = quote.get("ltp")
    sector = get_symbol_sector(active_symbol)
    open_pos = next((p for p in positions if p["symbol"] == active_symbol), None)

    render_stock_scorecard_html(active_symbol, sector, quote, open_pos)
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button(
            "Fundamentals",
            icon=":material/query_stats:",
            type="tertiary",
            key="desk_to_screener_btn",
        ):
            st.session_state["screener_focus_symbol"] = active_symbol
            st.switch_page("app_pages/screener.py")
        if st.button(
            "Superchart",
            icon=":material/candlestick_chart:",
            type="tertiary",
            key="jump_to_chart_btn",
        ):
            st.session_state["analytics_charts_mode"] = "Market Charts"
            st.switch_page("app_pages/analytics_charts.py")

    with st.container(border=True, key="order_panel"):
        # Row 1: Order Side, Order Type (Market vs Limit), Product (CNC / MIS / Raw)
        c_top1, c_top2, c_top3 = st.columns([0.95, 1.05, 1.1], vertical_alignment="bottom")
        with c_top1:
            side = st.segmented_control(
                "Side",
                options=["BUY", "SELL"],
                required=True,
                key="desk_order_side",
            )
        with c_top2:
            order_type = st.segmented_control(
                "Order type",
                options=["MARKET", "LIMIT"],
                required=True,
                key="desk_order_type",
            )
        with c_top3:
            product_mode = st.selectbox(
                "Product / fee model",
                options=list(VALID_CHARGE_MODES),
                index=list(VALID_CHARGE_MODES).index(user["charge_mode"]),
                format_func=lambda m: {
                    "delivery": "Delivery (CNC · Investing)",
                    "intraday": "Intraday (MIS · Trading)",
                    "raw": "Zero-Fee Sim (Raw)",
                }[m],
                key="desk_product_mode",
            )

        # Row 2: Price + Quantity + Quick Qty Pills
        use_custom_price = False
        if order_type == "MARKET" and live_ltp is not None:
            use_custom_price = st.toggle(
                "Override live LTP with custom fill price",
                value=False,
                key="desk_custom_price_toggle",
            )

        c_price, c_qty, c_presets = st.columns([1.15, 0.95, 1.5], vertical_alignment="bottom")
        with c_price:
            default_price = (
                float(live_ltp)
                if live_ltp is not None
                else (float(open_pos["avg_entry_price"]) if open_pos else 100.0)
            )
            if order_type == "LIMIT":
                exec_price = st.number_input(
                    "Limit trigger price (₹)",
                    min_value=0.05,
                    value=default_price,
                    step=0.5,
                    key="desk_limit_price",
                )
            elif use_custom_price or live_ltp is None:
                exec_price = st.number_input(
                    "Fill price (₹)",
                    min_value=0.05,
                    value=default_price,
                    step=0.5,
                    key="desk_manual_price",
                )
            else:
                exec_price = float(live_ltp)
                st.number_input(
                    "Live market price (₹)",
                    value=exec_price,
                    disabled=True,
                    key=f"desk_live_price_{active_symbol}_{side}",
                )
        with c_qty:
            qty = st.number_input(
                "Quantity",
                min_value=1,
                max_value=1_000_000,
                step=1,
                key="desk_qty",
            )
        with c_presets:
            preset_opts = [1, 5, 10, 25, 50, 100]
            if side == "SELL" and open_pos is not None:
                held = int(open_pos["quantity"])
                if held not in preset_opts:
                    preset_opts = sorted({1, 5, 10, 25, held})
            st.pills(
                "Quick quantity",
                options=preset_opts,
                key="desk_qty_preset",
                on_change=_on_qty_pill_change,
            )

        # Row 3: Bracket SL / Target & Risk-Based Position Sizer (for BUY orders)
        sl_val: float | None = None
        tgt_val: float | None = None
        if side == "BUY":
            c_sl, c_tgt, c_rr = st.columns([1.0, 1.0, 1.4], vertical_alignment="bottom")
            with c_sl:
                sl_in = st.number_input(
                    "Stop-loss (₹, 0 = none)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key="desk_sl",
                )
                sl_val = float(sl_in) if sl_in > 0 else None
            with c_tgt:
                tgt_in = st.number_input(
                    "Target (₹, 0 = none)",
                    min_value=0.0,
                    value=0.0,
                    step=1.0,
                    key="desk_tgt",
                )
                tgt_val = float(tgt_in) if tgt_in > 0 else None
            with c_rr:
                rr = compute_risk_reward_metrics(exec_price, int(qty), sl_val, tgt_val)
                with st.container(horizontal=True, vertical_alignment="center"):
                    if rr["rr_ratio"] is not None:
                        st.caption(
                            f"Risk ₹{rr['risk_inr']:,.0f} · Reward ₹{rr['reward_inr']:,.0f} · "
                            f":green-badge[1:{rr['rr_ratio']}]"
                        )
                    elif rr["risk_inr"] is not None:
                        st.caption(f"Risk: **₹{rr['risk_inr']:,.0f}**")
                    else:
                        st.caption("Set SL/Target")

                    with st.popover("Size", icon=":material/calculate:", help="Risk-based position sizer"):
                        if sl_val is None or sl_val >= exec_price:
                            st.caption("Set a Stop-loss below entry price first.")
                        else:
                            risk_budget = st.number_input(
                                "Max trade risk (₹)",
                                min_value=100.0,
                                value=round(max(500.0, cash_balance * 0.01), 0),
                                step=250.0,
                                key="risk_budget_inr",
                            )
                            suggested = compute_position_size_for_risk(
                                exec_price, sl_val, float(risk_budget), cash_balance
                            )
                            st.markdown(
                                f"Suggested size: **{suggested} shares** "
                                f"(risk/sh ₹{exec_price - sl_val:,.2f})"
                            )
                            st.button(
                                f"Apply {suggested} qty",
                                type="primary",
                                disabled=suggested <= 0,
                                on_click=_apply_risk_qty,
                                args=(suggested,),
                                width="stretch",
                                key="apply_risk_qty_btn",
                            )

        # Row 4: Strategy Playbook + Note Preview
        s_col1, s_col2 = st.columns([2.35, 1.0], vertical_alignment="bottom")
        with s_col1:
            selected_strategy = st.selectbox(
                "Strategy",
                options=strategy_names,
                key="desk_strategy",
            )
        with s_col2:
            if st.button(
                "Edit rule",
                icon=":material/menu_book:",
                width="stretch",
                key="edit_selected_strat_btn",
            ):
                open_strategy_editor_drawer(user_id, strategy_map.get(selected_strategy))

        strat_obj = strategy_map.get(selected_strategy)
        if strat_obj and strat_obj.get("playbook_notes"):
            st.info(
                f"{strat_obj['playbook_notes']} "
                f"({strat_obj.get('timeframe', 'Swing')} · Target {strat_obj.get('target_rr', '1:2')})",
                title=f"Playbook: {selected_strategy}",
                icon=":material/strategy:",
            )

        # Row 5: Conviction + Trading Journal Thought Box
        j_c1, j_c2 = st.columns([1.25, 1.75], vertical_alignment="center")
        with j_c1:
            st.markdown("Conviction rating")
            conv_idx = st.feedback("stars", default=2, key="desk_conviction")
            conviction = (conv_idx + 1) if conv_idx is not None else 3
        with j_c2:
            if side == "SELL" and order_type == "MARKET":
                sell_setup_tag = st.selectbox(
                    "Execution / outcome tag",
                    options=SETUP_OUTCOME_TAGS,
                    key="desk_sell_outcome_tag",
                )
            else:
                sell_setup_tag = ""

        journal_notes = st.text_area(
            "Trade journal note (thesis, setup trigger & invalidation)"
            if side == "BUY"
            else "Exit journal note (reason for selling & lesson learned)",
            placeholder=(
                "Write your thoughts here before executing: What confirms your setup? Where are you wrong?"
                if side == "BUY"
                else "Document your exit reasoning, discipline, and lesson learned..."
            ),
            height=90,
            key="desk_journal_notes",
        )

        turnover = round(float(qty) * float(exec_price), 2)
        charges = calculate_indian_charges(turnover, side, product_mode)
        net_cash_impact = (
            turnover + charges.total if side == "BUY" else max(0.0, turnover - charges.total)
        )

        st.caption(
            f"Order value **{format_inr(turnover)}** · Fees ({product_mode}) **₹{charges.total:,.2f}** · "
            f"{'Total debit' if side == 'BUY' else 'Net credit'} **{format_inr(net_cash_impact)}** · "
            f"Free cash **{format_inr(cash_balance)}**"
        )

        if order_type == "MARKET":
            if side == "BUY":
                if st.button(
                    f"BUY {int(qty)} {active_symbol} @ ₹{exec_price:,.2f} (Market)",
                    icon=":material/trending_up:",
                    width="stretch",
                    key="exec_buy_btn",
                ):
                    try:
                        res = execute_buy(
                            db_path=DB_PATH,
                            user_id=user_id,
                            symbol=active_symbol,
                            quantity=int(qty),
                            price=float(exec_price),
                            stop_loss=sl_val,
                            target_price=tgt_val,
                            strategy_tag=selected_strategy,
                            notes=journal_notes,
                            conviction=conviction,
                            charge_mode=product_mode,
                        )
                    except ValueError as exc:
                        st.error(str(exc), icon=":material/error:")
                    else:
                        st.session_state["_clear_desk_journal_next_run"] = True
                        st.toast(
                            f"Bought {res.quantity} {res.symbol} @ ₹{res.price:,.2f}",
                            icon=":material/check_circle:",
                        )
                        st.rerun()
            else:
                if st.button(
                    f"SELL {int(qty)} {active_symbol} @ ₹{exec_price:,.2f} (Market)",
                    icon=":material/sell:",
                    width="stretch",
                    key="exec_sell_btn",
                ):
                    try:
                        res = execute_sell(
                            db_path=DB_PATH,
                            user_id=user_id,
                            symbol=active_symbol,
                            quantity=int(qty),
                            price=float(exec_price),
                            strategy_tag=selected_strategy,
                            lesson_notes=journal_notes,
                            setup_tag=sell_setup_tag,
                            conviction=conviction,
                            charge_mode=product_mode,
                        )
                    except ValueError as exc:
                        st.error(str(exc), icon=":material/error:")
                    else:
                        st.session_state["_clear_desk_journal_next_run"] = True
                        st.toast(
                            f"Sold {res.quantity} {res.symbol} · Net {format_inr(res.net_pnl)}",
                            icon=":material/check_circle:",
                        )
                        st.rerun()
        else:
            btn_key = "exec_buy_btn" if side == "BUY" else "exec_sell_btn"
            if st.button(
                f"Place {side} LIMIT order · {int(qty)} {active_symbol} @ ₹{exec_price:,.2f}",
                icon=":material/schedule:",
                width="stretch",
                key=btn_key,
            ):
                try:
                    place_limit_order(
                        db_path=DB_PATH,
                        user_id=user_id,
                        symbol=active_symbol,
                        side=side,
                        quantity=int(qty),
                        limit_price=float(exec_price),
                        stop_loss=sl_val if side == "BUY" else None,
                        target_price=tgt_val if side == "BUY" else None,
                        strategy_tag=selected_strategy,
                        notes=journal_notes,
                        conviction=conviction,
                        charge_mode=product_mode,
                    )
                except ValueError as exc:
                    st.error(str(exc), icon=":material/error:")
                else:
                    st.session_state["_clear_desk_journal_next_run"] = True
                    st.toast(
                        f"Queued {side} limit order for {active_symbol} @ ₹{exec_price:,.2f}",
                        icon=":material/check_circle:",
                    )
                    st.rerun()

# Lower Section: Open Positions & Pending Limit Orders
with st.container(border=True):
    hdr = card_header(
        "Positions & open orders",
        f"{len(positions)} active holdings · {len(open_orders)} pending limit orders",
    )
    book_view = hdr.segmented_control(
        "Order book view",
        options=["Positions", "Limit Orders"],
        default="Positions",
        required=True,
        label_visibility="collapsed",
        key="desk_book_view",
    )

    if book_view == "Positions":
        if positions:
            ltp_map: dict[str, float] = {}
            for pos in positions:
                snap = cached_quote(pos["symbol"])
                if snap.get("ltp") is not None:
                    ltp_map[pos["symbol"]] = float(snap["ltp"])
            enriched = enrich_open_positions(positions, ltp_map)

            pos_rows = [
                {
                    "Exit": ":material/sell: Exit",
                    "Notes": ":material/edit_note: Edit",
                    "Symbol": p["symbol"],
                    "Qty": p["quantity"],
                    "Avg Entry": p["avg_entry_price"],
                    "LTP": p["ltp"],
                    "Unrealized P&L": p["unrealized_pnl"],
                    "P&L %": p["unrealized_pct"],
                    "SL": p["stop_loss"],
                    "Target": p["target_price"],
                    "Strategy": [p["strategy_tag"]],
                    "Thesis": p["trade_notes"] or "—",
                }
                for p in enriched
            ]
            st.dataframe(
                pd.DataFrame(pos_rows),
                hide_index=True,
                alt="Open equity positions with live MTM, risk levels, strategy tags, and exit or edit actions",
                column_config={
                    "Exit": st.column_config.ButtonColumn(
                        "Exit", key="pos_exit_btn", type="primary"
                    ),
                    "Notes": st.column_config.ButtonColumn(
                        "Journal", key="pos_edit_btn", type="secondary"
                    ),
                    "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                    "Avg Entry": st.column_config.NumberColumn("Avg Entry", format="₹%.2f"),
                    "LTP": st.column_config.NumberColumn("LTP", format="₹%.2f"),
                    "Unrealized P&L": st.column_config.NumberColumn("MTM P&L", format="₹%.2f"),
                    "P&L %": st.column_config.NumberColumn("P&L %", format="%.2f%%"),
                    "SL": st.column_config.NumberColumn("Stop-Loss", format="₹%.2f"),
                    "Target": st.column_config.NumberColumn("Target", format="₹%.2f"),
                    "Strategy": st.column_config.MultiselectColumn("Strategy", color="auto"),
                },
            )

            exit_click = st.session_state.get("pos_exit_btn")
            if exit_click is not None and isinstance(exit_click.get("row"), int):
                r_idx = exit_click["row"]
                if 0 <= r_idx < len(enriched):
                    chosen = enriched[r_idx]
                    open_exit_journal_dialog(user, chosen, float(chosen["ltp"]))

            edit_click = st.session_state.get("pos_edit_btn")
            if edit_click is not None and isinstance(edit_click.get("row"), int):
                r_idx = edit_click["row"]
                if 0 <= r_idx < len(enriched):
                    chosen = enriched[r_idx]
                    open_position_edit_dialog(user, chosen, strategy_names)
        else:
            st.caption("No open positions currently held.")
    else:
        if open_orders:
            ord_rows = [
                {
                    "Cancel": ":material/close: Cancel",
                    "Symbol": o["symbol"],
                    "Side": o["side"],
                    "Qty": o["quantity"],
                    "Limit Price": o["limit_price"],
                    "SL": o["stop_loss"],
                    "Target": o["target_price"],
                    "Product": o["charge_mode"],
                    "Strategy": [o["strategy_tag"]],
                    "Note": o["notes"] or "—",
                }
                for o in open_orders
            ]
            st.dataframe(
                pd.DataFrame(ord_rows),
                hide_index=True,
                alt="Queued limit orders waiting for price trigger",
                column_config={
                    "Cancel": st.column_config.ButtonColumn(
                        "Action", key="desk_cancel_limit_btn", type="secondary"
                    ),
                    "Limit Price": st.column_config.NumberColumn("Limit (₹)", format="₹%.2f"),
                    "SL": st.column_config.NumberColumn("SL (₹)", format="₹%.2f"),
                    "Target": st.column_config.NumberColumn("Target (₹)", format="₹%.2f"),
                    "Strategy": st.column_config.MultiselectColumn("Strategy", color="auto"),
                },
            )
            cancel_click = st.session_state.get("desk_cancel_limit_btn")
            if cancel_click is not None and isinstance(cancel_click.get("row"), int):
                r_idx = cancel_click["row"]
                if 0 <= r_idx < len(open_orders):
                    cancel_limit_order(DB_PATH, user_id, int(open_orders[r_idx]["id"]))
                    st.toast("Cancelled pending limit order.")
                    st.rerun()
        else:
            st.caption("No pending limit orders queued.")
