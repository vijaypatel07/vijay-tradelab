"""Secondary Candlestick Chart & Technical Inspection view powered by Apache ECharts."""

from __future__ import annotations

from typing import Any

import streamlit as st

from core.db import get_positions, get_watchlist
from core.market_data import (
    DEFAULT_PERIOD_FOR_INTERVAL,
    INTERVAL_ALLOWED_PERIODS,
    POPULAR_NSE_STOCKS,
    build_echarts_candlestick_option,
    normalize_indian_symbol,
)
from core.ui import DB_PATH, cached_ohlcv, cached_quote, format_inr

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

watchlist = get_watchlist(DB_PATH, user_id)
positions = get_positions(DB_PATH, user_id)
catalog = list(dict.fromkeys([*watchlist, *POPULAR_NSE_STOCKS]))
active_symbol = str(st.session_state.get("active_symbol") or (watchlist[0] if watchlist else "RELIANCE.NS"))
if active_symbol not in catalog:
    catalog.insert(0, active_symbol)

with st.container(border=True):
    c1, c2, c3, c4, c5 = st.columns([2.0, 1.0, 1.0, 1.4, 1.2], vertical_alignment="bottom")
    with c1:
        picked = st.selectbox(
            "Symbol",
            options=catalog,
            index=catalog.index(active_symbol),
            accept_new_options=True,
            key="chart_page_symbol",
        )
        active_symbol = normalize_indian_symbol(str(picked)) or "RELIANCE.NS"
        st.session_state["active_symbol"] = active_symbol
    with c2:
        interval = st.selectbox(
            "Timeframe",
            options=list(INTERVAL_ALLOWED_PERIODS.keys()),
            index=2,
            key="chart_page_interval",
        )
    with c3:
        allowed_periods = list(INTERVAL_ALLOWED_PERIODS[interval])
        default_period = DEFAULT_PERIOD_FOR_INTERVAL[interval]
        period = st.selectbox(
            "Lookback",
            options=allowed_periods,
            index=allowed_periods.index(default_period),
            key="chart_page_period",
        )
    with c4:
        overlays = st.pills(
            "Overlays",
            options=["EMA 20", "EMA 50", "Volume"],
            default=["EMA 20", "EMA 50", "Volume"],
            selection_mode="multi",
            key="chart_page_overlays",
        )
    with c5:
        if st.button(
            "Trade on Desk",
            type="primary",
            icon=":material/bolt:",
            width="stretch",
            key="chart_to_desk_btn",
        ):
            st.switch_page("app_pages/trade_desk.py")

active_pos = next((p for p in positions if p["symbol"] == active_symbol), None)
refresh_secs = int(st.session_state.get("sidebar_refresh_secs", 30))


def _render_chart_card() -> None:
    with st.skeleton(height=540):
        quote = cached_quote(active_symbol)
        df, meta = cached_ohlcv(active_symbol, period=period, interval=interval)

        with st.container(horizontal=True, vertical_alignment="center"):
            ltp = quote.get("ltp")
            chg_pct = float(quote.get("change_pct", 0.0))
            badge_color = "green" if chg_pct >= 0 else "red"
            if ltp is not None:
                st.markdown(f"**{active_symbol}** · `₹{ltp:,.2f}` :{badge_color}-badge[{chg_pct:+.2f}%]")
            else:
                st.markdown(f"**{active_symbol}** · :gray-badge[Offline]")
            st.space("stretch")
            st.caption(
                f"Feed: {meta.get('source', 'yfinance')} ({meta.get('latency_ms', 0.0)} ms) · "
                f"High: {format_inr(quote['day_high']) if quote.get('day_high') is not None else '—'} · "
                f"Low: {format_inr(quote['day_low']) if quote.get('day_low') is not None else '—'}"
            )

        if meta.get("error"):
            st.warning(f"Market feed notice: {meta['error']}", icon=":material/warning:")

        option = build_echarts_candlestick_option(
            df=df,
            symbol=active_symbol,
            interval=interval,
            show_ema20="EMA 20" in overlays,
            show_ema50="EMA 50" in overlays,
            show_volume="Volume" in overlays,
            open_position=active_pos,
        )
        if option:
            st.echarts_chart(
                option,
                height=500,
                key=f"echarts_candlestick_{active_symbol}_{interval}",
                alt=f"Candlestick chart for {active_symbol} on {interval} timeframe",
            )
        else:
            st.info("No candlestick bars available for this symbol and timeframe.")


with st.container(border=True):
    if refresh_secs > 0:

        @st.fragment(run_every=refresh_secs)
        def _live_chart_fragment() -> None:
            _render_chart_card()

        _live_chart_fragment()
    else:
        _render_chart_card()
