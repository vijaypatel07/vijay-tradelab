"""Main Streamlit entrypoint and multipage router for NSE TradeDesk & Investing Terminal."""

from __future__ import annotations

import streamlit as st

from core.charges import VALID_CHARGE_MODES
from core.db import (
    get_net_deposits,
    get_positions,
    get_trade_log,
    get_user,
    get_wallet_balance,
    init_db,
    reset_user_account,
    update_user_charge_mode,
)
from core.engine import compute_analytics_summary, enrich_open_positions
from core.market_data import has_nselib
from core.ui import (
    DB_PATH,
    cached_ohlcv,
    cached_quote,
    format_inr,
    load_terminal_styles,
    render_futuristic_topbar,
    run_session_automations,
)

st.set_page_config(
    page_icon=":material/candlestick_chart:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

init_db(DB_PATH)
load_terminal_styles()

auth_user = st.session_state.get("auth_user")
if auth_user is None:
    pg = st.navigation(
        [
            st.Page(
                "app_pages/auth_login.py",
                title="Sign In — NSE TradeDesk & Journal",
                icon=":material/login:",
                default=True,
            )
        ],
        position="hidden",
    )
    pg.run()
else:
    user = get_user(DB_PATH, int(auth_user["id"]))
    if user is None:
        st.session_state.pop("auth_user", None)
        st.rerun()

    st.session_state["auth_user"] = user
    user_id = int(user["id"])

    if st.session_state.get("sl_checked_for_user") != user_id:
        run_session_automations(user_id, user["charge_mode"])

    with st.sidebar:
        st.markdown(f"### :material/person: {user['username']}")
        st.caption(
            f"Capital: {format_inr(user['starting_capital'])} · "
            f"`nselib`: {'Available' if has_nselib() else 'Optional'}"
        )

        new_mode = st.selectbox(
            "Default brokerage model",
            options=list(VALID_CHARGE_MODES),
            index=list(VALID_CHARGE_MODES).index(user["charge_mode"]),
            key="sidebar_charge_mode",
        )
        if new_mode != user["charge_mode"]:
            update_user_charge_mode(DB_PATH, user_id, new_mode)
            st.rerun()

        st.selectbox(
            "Chart auto-refresh",
            options=[0, 15, 30, 60],
            index=2,
            format_func=lambda s: "Off (manual)" if s == 0 else f"Every {s}s",
            key="sidebar_refresh_secs",
        )

        with st.container(horizontal=True):
            if st.button("Refresh", icon=":material/refresh:", width="stretch"):
                cached_ohlcv.clear()
                cached_quote.clear()
                st.rerun()
            if st.button("Run Triggers", icon=":material/verified:", width="stretch"):
                cached_ohlcv.clear()
                run_session_automations(user_id, user["charge_mode"])
                st.rerun()

        with st.expander("Reset paper account", icon=":material/restart_alt:"):
            confirm_reset = st.checkbox("Confirm clear positions, orders & journal", key="confirm_reset_box")
            reset_cap = st.number_input(
                "Starting capital (₹)",
                min_value=10_000.0,
                value=float(user["starting_capital"]),
                step=50_000.0,
                key="reset_cap_input",
            )
            if st.button("Reset account", disabled=not confirm_reset, width="stretch"):
                reset_user_account(DB_PATH, user_id, new_starting_capital=float(reset_cap))
                st.session_state["sl_triggered_notices"] = []
                st.toast("Paper account reset complete.", icon=":material/check_circle:")
                st.rerun()

        if st.button("Sign out", icon=":material/logout:", width="stretch"):
            st.session_state.pop("auth_user", None)
            st.session_state.pop("sl_checked_for_user", None)
            st.session_state.pop("sl_triggered_notices", None)
            st.rerun()

    pages = [
        st.Page(
            "app_pages/overview.py",
            title="Overview",
            icon=":material/dashboard:",
            default=True,
            help="Portfolio net worth, watchlist pulse, pending limit orders, and recent journal notes.",
        ),
        st.Page(
            "app_pages/trade_desk.py",
            title="Trade Desk",
            icon=":material/bolt:",
            help="Select any NSE/BSE stock, place Market or Limit BUY/SELL orders, and log your thesis.",
        ),
        st.Page(
            "app_pages/portfolio_funds.py",
            title="Portfolio & Funds",
            icon=":material/account_balance_wallet:",
            help="Holdings allocation, virtual cash deposit/withdrawal ledger, and SIP wealth projector.",
        ),
        st.Page(
            "app_pages/screener.py",
            title="Screener",
            icon=":material/query_stats:",
            help="Filter NSE stocks by sector and EMA trend, and inspect Tickertape-style fundamentals.",
        ),
        st.Page(
            "app_pages/journal_playbook.py",
            title="Journal & Playbook",
            icon=":material/edit_note:",
            help="Review executed trades, R-multiples, daily P&L, and manage strategy playbook notes.",
        ),
        st.Page(
            "app_pages/analytics_charts.py",
            title="Analytics & Charts",
            icon=":material/monitoring:",
            help="Inspect equity curve, drawdown, strategy edge, and on-demand candlestick supercharts.",
        ),
    ]

    pg = st.navigation(pages, position="top")

    notices = st.session_state.get("sl_triggered_notices", [])
    if notices:
        for msg in notices:
            st.info(msg, title="Automated order / risk trigger", icon=":material/verified:")
        if st.button("Dismiss alerts", type="tertiary", key="dismiss_sl_alerts_btn"):
            st.session_state["sl_triggered_notices"] = []
            st.rerun()

    cash_balance = get_wallet_balance(DB_PATH, user_id)
    positions = get_positions(DB_PATH, user_id)
    closed_trades = get_trade_log(DB_PATH, user_id, side="SELL")
    net_deposits = get_net_deposits(DB_PATH, user_id)
    ltp_map: dict[str, float] = {}
    for pos in positions:
        snap = cached_quote(pos["symbol"])
        if snap.get("ltp") is not None:
            ltp_map[pos["symbol"]] = float(snap["ltp"])

    enriched_positions = enrich_open_positions(positions, ltp_map)
    summary = compute_analytics_summary(
        closed_trades=closed_trades,
        enriched_positions=enriched_positions,
        starting_capital=float(user["starting_capital"]),
        cash_balance=cash_balance,
        net_deposits=net_deposits,
    )
    render_futuristic_topbar(summary)

    pg.run()
