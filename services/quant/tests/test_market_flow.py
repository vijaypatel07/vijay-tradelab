from datetime import date, timedelta

from app.market_data.flow_service import (
    FlowDailyRow,
    aggregate_flow_sessions,
    compute_flow_proxy,
    format_period_label,
)


def _sample_rows(num_days: int) -> list[FlowDailyRow]:
    start = date(2026, 12, 1)
    rows: list[FlowDailyRow] = []
    trading_days: list[date] = []
    cur = start
    while len(trading_days) < num_days:
        if cur.weekday() < 5:
            trading_days.append(cur)
        cur += timedelta(days=1)

    for idx, d in enumerate(trading_days):
        # RELIANCE trends up, BOSCH trends down
        r_prev = 1200.0 + idx * 4.0
        r_close = r_prev + 8.0
        r_vol = 10_000_000.0 * (2.2 if idx == len(trading_days) - 1 else 1.0)
        g1, p1, in1, out1 = compute_flow_proxy(
            open_price=r_prev,
            close_price=r_close,
            prev_close=r_prev,
            volume=r_vol,
            delivery_ratio=0.58,
        )
        rows.append(
            FlowDailyRow(
                session_date=d,
                sector="Energy",
                ticker="RELIANCE",
                company_name="Reliance Industries Ltd.",
                gross_turnover_cr=g1,
                inflow_est_cr=in1,
                outflow_est_cr=out1,
                volume=r_vol,
                delivery_qty=r_vol * 0.58,
                delivery_ratio=0.58,
                close=r_close,
                prev_close=r_prev,
                open=r_prev,
                pct_change=p1,
            )
        )

        b_prev = 30000.0 - idx * 120.0
        b_close = b_prev - 300.0
        b_vol = 200_000.0
        g2, p2, in2, out2 = compute_flow_proxy(
            open_price=b_prev,
            close_price=b_close,
            prev_close=b_prev,
            volume=b_vol,
            delivery_ratio=None,
        )
        rows.append(
            FlowDailyRow(
                session_date=d,
                sector="Auto",
                ticker="BOSCHLTD",
                company_name="Bosch Ltd.",
                gross_turnover_cr=g2,
                inflow_est_cr=in2,
                outflow_est_cr=out2,
                volume=b_vol,
                delivery_qty=None,
                delivery_ratio=None,
                close=b_close,
                prev_close=b_prev,
                open=b_prev,
                pct_change=p2,
            )
        )
    return rows


def test_compute_flow_proxy_conserves_turnover():
    gross, pct, inflow, outflow = compute_flow_proxy(
        open_price=100.0,
        close_price=104.0,
        prev_close=100.0,
        volume=1_000_000.0,
        delivery_ratio=0.65,
    )
    assert gross == 10.4
    assert pct == 4.0
    assert abs((inflow + outflow) - gross) < 1e-2
    assert inflow > outflow


def test_period_labels_format_dynamically():
    assert format_period_label("daily", date(2026, 12, 24), date(2026, 12, 24)) == "Session 24 Dec · 9:15–3:30"
    assert format_period_label("weekly", date(2026, 12, 18), date(2026, 12, 24)) == "Week 18–24 Dec"
    assert format_period_label("monthly", date(2026, 12, 1), date(2026, 12, 24)) == "Dec 2026"


def test_insufficient_history_returns_clean_status_without_fabrication():
    rows = _sample_rows(3)
    weekly = aggregate_flow_sessions(rows, "weekly")
    assert weekly.status == "INSUFFICIENT_HISTORY"
    assert weekly.sessions_available == 3
    assert weekly.sessions_required == 5
    assert weekly.sectors == []
    assert weekly.inflows == []

    monthly = aggregate_flow_sessions(rows, "monthly")
    assert monthly.status == "INSUFFICIENT_HISTORY"
    assert monthly.sessions_available == 3
    assert monthly.sessions_required == 20


def test_daily_weekly_monthly_use_true_window_aggregations():
    rows = _sample_rows(25)
    daily = aggregate_flow_sessions(rows, "daily")
    weekly = aggregate_flow_sessions(rows, "weekly")
    monthly = aggregate_flow_sessions(rows, "monthly")

    assert daily.status == "OK"
    assert weekly.status == "OK"
    assert monthly.status == "OK"

    assert daily.footer_period_phrase == "this session"
    assert weekly.footer_period_phrase == "this week"
    assert monthly.footer_period_phrase == "this month"

    # Weekly & monthly returns are compounded over window, not 5x/20x daily
    assert monthly.inflow_total_cr > weekly.inflow_total_cr > daily.inflow_total_cr
    assert len(daily.inflows) >= 1
    assert len(daily.outflows) >= 1
    assert daily.inflows[0].surge is True
