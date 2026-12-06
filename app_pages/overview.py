"""Command Center Overview: portfolio telemetry, watchlist pulse, pending orders, and recent journal."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from core.db import (
    get_net_deposits,
    get_pending_orders,
    get_positions,
    get_trade_log,
    get_wallet_balance,
    get_watchlist,
)
from core.engine import (
    cancel_limit_order,
    compute_analytics_summary,
    enrich_open_positions,
)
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
trade_log = get_trade_log(DB_PATH, user_id)
closed_trades = [t for t in trade_log if t["side"] == "SELL"]
open_orders = get_pending_orders(DB_PATH, user_id, status="OPEN")
watchlist = get_watchlist(DB_PATH, user_id)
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

unr = float(summary["unrealized_pnl"])
real_net = float(summary["realized_net_pnl"])
ret_pct = float(summary["total_return_pct"])

render_futuristic_kpi_cards(
    [
        {
            "label": "Total Net Worth",
            "value": format_inr(summary["total_equity"]),
            "sub": f"Holdings {format_inr(summary['holdings_market_value'])}",
            "delta": f"{ret_pct:+.2f}%",
            "tone": "up" if ret_pct >= 0 else "down",
        },
        {
            "label": "Free Cash Margin",
            "value": format_inr(summary["cash_balance"]),
            "sub": f"Invested {format_inr(summary['invested_value'])}",
            "delta": f"{len(open_orders)} pending",
        },
        {
            "label": "Unrealized MTM",
            "value": format_inr(unr),
            "sub": f"{len(enriched)} open positions",
            "delta": "LIVE MTM",
            "tone": "up" if unr >= 0 else "down",
        },
        {
            "label": "Realized Net P&L",
            "value": format_inr(real_net),
            "sub": f"{summary['total_closed_trades']} closed trades",
            "delta": f"WR {summary['win_rate_pct']:.1f}%",
            "tone": "up" if real_net >= 0 else "down",
        },
        {
            "label": "Max Drawdown",
            "value": format_inr(summary["max_drawdown_inr"]),
            "sub": f"Fees paid {format_inr(summary['total_charges_paid'])}",
            "delta": f"-{summary['max_drawdown_pct']:.2f}%",
            "tone": "down" if summary["max_drawdown_pct"] > 0 else "",
        },
    ]
)

# Capital deployment visual bar + quick launch actions
total_eq = max(1.0, float(summary["total_equity"]))
invested_pct = min(100.0, round((float(summary["holdings_market_value"]) / total_eq) * 100.0, 1))
cash_pct = round(100.0 - invested_pct, 1)

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(
            f"**Capital allocation** · `{invested_pct:.1f}%` deployed in equities · `{cash_pct:.1f}%` liquid cash"
        )
        st.space("stretch")
        if st.button("New trade", type="primary", icon=":material/bolt:", key="ov_new_trade_btn"):
            st.switch_page("app_pages/trade_desk.py")
        if st.button("Add funds", icon=":material/account_balance_wallet:", key="ov_funds_btn"):
            st.switch_page("app_pages/portfolio_funds.py")
        if st.button("Screen stocks", icon=":material/query_stats:", key="ov_screen_btn"):
            st.switch_page("app_pages/screener.py")

    st.html(
        f"""
        <div class="nt-alloc-bar">
            <div class="nt-alloc-invested" style="width:{invested_pct}%;"></div>
            <div class="nt-alloc-cash" style="width:{cash_pct}%;"></div>
        </div>
        """
    )

col_left, col_right = st.columns([1.35, 1.0], gap="medium")

with col_left:
    with st.container(border=True):
        hdr = card_header("Watchlist pulse", "Click Trade to jump into the execution pad")
        hdr.caption(f"{len(watchlist)} stocks")

        watch_rows: list[dict[str, Any]] = []
        watch_syms: list[str] = []
        for sym in watchlist[:10]:
            snap = cached_quote(sym)
            watch_syms.append(sym)
            above = snap.get("above_ema20")
            trend = "Bullish (>20 EMA)" if above is True else ("Weak (<20 EMA)" if above is False else "—")
            watch_rows.append(
                {
                    "Go": ":material/bolt: Trade",
                    "Symbol": sym,
                    "LTP": snap.get("ltp"),
                    "1D %": snap.get("change_pct"),
                    "1M %": snap.get("month_return_pct"),
                    "Trend": trend,
                }
            )
        if watch_rows:
            st.dataframe(
                pd.DataFrame(watch_rows),
                hide_index=True,
                height=280,
                alt="Watchlist price pulse with 1-day, 1-month return and 20 EMA trend",
                column_config={
                    "Go": st.column_config.ButtonColumn(
                        "Action", key="ov_watch_trade_btn", type="tertiary"
                    ),
                    "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                    "LTP": st.column_config.NumberColumn("LTP (₹)", format="₹%.2f"),
                    "1D %": st.column_config.NumberColumn("1D %", format="%.2f%%"),
                    "1M %": st.column_config.NumberColumn("1M %", format="%.2f%%"),
                },
            )
            ov_click = st.session_state.get("ov_watch_trade_btn")
            if ov_click is not None and isinstance(ov_click.get("row"), int):
                r_idx = ov_click["row"]
                if 0 <= r_idx < len(watch_syms):
                    chosen_sym = watch_syms[r_idx]
                    st.session_state["active_symbol"] = chosen_sym
                    st.session_state["desk_symbol_picker"] = chosen_sym
                    st.switch_page("app_pages/trade_desk.py")
        else:
            st.caption("Your watchlist is empty. Pin stocks from the Trade Desk or Screener.")

    with st.container(border=True):
        card_header("Active holdings", f"{len(enriched)} open positions")
        if enriched:
            pos_df = pd.DataFrame(
                [
                    {
                        "Symbol": p["symbol"],
                        "Qty": p["quantity"],
                        "Avg": p["avg_entry_price"],
                        "LTP": p["ltp"],
                        "MTM P&L": p["unrealized_pnl"],
                        "P&L %": p["unrealized_pct"],
                        "Strategy": [p["strategy_tag"]],
                    }
                    for p in enriched
                ]
            )
            st.dataframe(
                pos_df,
                hide_index=True,
                alt="Summary of active open holdings and unrealized MTM",
                column_config={
                    "Avg": st.column_config.NumberColumn("Avg (₹)", format="₹%.2f"),
                    "LTP": st.column_config.NumberColumn("LTP (₹)", format="₹%.2f"),
                    "MTM P&L": st.column_config.NumberColumn("MTM (₹)", format="₹%.2f"),
                    "P&L %": st.column_config.NumberColumn("P&L %", format="%.2f%%"),
                    "Strategy": st.column_config.MultiselectColumn("Strategy", color="auto"),
                },
            )
        else:
            st.caption("No open positions held right now.")

with col_right:
    with st.container(border=True):
        card_header("Pending limit / GTT orders", "Auto-fills when candle price hits limit")
        if open_orders:
            ord_df = pd.DataFrame(
                [
                    {
                        "Cancel": ":material/close: Cancel",
                        "Symbol": o["symbol"],
                        "Side": o["side"],
                        "Qty": o["quantity"],
                        "Limit": o["limit_price"],
                    }
                    for o in open_orders
                ]
            )
            st.dataframe(
                ord_df,
                hide_index=True,
                alt="Pending open limit orders waiting for execution",
                column_config={
                    "Cancel": st.column_config.ButtonColumn(
                        "Action", key="ov_cancel_limit_btn", type="tertiary"
                    ),
                    "Limit": st.column_config.NumberColumn("Limit (₹)", format="₹%.2f"),
                },
            )
            c_click = st.session_state.get("ov_cancel_limit_btn")
            if c_click is not None and isinstance(c_click.get("row"), int):
                r_idx = c_click["row"]
                if 0 <= r_idx < len(open_orders):
                    cancel_limit_order(DB_PATH, user_id, int(open_orders[r_idx]["id"]))
                    st.toast("Limit order cancelled.")
                    st.rerun()
        else:
            st.caption("No open limit orders queued.")

    with st.container(border=True):
        j_hdr = card_header("Recent journal entries", "Latest thoughts & closed outcomes")
        if j_hdr.button("All entries", type="tertiary", key="ov_all_journal_btn"):
            st.switch_page("app_pages/journal_playbook.py")

        recent = list(reversed(trade_log[-5:]))
        if recent:
            cards_html: list[str] = []
            for t in recent:
                side = str(t["side"])
                net_pnl = float(t["net_pnl"])
                if side == "SELL":
                    badge_cls = "nt-badge-up" if net_pnl >= 0 else "nt-badge-down"
                    right_label = html.escape(format_inr(net_pnl))
                else:
                    badge_cls = ""
                    right_label = f"₹{float(t['price']):,.2f}"
                note_preview = html.escape(str(t.get("lesson_notes") or t.get("notes") or "No note recorded")[:90])
                cards_html.append(
                    f"""
                    <div style="padding:8px 10px;border:1px solid var(--nt-border);border-radius:8px;margin-bottom:6px;background:var(--nt-elevated);">
                        <div style="display:flex;justify-content:space-between;align-items:center;font-size:12.5px;">
                            <span><strong>{html.escape(str(t['symbol']))}</strong> · <span class="nt-badge {badge_cls}">{side} x{int(t['quantity'])}</span> <span style="color:var(--nt-muted);">{html.escape(str(t['strategy_tag']))}</span></span>
                            <span class="nt-mono" style="font-weight:600;">{right_label}</span>
                        </div>
                        <div style="font-size:11.5px;color:var(--nt-muted);margin-top:4px;">{note_preview}</div>
                    </div>
                    """
                )
            st.html("".join(cards_html))
        else:
            st.caption("Log your first trade on the Trade Desk to populate your trading diary.")
