"""Unified Performance Analytics Lab & On-Demand ECharts Candlestick Superchart."""

from __future__ import annotations

from typing import Any

import streamlit as st

from core.db import (
    get_net_deposits,
    get_positions,
    get_trade_log,
    get_wallet_balance,
    get_watchlist,
)
from core.engine import (
    compute_allocation,
    compute_analytics_summary,
    compute_daily_pnl_summary,
    compute_equity_curve,
    compute_outcome_breakdown,
    compute_strategy_breakdown,
    enrich_open_positions,
)
from core.market_data import (
    DEFAULT_PERIOD_FOR_INTERVAL,
    INTERVAL_ALLOWED_PERIODS,
    POPULAR_NSE_STOCKS,
    build_echarts_allocation_option,
    build_echarts_candlestick_option,
    build_echarts_daily_pnl_option,
    build_echarts_equity_option,
    build_echarts_strategy_bar_option,
    normalize_indian_symbol,
)
from core.ui import (
    DB_PATH,
    cached_ohlcv,
    cached_quote,
    card_header,
    format_inr,
    render_futuristic_kpi_cards,
)

user: dict[str, Any] = st.session_state["auth_user"]
user_id = int(user["id"])

view_mode = st.segmented_control(
    "Analytics & charts mode",
    options=["Performance Lab", "Market Charts"],
    default="Performance Lab",
    required=True,
    label_visibility="collapsed",
    key="analytics_charts_mode",
)

if view_mode == "Performance Lab":
    cash_balance = get_wallet_balance(DB_PATH, user_id)
    positions = get_positions(DB_PATH, user_id)
    closed_trades = get_trade_log(DB_PATH, user_id, side="SELL")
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

    pf_display = (
        "∞"
        if summary["profit_factor"] == float("inf")
        else f"{summary['profit_factor']:.2f}"
    )

    render_futuristic_kpi_cards(
        [
            {
                "label": "Win Rate",
                "value": f"{summary['win_rate_pct']:.1f}%",
                "sub": f"{summary['winning_trades']}W / {summary['losing_trades']}L",
                "delta": f"{summary['total_closed_trades']} closed",
                "tone": "up" if summary["win_rate_pct"] >= 50.0 else "",
            },
            {
                "label": "Profit Factor",
                "value": pf_display,
                "sub": f"Avg Win {format_inr(summary['avg_winner'])}",
                "delta": f"Avg Loss {format_inr(summary['avg_loser'])}",
                "tone": "up" if summary["profit_factor"] and summary["profit_factor"] >= 1.5 else "",
            },
            {
                "label": "Realized Net P&L",
                "value": format_inr(summary["realized_net_pnl"]),
                "sub": f"Fees {format_inr(summary['total_charges_paid'])}",
                "delta": f"Gross {format_inr(summary['realized_gross_pnl'])}",
                "tone": "up" if summary["realized_net_pnl"] >= 0 else "down",
            },
            {
                "label": "Max Drawdown",
                "value": format_inr(summary["max_drawdown_inr"]),
                "sub": "Peak to trough",
                "delta": f"-{summary['max_drawdown_pct']:.2f}%",
                "tone": "down" if summary["max_drawdown_pct"] > 0 else "",
            },
            {
                "label": "Hold Time Edge",
                "value": f"{summary['avg_win_hold_hours']:.1f}h vs {summary['avg_loss_hold_hours']:.1f}h",
                "sub": "Winners vs Losers",
                "delta": "Discipline",
            },
        ]
    )

    curve_df = compute_equity_curve(closed_trades, float(user["starting_capital"]))
    strat_df = compute_strategy_breakdown(closed_trades)
    daily_df = compute_daily_pnl_summary(closed_trades)
    outcome_df = compute_outcome_breakdown(closed_trades)

    c1, c2 = st.columns([1.25, 1.0], gap="medium")
    with c1:
        with st.container(border=True, height="stretch"):
            card_header("Equity curve & drawdown", "Realized trading capital progression")
            if not curve_df.empty:
                st.echarts_chart(
                    build_echarts_equity_option(curve_df),
                    height=330,
                    alt=f"Realized equity curve across {len(curve_df)} closed trades ending at {format_inr(curve_df['equity'].iloc[-1])}",
                )
            else:
                st.caption("Close at least one trade to plot your equity curve and drawdown.")
    with c2:
        with st.container(border=True, height="stretch"):
            card_header("Daily realized P&L", "Session profit vs loss")
            if not daily_df.empty:
                st.echarts_chart(
                    build_echarts_daily_pnl_option(daily_df),
                    height=330,
                    alt="Daily net profit and loss across trading dates",
                )
            else:
                st.caption("Daily P&L bars populate once trades are closed.")

    s1, s2 = st.columns([1.15, 1.0], gap="medium")
    with s1:
        with st.container(border=True, height="stretch"):
            card_header("Strategy net P&L & win rate", "Edge comparison across setups")
            if not strat_df.empty:
                st.echarts_chart(
                    build_echarts_strategy_bar_option(strat_df),
                    height=300,
                    alt="Comparison of net profit and win rate across trading strategies",
                )
            else:
                st.caption("Strategy chart populates once trades are closed.")
    with s2:
        with st.container(border=True, height="stretch"):
            card_header("Execution discipline", "Followed plan vs mistakes")
            if not outcome_df.empty:
                st.dataframe(
                    outcome_df,
                    hide_index=True,
                    height=300,
                    alt="Closed trade performance grouped by execution outcome tag",
                    column_config={
                        "Win Rate (%)": st.column_config.NumberColumn("Win %", format="%.1f%%"),
                        "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                        "Avg P&L (₹)": st.column_config.NumberColumn("Avg P&L", format="₹%.2f"),
                    },
                )
            else:
                st.caption("Tag closed trades in your Journal to track mistake cost.")

    with st.container(border=True):
        card_header("Strategy breakdown", "Detailed metrics per strategy")
        if not strat_df.empty:
            st.dataframe(
                strat_df,
                hide_index=True,
                alt="Strategy performance metrics table grouped by strategy tag",
                column_config={
                    "Win Rate (%)": st.column_config.NumberColumn("Win Rate", format="%.1f%%"),
                    "Gross P&L (₹)": st.column_config.NumberColumn("Gross P&L", format="₹%.2f"),
                    "Charges (₹)": st.column_config.NumberColumn("Charges", format="₹%.2f"),
                    "Net P&L (₹)": st.column_config.NumberColumn("Net P&L", format="₹%.2f"),
                    "Avg Win (₹)": st.column_config.NumberColumn("Avg Win", format="₹%.2f"),
                    "Avg Loss (₹)": st.column_config.NumberColumn("Avg Loss", format="₹%.2f"),
                },
            )
        else:
            st.caption("No closed trades recorded yet.")

    stock_alloc, sector_alloc = compute_allocation(enriched)
    with st.container(border=True):
        card_header("Active portfolio allocation", "Open exposure by stock and sector")
        if not stock_alloc.empty:
            a1, a2 = st.columns(2, gap="medium")
            with a1:
                st.caption("By stock")
                st.echarts_chart(
                    build_echarts_allocation_option(stock_alloc, "Symbol", "Stock Allocation"),
                    height=290,
                    alt="Portfolio market value allocation by stock symbol",
                )
            with a2:
                st.caption("By sector")
                st.echarts_chart(
                    build_echarts_allocation_option(sector_alloc, "Sector", "Sector Allocation"),
                    height=290,
                    alt="Portfolio market value allocation by Indian equity sector",
                )
        else:
            st.caption("Open a position on the Trade Desk to inspect stock and sector allocation.")
else:
    watchlist = get_watchlist(DB_PATH, user_id)
    positions = get_positions(DB_PATH, user_id)
    catalog = list(dict.fromkeys([*watchlist, *POPULAR_NSE_STOCKS]))
    active_symbol = str(
        st.session_state.get("active_symbol") or (watchlist[0] if watchlist else "RELIANCE.NS")
    )
    if active_symbol not in catalog:
        catalog.insert(0, active_symbol)

    with st.container(border=True):
        c1, c2, c3, c4, c5 = st.columns([2.0, 1.0, 1.0, 1.4, 1.15], vertical_alignment="bottom")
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

    def _render_superchart() -> None:
        with st.skeleton(height=530):
            quote = cached_quote(active_symbol)
            df, meta = cached_ohlcv(active_symbol, period=period, interval=interval)

            with st.container(horizontal=True, vertical_alignment="center"):
                ltp = quote.get("ltp")
                chg_pct = float(quote.get("change_pct", 0.0))
                badge_color = "green" if chg_pct >= 0 else "red"
                if ltp is not None:
                    st.markdown(
                        f"**{active_symbol}** · `₹{ltp:,.2f}` :{badge_color}-badge[{chg_pct:+.2f}%]"
                    )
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
                    height=495,
                    key=f"echarts_candlestick_{active_symbol}_{interval}",
                    alt=f"Candlestick chart for {active_symbol} on {interval} timeframe",
                )
            else:
                st.info("No candlestick bars available for this symbol and timeframe.")

    with st.container(border=True):
        if refresh_secs > 0:

            @st.fragment(run_every=refresh_secs)
            def _live_chart_fragment() -> None:
                _render_superchart()

            _live_chart_fragment()
        else:
            _render_superchart()
