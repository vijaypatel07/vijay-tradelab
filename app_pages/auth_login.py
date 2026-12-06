"""Sign-in and account registration page."""

from __future__ import annotations

import streamlit as st

from core.charges import VALID_CHARGE_MODES
from core.db import authenticate_user, create_user
from core.ui import DB_PATH

_, center, _ = st.columns([0.9, 1.5, 0.9])

with center:
    st.title("NSE TradeDesk & Journal", icon=":material/candlestick_chart:", anchor=False)
    st.caption(
        "Institutional-style personal paper trading & trading journal for NSE/BSE equities. "
        "Isolated multi-user portfolios, strategy playbook notes, and performance analytics."
    )

    with st.container(border=True):
        mode = st.segmented_control(
            "Account action",
            options=["Sign in", "Create account"],
            default="Sign in",
            required=True,
            label_visibility="collapsed",
            width="stretch",
        )

        if mode == "Sign in":
            with st.form("login_form", border=False):
                username = st.text_input("Username", placeholder="e.g. trader_one")
                password = st.text_input("Password", type="password", placeholder="Enter password")
                submitted = st.form_submit_button(
                    "Sign in to TradeDesk",
                    type="primary",
                    icon=":material/login:",
                    width="stretch",
                )
            if submitted:
                user = authenticate_user(DB_PATH, username, password)
                if user is None:
                    st.error("Invalid username or password.", icon=":material/error:")
                else:
                    st.session_state["auth_user"] = user
                    st.session_state.pop("sl_checked_for_user", None)
                    st.session_state.pop("sl_triggered_notices", None)
                    st.rerun()
        else:
            with st.form("register_form", border=False):
                new_user = st.text_input(
                    "Choose username", placeholder="Min 3 characters (letters, numbers, _, -)"
                )
                c1, c2 = st.columns(2)
                with c1:
                    new_pw = st.text_input("Password", type="password", placeholder="Min 4 chars")
                with c2:
                    confirm_pw = st.text_input(
                        "Confirm password", type="password", placeholder="Re-enter password"
                    )
                c3, c4 = st.columns(2)
                with c3:
                    start_cap = st.number_input(
                        "Starting virtual capital (₹)",
                        min_value=10_000.0,
                        max_value=100_000_000.0,
                        value=500_000.0,
                        step=50_000.0,
                    )
                with c4:
                    charge_mode = st.selectbox(
                        "Brokerage model",
                        options=list(VALID_CHARGE_MODES),
                        format_func=lambda m: {
                            "delivery": "Delivery (CNC · ₹0 brok + STT)",
                            "intraday": "Intraday (MIS · ₹20 cap)",
                            "raw": "Raw (Zero simulated fees)",
                        }[m],
                    )
                reg_submit = st.form_submit_button(
                    "Create trading account",
                    type="primary",
                    icon=":material/person_add:",
                    width="stretch",
                )
            if reg_submit:
                if new_pw != confirm_pw:
                    st.error("Passwords do not match.", icon=":material/error:")
                else:
                    try:
                        created = create_user(
                            DB_PATH,
                            username=new_user,
                            password=new_pw,
                            starting_capital=float(start_cap),
                            charge_mode=charge_mode,
                        )
                    except ValueError as exc:
                        st.error(str(exc), icon=":material/error:")
                    else:
                        st.session_state["auth_user"] = created
                        st.session_state.pop("sl_checked_for_user", None)
                        st.session_state.pop("sl_triggered_notices", None)
                        st.rerun()
