"""Shared futuristic UI primitives, cached market loaders, CSS injection, and drawers."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from core.charges import calculate_indian_charges
from core.db import (
    get_default_db_path,
    update_position_journal,
    update_trade_journal,
    upsert_strategy,
)
from core.engine import (
    SETUP_OUTCOME_TAGS,
    check_and_fill_pending_orders,
    check_and_trigger_sl_targets,
    compute_r_multiple,
    execute_sell,
    parse_timestamp,
)
from core.market_data import (
    KEY_INDICES,
    fetch_candles_for_sl_check,
    fetch_ohlcv,
    fetch_quote_snapshot,
    fetch_stock_fundamentals,
    is_indian_market_open,
)

DB_PATH = get_default_db_path()
CSS_PATH = Path(__file__).resolve().parent.parent / "assets" / "terminal.css"


@st.cache_data(ttl=15, refresh_mode="background", show_spinner=False, max_entries=250)
def cached_ohlcv(symbol: str, period: str, interval: str) -> tuple[pd.DataFrame, dict[str, Any]]:
    return fetch_ohlcv(symbol, period=period, interval=interval)


@st.cache_data(ttl=15, refresh_mode="background", show_spinner=False, max_entries=250)
def cached_quote(symbol: str) -> dict[str, Any]:
    return fetch_quote_snapshot(symbol)


@st.cache_data(ttl="15m", refresh_mode="background", show_spinner=False, max_entries=120)
def cached_fundamentals(symbol: str) -> dict[str, Any]:
    return fetch_stock_fundamentals(symbol)


def format_inr(amount: float) -> str:
    """Format an INR numeric value with explicit sign."""
    sign = "-" if amount < 0 else ""
    return f"{sign}₹{abs(amount):,.2f}"


def format_market_cap_inr(value: float | None) -> str:
    """Format market cap cleanly in Indian Crore / Lakh Crore units."""
    if value is None or value <= 0:
        return "—"
    crores = value / 1e7
    if crores >= 100_000:
        return f"₹{crores / 100_000:.2f} L Cr"
    if crores >= 1_000:
        return f"₹{crores:,.0f} Cr"
    return f"₹{crores:,.1f} Cr"


def load_terminal_styles() -> None:
    """Load theme-adaptive CSS tokens and scoped futuristic terminal CSS."""
    try:
        is_light = st.context.theme.type == "light"
    except Exception:
        is_light = False

    if is_light:
        vars_css = """
        <style>
        :root {
            --nt-surface: #FFFFFF;
            --nt-elevated: #F1F5F9;
            --nt-border: #E2E8F0;
            --nt-text: #0F172A;
            --nt-muted: #64748B;
            --nt-accent: #059669;
            --nt-green: #059669;
            --nt-red: #E11D48;
        }
        </style>
        """
    else:
        vars_css = """
        <style>
        :root {
            --nt-surface: #0F172A;
            --nt-elevated: #1E293B;
            --nt-border: #1E293B;
            --nt-text: #F1F5F9;
            --nt-muted: #94A3B8;
            --nt-accent: #10B981;
            --nt-green: #34D399;
            --nt-red: #FB7185;
        }
        </style>
        """

    st.html(vars_css)
    if CSS_PATH.exists():
        st.html(CSS_PATH)


def run_session_automations(user_id: int, charge_mode: str) -> None:
    """Check pending limit orders first, then evaluate SL/Target candle triggers."""
    notices = list(st.session_state.get("sl_triggered_notices", []))

    filled = check_and_fill_pending_orders(
        db_path=DB_PATH,
        user_id=user_id,
        candle_fetcher=fetch_candles_for_sl_check,
    )
    for res in filled:
        notices.append(
            f"LIMIT FILLED ({res.side}): {res.symbol} x{res.quantity} @ ₹{res.price:,.2f}"
        )

    triggered = check_and_trigger_sl_targets(
        db_path=DB_PATH,
        user_id=user_id,
        candle_fetcher=fetch_candles_for_sl_check,
        charge_mode=charge_mode,  # type: ignore[arg-type]
    )
    for item in triggered:
        notices.append(
            f"{item.exit_reason}: {item.symbol} x{item.quantity} closed @ ₹{item.exit_price:,.2f} "
            f"(Net {format_inr(item.net_pnl)})"
        )

    st.session_state["sl_checked_for_user"] = user_id
    st.session_state["sl_triggered_notices"] = notices


def card_header(title: str, caption: str | None = None):
    """Render a consistent compact card header and return a right-aligned controls slot."""
    with st.container(horizontal=True, vertical_alignment="center"):
        with st.container(gap=None):
            st.markdown(f"**{title}**")
            if caption:
                st.caption(caption)
        return st.container(
            horizontal=True, horizontal_alignment="right", width="content"
        )


def render_futuristic_topbar(summary: dict[str, Any], user: dict[str, Any] | None = None) -> None:
    """Render a compact 1-line glass market pulse, IST status, and margin strip."""
    is_open, ist_time = is_indian_market_open()
    dot_cls = "nt-dot-live" if is_open else "nt-dot-closed"
    status_label = "NSE LIVE" if is_open else "MARKET CLOSED"

    ticker_chips: list[str] = []
    for label, idx_sym in KEY_INDICES.items():
        snap = cached_quote(idx_sym)
        ltp = snap.get("ltp")
        if ltp is not None:
            chg_pct = float(snap.get("change_pct", 0.0))
            cls = "nt-up" if chg_pct >= 0 else "nt-down"
            arrow = "▲" if chg_pct >= 0 else "▼"
            ticker_chips.append(
                f"<span class='nt-ticker-chip'>"
                f"<span class='nt-ticker-name'>{html.escape(label)}</span>"
                f"<span class='nt-mono'>{ltp:,.2f}</span>"
                f"<span class='nt-mono {cls}'>{arrow} {chg_pct:+.2f}%</span>"
                f"</span>"
            )
        else:
            ticker_chips.append(
                f"<span class='nt-ticker-chip'>"
                f"<span class='nt-ticker-name'>{html.escape(label)}</span>"
                f"<span class='nt-mono' style='color:var(--nt-muted)'>—</span>"
                f"</span>"
            )

    unr = float(summary["unrealized_pnl"])
    unr_cls = "nt-up" if unr >= 0 else "nt-down"
    ret_pct = float(summary["total_return_pct"])
    ret_cls = "nt-up" if ret_pct >= 0 else "nt-down"

    bar_html = f"""
    <div class="nt-topbar">
        <div class="nt-brand-group">
            <span class="nt-brand-pill">
                <span class="{dot_cls}"></span>
                <span>{status_label}</span>
                <span class="nt-mono" style="color:var(--nt-muted);font-weight:500;">{html.escape(ist_time)}</span>
            </span>
            <div class="nt-ticker-row">
                {''.join(ticker_chips)}
            </div>
        </div>
        <div class="nt-wallet-row">
            <span class="nt-wallet-item">
                <span class="nt-ticker-name">CASH</span>
                <span class="nt-mono">{html.escape(format_inr(summary['cash_balance']))}</span>
            </span>
            <span class="nt-wallet-item">
                <span class="nt-ticker-name">MTM</span>
                <span class="nt-mono {unr_cls}">{html.escape(format_inr(unr))}</span>
            </span>
            <span class="nt-wallet-item">
                <span class="nt-ticker-name">NET WORTH</span>
                <span class="nt-mono" style="font-weight:700;">{html.escape(format_inr(summary['total_equity']))}</span>
                <span class="nt-mono {ret_cls}">({ret_pct:+.2f}%)</span>
            </span>
        </div>
    </div>
    """
    st.html(bar_html)


def render_futuristic_kpi_cards(cards: list[dict[str, str]]) -> None:
    """Render an aligned responsive grid of futuristic KPI telemetry cards."""
    blocks: list[str] = []
    for card in cards:
        tone = card.get("tone", "")
        val_cls = "nt-up" if tone == "up" else ("nt-down" if tone == "down" else "")
        sub_right = html.escape(card.get("delta", ""))
        sub_left = html.escape(card.get("sub", ""))
        blocks.append(
            f"""
            <div class="nt-kpi-card">
                <div class="nt-kpi-accent"></div>
                <div class="nt-kpi-label">{html.escape(card['label'])}</div>
                <div class="nt-kpi-value {val_cls}">{html.escape(card['value'])}</div>
                <div class="nt-kpi-sub">
                    <span>{sub_left}</span>
                    <span class="nt-mono {val_cls}">{sub_right}</span>
                </div>
            </div>
            """
        )
    st.html(f"<div class='nt-kpi-grid'>{''.join(blocks)}</div>")


def _range_pct(ltp: float | None, low: float | None, high: float | None) -> float:
    if ltp is None or low is None or high is None or high <= low:
        return 50.0
    pct = ((ltp - low) / (high - low)) * 100.0
    return max(3.0, min(100.0, round(pct, 1)))


def render_stock_scorecard_html(
    symbol: str,
    sector: str,
    quote: dict[str, Any],
    open_pos: dict[str, Any] | None,
) -> None:
    """Render a futuristic Tickertape-style stock header & range telemetry card."""
    ltp = quote.get("ltp")
    chg = float(quote.get("change", 0.0))
    chg_pct = float(quote.get("change_pct", 0.0))
    chg_badge_cls = "nt-badge-up" if chg_pct >= 0 else "nt-badge-down"
    price_html = (
        f"<span class='nt-mono' style='font-size:1.3rem;font-weight:700;'>₹{ltp:,.2f}</span> "
        f"<span class='nt-badge {chg_badge_cls} nt-mono'>{chg:+.2f} ({chg_pct:+.2f}%)</span>"
        if ltp is not None
        else "<span class='nt-badge'>Quote offline — manual fill enabled</span>"
    )

    above_ema = quote.get("above_ema20")
    if above_ema is True:
        ema_html = "<span class='nt-badge nt-badge-up'>Above 20 EMA</span>"
    elif above_ema is False:
        ema_html = "<span class='nt-badge nt-badge-down'>Below 20 EMA</span>"
    else:
        ema_html = "<span class='nt-badge'>20 EMA —</span>"

    pos_html = (
        f"<span class='nt-badge'>Held: {int(open_pos['quantity'])} @ ₹{float(open_pos['avg_entry_price']):,.2f}</span>"
        if open_pos is not None
        else "<span class='nt-badge' style='color:var(--nt-muted);'>Flat (0 held)</span>"
    )

    day_low = quote.get("day_low")
    day_high = quote.get("day_high")
    m_low = quote.get("month_low")
    m_high = quote.get("month_high")
    m_ret = quote.get("month_return_pct")

    day_pct = _range_pct(ltp, day_low, day_high)
    m_pct = _range_pct(ltp, m_low, m_high)
    d_low_s = f"₹{day_low:,.2f}" if day_low is not None else "—"
    d_high_s = f"₹{day_high:,.2f}" if day_high is not None else "—"
    m_low_s = f"₹{m_low:,.2f}" if m_low is not None else "—"
    m_high_s = f"₹{m_high:,.2f}" if m_high is not None else "—"
    m_ret_s = f" ({m_ret:+.2f}%)" if m_ret is not None else ""

    card_html = f"""
    <div class="nt-scorecard">
        <div class="nt-score-top">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                <span class="nt-symbol-title">{html.escape(symbol)}</span>
                <span class="nt-badge">{html.escape(sector)}</span>
                {ema_html}
                {pos_html}
            </div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                {price_html}
            </div>
        </div>
        <div class="nt-range-wrap">
            <div class="nt-range-block">
                <div class="nt-range-labels">
                    <span>Day Low: {html.escape(d_low_s)}</span>
                    <span>Day High: {html.escape(d_high_s)}</span>
                </div>
                <div class="nt-range-track">
                    <div class="nt-range-fill" style="width:{day_pct}%;"></div>
                </div>
            </div>
            <div class="nt-range-block">
                <div class="nt-range-labels">
                    <span>1M Low: {html.escape(m_low_s)}</span>
                    <span>1M High: {html.escape(m_high_s)}{html.escape(m_ret_s)}</span>
                </div>
                <div class="nt-range-track">
                    <div class="nt-range-fill" style="width:{m_pct}%;"></div>
                </div>
            </div>
        </div>
    </div>
    """
    st.html(card_html)


@st.dialog("Close position & log exit journal", width="medium")
def open_exit_journal_dialog(
    user: dict[str, Any],
    position: dict[str, Any],
    default_ltp: float,
) -> None:
    """Modal dialog to sell shares and capture post-trade thoughts right on exit."""
    sym = str(position["symbol"])
    held_qty = int(position["quantity"])
    avg_entry = float(position["avg_entry_price"])

    st.markdown(f"### {sym} — Exit order")
    st.caption(
        f"Held: **{held_qty} qty** @ Avg **₹{avg_entry:,.2f}** · Strategy: **{position['strategy_tag']}**"
    )

    c1, c2 = st.columns(2)
    with c1:
        sell_qty = st.number_input(
            "Exit quantity",
            min_value=1,
            max_value=held_qty,
            value=held_qty,
            step=1,
            key="exit_dlg_qty",
        )
    with c2:
        sell_price = st.number_input(
            "Exit price (₹)",
            min_value=0.05,
            value=float(default_ltp if default_ltp > 0 else avg_entry),
            step=0.5,
            key="exit_dlg_price",
        )

    turnover = round(float(sell_qty) * float(sell_price), 2)
    sell_charges = calculate_indian_charges(turnover, "SELL", user["charge_mode"])
    alloc_buy = round(float(position.get("total_buy_charges", 0.0)) * (sell_qty / held_qty), 2)
    est_gross = round((float(sell_price) - avg_entry) * int(sell_qty), 2)
    est_net = round(est_gross - sell_charges.total - alloc_buy, 2)

    m1, m2, m3 = st.columns(3)
    m1.metric("Gross P&L", format_inr(est_gross))
    m2.metric("Round-trip fees", format_inr(sell_charges.total + alloc_buy))
    m3.metric("Est. net P&L", format_inr(est_net))

    setup_tag = st.selectbox(
        "Execution / outcome tag",
        options=SETUP_OUTCOME_TAGS,
        key="exit_dlg_setup_tag",
    )
    st.markdown("Execution discipline rating")
    conv_idx = st.feedback(
        "stars",
        default=max(0, min(4, int(position.get("conviction", 3)) - 1)),
        key="exit_dlg_conv",
    )
    conviction = (conv_idx + 1) if conv_idx is not None else 3

    lesson_notes = st.text_area(
        "Exit notes & lessons learned",
        placeholder="Did you follow your plan? What triggered your exit? What would you repeat or fix?",
        height=110,
        key="exit_dlg_lessons",
    )

    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Cancel", key="cancel_exit_dlg"):
            st.rerun()
        if st.button(
            f"Confirm SELL {sell_qty} {sym}",
            icon=":material/sell:",
            key="confirm_exit_sell_btn",
        ):
            try:
                res = execute_sell(
                    db_path=DB_PATH,
                    user_id=user["id"],
                    symbol=sym,
                    quantity=int(sell_qty),
                    price=float(sell_price),
                    lesson_notes=lesson_notes,
                    setup_tag=setup_tag,
                    conviction=conviction,
                    charge_mode=user["charge_mode"],
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.toast(
                    f"Closed {res.quantity} {res.symbol} @ ₹{res.price:,.2f} (Net {format_inr(res.net_pnl)})",
                    icon=":material/check_circle:",
                )
                st.rerun()


@st.dialog("Edit position & trade notes", position="right", width="medium")
def open_position_edit_dialog(
    user: dict[str, Any],
    position: dict[str, Any],
    strategy_names: list[str],
) -> None:
    """Side drawer to update Stop-Loss, Target, Strategy, Conviction, and active thesis."""
    sym = str(position["symbol"])
    st.markdown(f"### {sym} · {position['quantity']} qty @ ₹{float(position['avg_entry_price']):,.2f}")

    c1, c2 = st.columns(2)
    with c1:
        sl_val = st.number_input(
            "Stop-loss (₹, 0 = unset)",
            min_value=0.0,
            value=float(position["stop_loss"]) if position["stop_loss"] else 0.0,
            step=1.0,
            key="edit_pos_dlg_sl",
        )
    with c2:
        tgt_val = st.number_input(
            "Target price (₹, 0 = unset)",
            min_value=0.0,
            value=float(position["target_price"]) if position["target_price"] else 0.0,
            step=1.0,
            key="edit_pos_dlg_tgt",
        )

    cur_strat = str(position.get("strategy_tag") or "Breakout")
    options = strategy_names if cur_strat in strategy_names else [cur_strat, *strategy_names]
    strat = st.selectbox(
        "Strategy",
        options=options,
        index=options.index(cur_strat),
        key="edit_pos_dlg_strat",
    )

    st.markdown("Conviction")
    conv_idx = st.feedback(
        "stars",
        default=max(0, min(4, int(position.get("conviction", 3)) - 1)),
        key="edit_pos_dlg_conv",
    )
    conviction = (conv_idx + 1) if conv_idx is not None else 3

    notes = st.text_area(
        "Active trade thesis & thoughts",
        value=str(position.get("trade_notes") or ""),
        height=140,
        key="edit_pos_dlg_notes",
    )

    if st.button("Save changes", type="primary", icon=":material/save:", width="stretch"):
        update_position_journal(
            db_path=DB_PATH,
            user_id=user["id"],
            symbol=sym,
            stop_loss=float(sl_val) if sl_val > 0 else None,
            target_price=float(tgt_val) if tgt_val > 0 else None,
            strategy_tag=strat,
            trade_notes=notes,
            conviction=conviction,
        )
        st.toast(f"Updated journal & risk levels for {sym}", icon=":material/check_circle:")
        st.rerun()


@st.dialog("Trade journal entry", position="right", width="medium")
def open_trade_journal_drawer(
    user_id: int,
    trade: dict[str, Any],
    strategy_names: list[str],
) -> None:
    """Right-side journal drawer to inspect and annotate any logged BUY or SELL trade."""
    sym = str(trade["symbol"])
    side = str(trade["side"])
    net_pnl = float(trade["net_pnl"])
    badge_color = "green" if (side == "SELL" and net_pnl >= 0) else ("red" if side == "SELL" else "blue")

    st.markdown(f"### #{trade['id']} · {sym} :{badge_color}-badge[{side}]")
    st.caption(f"Executed: {trade['executed_at']} · Reason: {trade['exit_reason']}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Price", f"₹{float(trade['price']):,.2f}")
    c2.metric("Quantity", str(trade["quantity"]))
    if side == "SELL":
        c3.metric("Net P&L", format_inr(net_pnl))
    else:
        c3.metric("Charges", format_inr(float(trade["charges"])))

    if side == "SELL" and trade.get("entry_timestamp"):
        r_mult = compute_r_multiple(
            trade.get("entry_price"),
            float(trade["price"]),
            trade.get("stop_loss"),
        )
        r_badge = (
            f" · :green-badge[{r_mult:+.2f}R]"
            if r_mult is not None and r_mult >= 0
            else (f" · :red-badge[{r_mult:+.2f}R]" if r_mult is not None else "")
        )
        try:
            hold_hrs = max(
                0.0,
                (
                    parse_timestamp(trade["executed_at"])
                    - parse_timestamp(trade["entry_timestamp"])
                ).total_seconds()
                / 3600.0,
            )
            st.markdown(
                f"Entry `₹{float(trade['entry_price'] or 0):,.2f}` -> Exit `₹{float(trade['price']):,.2f}` · "
                f"Fees `{format_inr(float(trade['charges']))}` · Hold `{hold_hrs:.2f}h`{r_badge}"
            )
        except ValueError:
            pass

    cur_strat = str(trade.get("strategy_tag") or "Discretionary")
    strat_opts = strategy_names if cur_strat in strategy_names else [cur_strat, *strategy_names]
    strat = st.selectbox(
        "Strategy",
        options=strat_opts,
        index=strat_opts.index(cur_strat),
        key=f"j_strat_{trade['id']}",
    )

    cur_tag = str(trade.get("setup_tag") or "")
    tag_opts = (
        ["", *SETUP_OUTCOME_TAGS]
        if cur_tag in ("", *SETUP_OUTCOME_TAGS)
        else ["", cur_tag, *SETUP_OUTCOME_TAGS]
    )
    setup_tag = st.selectbox(
        "Execution tag",
        options=tag_opts,
        index=tag_opts.index(cur_tag),
        key=f"j_tag_{trade['id']}",
    )

    st.markdown("Conviction / execution rating")
    conv_idx = st.feedback(
        "stars",
        default=max(0, min(4, int(trade.get("conviction", 3)) - 1)),
        key=f"j_conv_{trade['id']}",
    )
    conviction = (conv_idx + 1) if conv_idx is not None else 3

    notes = st.text_area(
        "Entry thesis & thoughts",
        value=str(trade.get("notes") or ""),
        height=115,
        key=f"j_notes_{trade['id']}",
    )
    lesson_notes = st.text_area(
        "Post-trade reflection & lesson learned",
        value=str(trade.get("lesson_notes") or ""),
        height=115,
        key=f"j_lessons_{trade['id']}",
    )

    if st.button("Save journal entry", type="primary", icon=":material/save:", width="stretch"):
        update_trade_journal(
            db_path=DB_PATH,
            user_id=user_id,
            trade_id=int(trade["id"]),
            strategy_tag=strat,
            notes=notes,
            lesson_notes=lesson_notes,
            setup_tag=setup_tag,
            conviction=conviction,
        )
        st.toast(f"Saved journal notes for trade #{trade['id']}", icon=":material/check_circle:")
        st.rerun()


@st.dialog("Strategy playbook editor", position="right", width="medium")
def open_strategy_editor_drawer(
    user_id: int,
    existing_strategy: dict[str, Any] | None = None,
) -> None:
    """Right-side drawer to create or edit a strategy and its playbook notes."""
    is_edit = existing_strategy is not None
    st.markdown("### Edit strategy notes" if is_edit else "### New strategy in playbook")

    name = st.text_input(
        "Strategy name",
        value=str(existing_strategy["name"]) if is_edit else "",
        disabled=is_edit,
        placeholder="e.g. Opening Range Breakout",
        key="strat_drawer_name",
    )
    c1, c2 = st.columns(2)
    with c1:
        timeframe = st.text_input(
            "Primary timeframe",
            value=str(existing_strategy["timeframe"]) if is_edit else "15m / Daily",
            key="strat_drawer_tf",
        )
    with c2:
        target_rr = st.text_input(
            "Target risk:reward",
            value=str(existing_strategy["target_rr"]) if is_edit else "1:2.0",
            key="strat_drawer_rr",
        )
    playbook_notes = st.text_area(
        "Strategy rules, entry checklist & invalidation notes",
        value=str(existing_strategy["playbook_notes"]) if is_edit else "",
        height=200,
        placeholder="Write your setup criteria, confirmation rules, stop-loss placement, and what invalidates the trade...",
        key="strat_drawer_notes",
    )

    if st.button("Save strategy", type="primary", icon=":material/save:", width="stretch"):
        try:
            upsert_strategy(
                db_path=DB_PATH,
                user_id=user_id,
                name=name,
                playbook_notes=playbook_notes,
                target_rr=target_rr,
                timeframe=timeframe,
            )
        except ValueError as exc:
            st.error(str(exc))
        else:
            st.toast(f"Saved strategy '{name}'", icon=":material/check_circle:")
            st.rerun()
