"""Tickertape-style NSE Stock Screener and Deep Fundamentals Research."""

from __future__ import annotations

import html
from typing import Any

import pandas as pd
import streamlit as st

from core.db import add_to_watchlist, get_watchlist
from core.engine import get_symbol_sector
from core.market_data import POPULAR_NSE_STOCKS, normalize_indian_symbol
from core.ui import (
    DB_PATH,
    cached_fundamentals,
    cached_quote,
    card_header,
    format_market_cap_inr,
    render_futuristic_kpi_cards,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

watchlist = get_watchlist(DB_PATH, user_id)
catalog = list(dict.fromkeys([*watchlist, *POPULAR_NSE_STOCKS]))

st.session_state.setdefault("screener_focus_symbol", catalog[0] if catalog else "RELIANCE.NS")

col_list, col_detail = st.columns([1.25, 1.15], gap="medium")

with col_list:
    with st.container(border=True):
        card_header("NSE stock screener", "Filter by sector, momentum, or 20 EMA trend")

        f1, f2, f3 = st.columns([1.2, 1.0, 1.0], vertical_alignment="bottom")
        with f1:
            search_q = (
                st.text_input(
                    "Search ticker",
                    type="search",
                    placeholder="e.g. TCS, BANK, TATA",
                    key="scr_search",
                )
                .strip()
                .upper()
            )
        with f2:
            sectors = ["All Sectors"] + sorted({get_symbol_sector(s) for s in catalog})
            sec_filter = st.selectbox("Sector", options=sectors, key="scr_sector")
        with f3:
            trend_filter = st.selectbox(
                "Signal",
                options=["All", "Gainers (>0%)", "Losers (<0%)", "Above 20 EMA", "Below 20 EMA"],
                key="scr_trend",
            )

        rows: list[dict[str, Any]] = []
        shown_syms: list[str] = []
        for sym in catalog:
            sector = get_symbol_sector(sym)
            if search_q and search_q not in sym:
                continue
            if sec_filter != "All Sectors" and sector != sec_filter:
                continue

            snap = cached_quote(sym)
            chg_pct = float(snap.get("change_pct", 0.0))
            above = snap.get("above_ema20")
            if trend_filter == "Gainers (>0%)" and chg_pct <= 0:
                continue
            if trend_filter == "Losers (<0%)" and chg_pct >= 0:
                continue
            if trend_filter == "Above 20 EMA" and above is not True:
                continue
            if trend_filter == "Below 20 EMA" and above is not False:
                continue

            shown_syms.append(sym)
            rows.append(
                {
                    "Inspect": ":material/query_stats: Inspect",
                    "Symbol": sym,
                    "Sector": sector,
                    "LTP": snap.get("ltp"),
                    "1D %": snap.get("change_pct"),
                    "1M %": snap.get("month_return_pct"),
                    "20 EMA": "Bullish" if above is True else ("Bearish" if above is False else "—"),
                }
            )

        if rows:
            st.dataframe(
                pd.DataFrame(rows),
                hide_index=True,
                height=520,
                alt="Filtered NSE equity screener with price, returns, and EMA signal",
                column_config={
                    "Inspect": st.column_config.ButtonColumn(
                        "View", key="scr_inspect_btn", type="tertiary"
                    ),
                    "Symbol": st.column_config.TextColumn("Symbol", pinned=True),
                    "LTP": st.column_config.NumberColumn("LTP (₹)", format="₹%.2f"),
                    "1D %": st.column_config.NumberColumn("1D %", format="%.2f%%"),
                    "1M %": st.column_config.NumberColumn("1M %", format="%.2f%%"),
                },
            )
            click = st.session_state.get("scr_inspect_btn")
            if click is not None and isinstance(click.get("row"), int):
                r_idx = click["row"]
                if 0 <= r_idx < len(shown_syms):
                    st.session_state["screener_focus_symbol"] = shown_syms[r_idx]
        else:
            st.info("No stocks match your screener criteria.")

with col_detail:
    with st.container(border=True):
        c_pick1, c_pick2 = st.columns([2.0, 1.0], vertical_alignment="bottom")
        with c_pick1:
            custom_sym = st.text_input(
                "Inspect custom NSE/BSE ticker",
                value=str(st.session_state["screener_focus_symbol"]),
                key="scr_custom_ticker_in",
            )
            focus_sym = normalize_indian_symbol(custom_sym) or "RELIANCE.NS"
            st.session_state["screener_focus_symbol"] = focus_sym
        with c_pick2:
            if st.button(
                "Trade in Desk",
                type="primary",
                icon=":material/bolt:",
                width="stretch",
                key="scr_to_desk_btn",
            ):
                st.session_state["active_symbol"] = focus_sym
                st.session_state["desk_symbol_picker"] = focus_sym
                st.switch_page("app_pages/trade_desk.py")

        with st.skeleton(height=360):
            fund = cached_fundamentals(focus_sym)
            quote = cached_quote(focus_sym)

            comp_name = str(fund.get("company_name") or focus_sym)
            sec_label = str(fund.get("sector") or get_symbol_sector(focus_sym))
            ind_label = str(fund.get("industry") or "—")

            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"### {comp_name}")
                st.space("stretch")
                if focus_sym not in watchlist:
                    if st.button("Pin", icon=":material/bookmark_add:", key="scr_pin_btn"):
                        add_to_watchlist(DB_PATH, user_id, focus_sym)
                        st.toast(f"Pinned {focus_sym}")
                        st.rerun()
                else:
                    st.badge("Pinned", icon=":material/bookmark_added:", color="blue")

            st.caption(f"`{focus_sym}` · {sec_label} · {ind_label}")

            if fund.get("error"):
                st.warning(
                    f"Fundamentals limited offline/rate-limited: {fund['error']}",
                    icon=":material/warning:",
                )

            pe = fund.get("pe_ratio")
            pb = fund.get("pb_ratio")
            roe = fund.get("roe_pct")
            div_y = fund.get("dividend_yield_pct")
            beta = fund.get("beta")

            render_futuristic_kpi_cards(
                [
                    {
                        "label": "Market Cap",
                        "value": format_market_cap_inr(fund.get("market_cap")),
                        "sub": "Valuation size",
                        "delta": sec_label[:14],
                    },
                    {
                        "label": "P/E Ratio",
                        "value": f"{pe:.2f}" if pe is not None else "—",
                        "sub": f"P/B {pb:.2f}" if pb is not None else "P/B —",
                        "delta": "TTM",
                    },
                    {
                        "label": "ROE %",
                        "value": f"{roe:.1f}%" if roe is not None else "—",
                        "sub": f"Div Yield {div_y:.2f}%" if div_y is not None else "Div —",
                        "delta": f"Beta {beta:.2f}" if beta is not None else "",
                        "tone": "up" if (roe is not None and roe >= 15.0) else "",
                    },
                ]
            )

            w52_low = fund.get("fifty_two_week_low")
            w52_high = fund.get("fifty_two_week_high")
            ltp = quote.get("ltp") or fund.get("current_price")
            if w52_low is not None and w52_high is not None and w52_high > w52_low:
                pos_pct = (
                    max(3.0, min(100.0, ((float(ltp) - w52_low) / (w52_high - w52_low)) * 100.0))
                    if ltp is not None
                    else 50.0
                )
                ltp_txt = f"LTP ₹{float(ltp):,.2f}" if ltp is not None else ""
                st.html(
                    f"""
                    <div class="nt-scorecard" style="margin-top:8px;">
                        <div class="nt-range-labels">
                            <span>52W Low: ₹{w52_low:,.2f}</span>
                            <span style="color:var(--nt-accent);font-weight:600;">{html.escape(ltp_txt)}</span>
                            <span>52W High: ₹{w52_high:,.2f}</span>
                        </div>
                        <div class="nt-range-track">
                            <div class="nt-range-fill" style="width:{pos_pct:.1f}%;"></div>
                        </div>
                    </div>
                    """
                )
            else:
                st.caption("52-week range unavailable for this symbol right now.")
