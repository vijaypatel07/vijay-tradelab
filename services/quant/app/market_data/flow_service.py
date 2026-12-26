"""Server-side Market Flow Proxy, EOD ingestion, and Daily/Weekly/Monthly aggregation."""

from __future__ import annotations

import logging
import math
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from app.market_data.catalog import NSE_STOCK_CATALOG
from app.schemas.common import Exchange
from app.schemas.market import (
    FlowSectorItem,
    FlowStockItem,
    FlowTimeframe,
    MarketFlowResponse,
)

logger = logging.getLogger(__name__)

# Liquid NSE equity universe spanning major sectors for flow aggregation
FLOW_UNIVERSE_SYMBOLS: tuple[str, ...] = (
    "RELIANCE",
    "HDFCBANK",
    "ICICIBANK",
    "INFY",
    "TCS",
    "SBIN",
    "ITC",
    "BHARTIARTL",
    "LT",
    "BAJFINANCE",
    "SUNPHARMA",
    "AXISBANK",
    "KOTAKBANK",
    "MARUTI",
    "M&M",
    "HINDUNILVR",
    "TATASTEEL",
    "JSWSTEEL",
    "ULTRACEMCO",
    "NTPC",
    "POWERGRID",
    "DRREDDY",
    "TITAN",
    "ASIANPAINT",
    "BEL",
    "DLF",
    "HAL",
    "LAURUSLABS",
    "DIVISLAB",
    "POLYCAB",
    "UNIONBANK",
    "YESBANK",
    "MCX",
    "BAJAJFINSV",
    "TATAMOTORS",
    "CIPLA",
    "WIPRO",
    "HCLTECH",
    "ADANIPORTS",
    "ONGC",
)

TIMEFRAME_REQUIREMENTS: dict[FlowTimeframe, tuple[int, int, str]] = {
    # timeframe -> (min_sessions, window_sessions, footer_phrase)
    "daily": (1, 1, "this session"),
    "weekly": (5, 5, "this week"),
    "monthly": (20, 21, "this month"),
}


@dataclass(frozen=True)
class FlowDailyRow:
    session_date: date
    sector: str
    ticker: str
    company_name: str
    gross_turnover_cr: float
    inflow_est_cr: float
    outflow_est_cr: float
    volume: float
    delivery_qty: Optional[float]
    delivery_ratio: Optional[float]
    close: float
    prev_close: float
    open: float
    pct_change: float
    source: str = "YAHOO_FINANCE"


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def compute_flow_proxy(
    *,
    open_price: float,
    close_price: float,
    prev_close: float,
    volume: float,
    delivery_ratio: Optional[float] = None,
) -> tuple[float, float, float, float]:
    """Compute (gross_turnover_cr, pct_change, inflow_est_cr, outflow_est_cr).

    Uses close-to-prev_close return + intraday close-vs-open strength, optionally
    sharpened by delivery_ratio when available. Inflow + Outflow always equals
    gross_turnover_cr so rupee turnover is conserved.
    """
    safe_close = max(0.0, float(close_price))
    safe_open = max(0.0, float(open_price))
    safe_prev = max(0.0, float(prev_close))
    safe_vol = max(0.0, float(volume))

    gross_turnover_cr = (safe_close * safe_vol) / 1e7

    if safe_prev > 0:
        pct_change = ((safe_close - safe_prev) / safe_prev) * 100.0
    elif safe_open > 0:
        pct_change = ((safe_close - safe_open) / safe_open) * 100.0
    else:
        pct_change = 0.0

    intraday_strength = 0.0
    if safe_open > 0 and safe_close > 0:
        intraday_strength = (safe_close - safe_open) / max(safe_open, safe_close)

    direction_score = _clamp(
        0.7 * math.tanh(pct_change / 2.0) + 0.3 * math.tanh(intraday_strength * 10.0),
        -1.0,
        1.0,
    )

    conviction = 1.0
    if delivery_ratio is not None and math.isfinite(delivery_ratio):
        conviction = 0.75 + 0.5 * _clamp(float(delivery_ratio), 0.0, 1.0)

    bull_share = _clamp(0.5 + 0.5 * _clamp(direction_score * conviction, -1.0, 1.0), 0.0, 1.0)
    inflow_est_cr = gross_turnover_cr * bull_share
    outflow_est_cr = gross_turnover_cr * (1.0 - bull_share)
    return (
        round(gross_turnover_cr, 4),
        round(pct_change, 4),
        round(inflow_est_cr, 4),
        round(outflow_est_cr, 4),
    )


def format_period_label(
    timeframe: FlowTimeframe,
    window_start: Optional[date],
    window_end: Optional[date],
) -> str:
    """Format dynamic pill label from real session dates."""
    if window_end is None:
        if timeframe == "daily":
            return "Session pending"
        if timeframe == "weekly":
            return "Weekly pending"
        return "Monthly pending"

    if timeframe == "daily":
        return f"Session {window_end.strftime('%d %b').lstrip('0')} · 9:15–3:30"

    if timeframe == "weekly":
        start_d = window_start or window_end
        start_day = start_d.strftime("%d").lstrip("0")
        end_day = window_end.strftime("%d").lstrip("0")
        if start_d.month == window_end.month and start_d.year == window_end.year:
            return f"Week {start_day}–{end_day} {window_end.strftime('%b')}"
        return f"Week {start_day} {start_d.strftime('%b')}–{end_day} {window_end.strftime('%b')}"

    return window_end.strftime("%b %Y")


def _build_sector_stock_lookup() -> dict[str, tuple[str, str]]:
    """Return ticker -> (company_name, sector) from local equity master."""
    lookup: dict[str, tuple[str, str]] = {}
    for sym, entry in NSE_STOCK_CATALOG.items():
        clean = sym.upper()
        sector = (entry.sector or "").strip() or "Large Cap"
        lookup[clean] = (entry.company_name or clean, sector)
    return lookup


def aggregate_flow_sessions(
    rows: Iterable[FlowDailyRow],
    timeframe: FlowTimeframe,
    *,
    source: str = "FLOW_DAILY",
) -> MarketFlowResponse:
    """Aggregate daily flow snapshots for Daily, Weekly, or Monthly timeframe."""
    min_sessions, window_len, footer_phrase = TIMEFRAME_REQUIREMENTS[timeframe]
    all_rows = list(rows)
    distinct_dates = sorted({r.session_date for r in all_rows})
    sessions_available = len(distinct_dates)
    now_utc = datetime.now(timezone.utc)

    if sessions_available < min_sessions:
        latest = distinct_dates[-1] if distinct_dates else None
        return MarketFlowResponse(
            timeframe=timeframe,
            status="INSUFFICIENT_HISTORY",
            period_label=format_period_label(timeframe, distinct_dates[0] if distinct_dates else None, latest),
            footer_period_phrase=footer_phrase,
            as_of_date=latest.isoformat() if latest else None,
            window_start=distinct_dates[0].isoformat() if distinct_dates else None,
            window_end=latest.isoformat() if latest else None,
            sessions_available=sessions_available,
            sessions_required=min_sessions,
            source=source,
            generated_at=now_utc,
            note=f"Collecting history: {sessions_available}/{min_sessions} sessions",
        )

    window_dates = distinct_dates[-window_len:]
    window_set = set(window_dates)
    window_start = window_dates[0]
    window_end = window_dates[-1]

    # Baseline uses up to 60 prior sessions (excluding current window when enough history exists)
    prior_dates = [d for d in distinct_dates if d < window_start]
    baseline_dates = set(prior_dates[-60:]) if prior_dates else window_set

    by_ticker_window: dict[str, list[FlowDailyRow]] = {}
    by_ticker_baseline_vols: dict[str, list[float]] = {}

    for r in all_rows:
        if r.session_date in window_set:
            by_ticker_window.setdefault(r.ticker, []).append(r)
        if r.session_date in baseline_dates and r.volume > 0:
            by_ticker_baseline_vols.setdefault(r.ticker, []).append(r.volume)

    surge_pct_threshold = {"daily": 2.5, "weekly": 4.5, "monthly": 8.0}[timeframe]

    stock_metrics: list[dict[str, Any]] = []
    for ticker, w_rows in by_ticker_window.items():
        w_rows_sorted = sorted(w_rows, key=lambda x: x.session_date)
        first_row = w_rows_sorted[0]
        last_row = w_rows_sorted[-1]

        base_price = first_row.prev_close if first_row.prev_close > 0 else first_row.open
        if base_price > 0 and last_row.close > 0:
            period_pct = ((last_row.close - base_price) / base_price) * 100.0
        else:
            period_pct = last_row.pct_change

        inflow_cr = sum(r.inflow_est_cr for r in w_rows_sorted)
        outflow_cr = sum(r.outflow_est_cr for r in w_rows_sorted)
        net_flow_cr = inflow_cr - outflow_cr
        turnover_cr = sum(r.gross_turnover_cr for r in w_rows_sorted)

        avg_win_vol = sum(r.volume for r in w_rows_sorted) / max(1, len(w_rows_sorted))
        base_vols = by_ticker_baseline_vols.get(ticker, [])
        avg_base_vol = (sum(base_vols) / len(base_vols)) if base_vols else avg_win_vol
        rel_vol = (avg_win_vol / avg_base_vol) if avg_base_vol > 0 else 1.0
        rel_vol = _clamp(rel_vol, 0.25, 6.0)

        surge = rel_vol >= 1.55 or abs(period_pct) >= surge_pct_threshold

        stock_metrics.append(
            {
                "symbol": ticker,
                "name": last_row.company_name or ticker,
                "sector": last_row.sector or "Large Cap",
                "price": last_row.close,
                "pct_change": round(period_pct, 2),
                "inflow_cr": round(inflow_cr, 2),
                "outflow_cr": round(outflow_cr, 2),
                "net_flow_cr": round(net_flow_cr, 2),
                "turnover_cr": round(turnover_cr, 2),
                "rel_volume": round(rel_vol, 2),
                "surge": surge,
            }
        )

    max_stock_abs = max((abs(s["net_flow_cr"]) for s in stock_metrics), default=1.0) or 1.0
    for s in stock_metrics:
        mag = abs(s["net_flow_cr"])
        norm_sqrt = math.sqrt(mag / max_stock_abs) if max_stock_abs > 0 else 0.5
        s["bubble_size"] = round(_clamp(0.38 + norm_sqrt * 0.62, 0.35, 1.0), 3)
        s["line_density"] = max(1, min(3, math.ceil((mag / max_stock_abs) * 3)))

    # Group by sector
    sector_groups: dict[str, list[dict[str, Any]]] = {}
    for s in stock_metrics:
        sector_groups.setdefault(s["sector"], []).append(s)

    max_sector_total = max(
        (sum(x["turnover_cr"] for x in items) for items in sector_groups.values()),
        default=1.0,
    ) or 1.0

    sector_items: list[FlowSectorItem] = []
    for sector_name, items in sector_groups.items():
        avg_pct = sum(x["pct_change"] for x in items) / max(1, len(items))
        inflow_sum = sum(x["inflow_cr"] for x in items)
        outflow_sum = sum(x["outflow_cr"] for x in items)
        total_sum = inflow_sum + outflow_sum
        net_sum = inflow_sum - outflow_sum
        avg_rel_vol = sum(x["rel_volume"] for x in items) / max(1, len(items))
        sec_surge = any(x["surge"] for x in items) or avg_rel_vol >= 1.45
        line_density = max(1, min(3, math.ceil((total_sum / max_sector_total) * 3)))
        up_c = sum(1 for x in items if x["pct_change"] >= 0)
        down_c = len(items) - up_c

        # Leader stock: highest absolute net flow in sector
        leader = max(items, key=lambda x: abs(x["net_flow_cr"]) + x["turnover_cr"] * 0.25)
        sector_items.append(
            FlowSectorItem(
                sector=sector_name,
                avg_pct=round(avg_pct, 2),
                inflow_cr=round(inflow_sum, 2),
                outflow_cr=round(outflow_sum, 2),
                net_flow_cr=round(net_sum, 2),
                total_cr=round(total_sum, 2),
                rel_volume=round(avg_rel_vol, 2),
                surge=sec_surge,
                line_density=line_density,
                stock_count=len(items),
                up_count=up_c,
                down_count=down_c,
                leader_symbol=leader["symbol"],
                leader_name=leader["name"],
                leader_pct=leader["pct_change"],
                leader_turnover_cr=round(abs(leader["net_flow_cr"]) or leader["turnover_cr"], 2),
            )
        )

    sector_items.sort(key=lambda x: x.total_cr, reverse=True)
    sector_items = sector_items[:15]

    inflow_stocks = sorted(
        [s for s in stock_metrics if s["net_flow_cr"] >= 0],
        key=lambda x: (x["net_flow_cr"], x["pct_change"]),
        reverse=True,
    )[:8]

    outflow_stocks = sorted(
        [s for s in stock_metrics if s["net_flow_cr"] < 0],
        key=lambda x: (abs(x["net_flow_cr"]), -x["pct_change"]),
        reverse=True,
    )[:8]

    def _to_stock_item(d: dict[str, Any]) -> FlowStockItem:
        return FlowStockItem(
            symbol=d["symbol"],
            name=d["name"],
            sector=d["sector"],
            exchange=Exchange.NSE,
            price=d["price"],
            pct_change=d["pct_change"],
            inflow_cr=d["inflow_cr"],
            outflow_cr=d["outflow_cr"],
            net_flow_cr=d["net_flow_cr"],
            turnover_cr=round(abs(d["net_flow_cr"]) or d["turnover_cr"], 2),
            rel_volume=d["rel_volume"],
            surge=d["surge"],
            line_density=d["line_density"],
            bubble_size=d["bubble_size"],
        )

    up_total = sum(1 for s in stock_metrics if s["pct_change"] >= 0)
    down_total = len(stock_metrics) - up_total
    inflow_total_cr = round(sum(s["inflow_cr"] for s in stock_metrics), 2)
    outflow_total_cr = round(sum(s["outflow_cr"] for s in stock_metrics), 2)

    return MarketFlowResponse(
        timeframe=timeframe,
        status="OK",
        period_label=format_period_label(timeframe, window_start, window_end),
        footer_period_phrase=footer_phrase,
        as_of_date=window_end.isoformat(),
        window_start=window_start.isoformat(),
        window_end=window_end.isoformat(),
        sessions_available=sessions_available,
        sessions_required=min_sessions,
        total_stocks=len(stock_metrics),
        up_count=up_total,
        down_count=down_total,
        inflow_total_cr=inflow_total_cr,
        outflow_total_cr=outflow_total_cr,
        sectors=sector_items,
        inflows=[_to_stock_item(s) for s in inflow_stocks],
        outflows=[_to_stock_item(s) for s in outflow_stocks],
        source=source,
        generated_at=now_utc,
    )


class MarketFlowService:
    """Fetches & caches Daily/Weekly/Monthly market flow from Postgres or OHLCV fallback."""

    def __init__(self, market_service: Any, database_url: str = "") -> None:
        self._market_service = market_service
        self._database_url = (database_url or "").strip()
        self._lock = threading.Lock()
        self._cache: dict[FlowTimeframe, tuple[float, MarketFlowResponse]] = {}
        self._ttl_seconds = 120.0

    def get_flow(self, timeframe: FlowTimeframe) -> MarketFlowResponse:
        now = time.monotonic()
        with self._lock:
            cached = self._cache.get(timeframe)
            if cached and cached[0] > now:
                return cached[1]

        rows, source = self._load_sessions_from_db(lookback_sessions=85)
        min_req = TIMEFRAME_REQUIREMENTS[timeframe][0]
        distinct_dates = {r.session_date for r in rows}

        if len(distinct_dates) < min_req:
            fallback_rows = self._load_sessions_from_ohlcv(lookback_days=130)
            if len({r.session_date for r in fallback_rows}) >= len(distinct_dates):
                rows = fallback_rows
                source = "YAHOO_OHLCV_PROXY"

        response = aggregate_flow_sessions(rows, timeframe, source=source)
        with self._lock:
            self._cache[timeframe] = (now + self._ttl_seconds, response)
        return response

    def _load_sessions_from_db(self, lookback_sessions: int = 85) -> tuple[list[FlowDailyRow], str]:
        if not self._database_url:
            return [], "NO_DB"
        try:
            import psycopg

            with psycopg.connect(self._database_url, connect_timeout=4) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT f.date, f.sector, f.ticker,
                               COALESCE(m.company_name, f.ticker) AS company_name,
                               f.gross_turnover_cr, f.inflow_est_cr, f.outflow_est_cr,
                               f.volume, f.delivery_qty, f.delivery_ratio,
                               f.close, f.prev_close, f.open, f.pct_change, f.source
                        FROM public.flow_daily f
                        LEFT JOIN public.sector_stock_map m ON m.ticker = f.ticker
                        WHERE f.date >= (
                            SELECT COALESCE(MIN(d.date), CURRENT_DATE - INTERVAL '140 days')
                            FROM (
                                SELECT DISTINCT date
                                FROM public.flow_daily
                                ORDER BY date DESC
                                LIMIT %s
                            ) d
                        )
                        ORDER BY f.date ASC
                        """,
                        (lookback_sessions,),
                    )
                    db_rows = cur.fetchall()
            parsed: list[FlowDailyRow] = []
            for r in db_rows:
                parsed.append(
                    FlowDailyRow(
                        session_date=r[0],
                        sector=str(r[1]),
                        ticker=str(r[2]),
                        company_name=str(r[3] or r[2]),
                        gross_turnover_cr=float(r[4] or 0),
                        inflow_est_cr=float(r[5] or 0),
                        outflow_est_cr=float(r[6] or 0),
                        volume=float(r[7] or 0),
                        delivery_qty=float(r[8]) if r[8] is not None else None,
                        delivery_ratio=float(r[9]) if r[9] is not None else None,
                        close=float(r[10] or 0),
                        prev_close=float(r[11] or 0),
                        open=float(r[12] or 0),
                        pct_change=float(r[13] or 0),
                        source=str(r[14] or "FLOW_DAILY"),
                    )
                )
            return parsed, "FLOW_DAILY"
        except Exception as exc:
            logger.debug("flow_daily DB read skipped: %s", exc)
            return [], "DB_FALLBACK"

    def _load_sessions_from_ohlcv(self, lookback_days: int = 130) -> list[FlowDailyRow]:
        lookup = _build_sector_stock_lookup()
        end_d = date.today()
        start_d = end_d - timedelta(days=lookback_days)
        rows: list[FlowDailyRow] = []

        for sym in FLOW_UNIVERSE_SYMBOLS:
            company_name, sector = lookup.get(sym, (sym, "Large Cap"))
            bars = self._fetch_bars_with_retry(sym, start_d, end_d)
            if not bars:
                continue

            prev_c = 0.0
            for bar in bars:
                o = float(bar.open)
                c = float(bar.close)
                v = float(bar.volume or 0)
                if c <= 0 or v <= 0:
                    if c > 0:
                        prev_c = c
                    continue
                eff_prev = prev_c if prev_c > 0 else o
                gross_cr, pct_chg, inflow_cr, outflow_cr = compute_flow_proxy(
                    open_price=o,
                    close_price=c,
                    prev_close=eff_prev,
                    volume=v,
                    delivery_ratio=None,
                )
                bar_date = bar.ts.date() if isinstance(bar.ts, datetime) else bar.ts
                rows.append(
                    FlowDailyRow(
                        session_date=bar_date,
                        sector=sector,
                        ticker=sym,
                        company_name=company_name,
                        gross_turnover_cr=gross_cr,
                        inflow_est_cr=inflow_cr,
                        outflow_est_cr=outflow_cr,
                        volume=v,
                        delivery_qty=None,
                        delivery_ratio=None,
                        close=c,
                        prev_close=eff_prev,
                        open=o,
                        pct_change=pct_chg,
                        source="YAHOO_OHLCV_PROXY",
                    )
                )
                prev_c = c
        return rows

    def _fetch_bars_with_retry(self, sym: str, start_d: date, end_d: date) -> list[Any]:
        for attempt in range(3):
            try:
                return self._market_service.get_historical_bars(
                    symbol=sym,
                    exchange=Exchange.NSE,
                    timeframe="1d",
                    start_date=start_d,
                    end_date=end_d,
                    limit=90,
                )
            except Exception as exc:
                if attempt == 2:
                    logger.debug("Historical bars failed for %s: %s", sym, exc)
                    return []
                time.sleep(0.25 * (2**attempt))
        return []


def ingest_flow_eod_to_db(
    *,
    market_service: Any,
    database_url: str,
    lookback_days: int = 10,
) -> tuple[int, str]:
    """Run server-side EOD ingestion and upsert into sector_stock_map, flow_daily & ingestion_runs."""
    import psycopg

    lookup = _build_sector_stock_lookup()
    end_d = date.today()
    start_d = end_d - timedelta(days=max(10, lookback_days))
    run_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc)
    rows_to_upsert: list[FlowDailyRow] = []

    for sym in FLOW_UNIVERSE_SYMBOLS:
        company_name, sector = lookup.get(sym, (sym, "Large Cap"))
        try:
            bars = market_service.get_historical_bars(
                symbol=sym,
                exchange=Exchange.NSE,
                timeframe="1d",
                start_date=start_d,
                end_date=end_d,
                limit=max(10, lookback_days),
            )
        except Exception as exc:
            logger.warning("EOD flow fetch failed for %s: %s", sym, exc)
            continue

        prev_c = 0.0
        for bar in bars:
            o = float(bar.open)
            c = float(bar.close)
            v = float(bar.volume or 0)
            if c <= 0 or v <= 0:
                if c > 0:
                    prev_c = c
                continue
            eff_prev = prev_c if prev_c > 0 else o
            gross_cr, pct_chg, inflow_cr, outflow_cr = compute_flow_proxy(
                open_price=o,
                close_price=c,
                prev_close=eff_prev,
                volume=v,
                delivery_ratio=None,
            )
            bar_date = bar.ts.date() if isinstance(bar.ts, datetime) else bar.ts
            rows_to_upsert.append(
                FlowDailyRow(
                    session_date=bar_date,
                    sector=sector,
                    ticker=sym,
                    company_name=company_name,
                    gross_turnover_cr=gross_cr,
                    inflow_est_cr=inflow_cr,
                    outflow_est_cr=outflow_cr,
                    volume=v,
                    delivery_qty=None,
                    delivery_ratio=None,
                    close=c,
                    prev_close=eff_prev,
                    open=o,
                    pct_change=pct_chg,
                    source="YAHOO_FINANCE",
                )
            )
            prev_c = c
        time.sleep(0.05)  # gentle rate limiting

    with psycopg.connect(database_url, autocommit=True) as conn:
        with conn.cursor() as cur:
            for sym in FLOW_UNIVERSE_SYMBOLS:
                company_name, sector = lookup.get(sym, (sym, "Large Cap"))
                cur.execute(
                    """
                    INSERT INTO public.sector_stock_map (ticker, company_name, sector, exchange, updated_at)
                    VALUES (%s, %s, %s, 'NSE', NOW())
                    ON CONFLICT (ticker) DO UPDATE
                    SET company_name = EXCLUDED.company_name,
                        sector = EXCLUDED.sector,
                        updated_at = NOW()
                    """,
                    (sym, company_name, sector),
                )

            for r in rows_to_upsert:
                cur.execute(
                    """
                    INSERT INTO public.flow_daily (
                        date, sector, ticker, gross_turnover_cr, inflow_est_cr, outflow_est_cr,
                        volume, delivery_qty, delivery_ratio, close, prev_close, open, pct_change, source
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (date, sector, ticker) DO UPDATE
                    SET gross_turnover_cr = EXCLUDED.gross_turnover_cr,
                        inflow_est_cr = EXCLUDED.inflow_est_cr,
                        outflow_est_cr = EXCLUDED.outflow_est_cr,
                        volume = EXCLUDED.volume,
                        delivery_qty = EXCLUDED.delivery_qty,
                        delivery_ratio = EXCLUDED.delivery_ratio,
                        close = EXCLUDED.close,
                        prev_close = EXCLUDED.prev_close,
                        open = EXCLUDED.open,
                        pct_change = EXCLUDED.pct_change,
                        source = EXCLUDED.source
                    """,
                    (
                        r.session_date,
                        r.sector,
                        r.ticker,
                        r.gross_turnover_cr,
                        r.inflow_est_cr,
                        r.outflow_est_cr,
                        r.volume,
                        r.delivery_qty,
                        r.delivery_ratio,
                        r.close,
                        r.prev_close,
                        r.open,
                        r.pct_change,
                        r.source,
                    ),
                )

            cur.execute(
                """
                INSERT INTO public.ingestion_runs (
                    id, run_date, status, rows_upserted, source, started_at, finished_at
                )
                VALUES (%s::uuid, %s, %s, %s, %s, %s, NOW())
                """,
                (
                    run_id,
                    end_d,
                    "OK" if rows_to_upsert else "PARTIAL",
                    len(rows_to_upsert),
                    "YAHOO_FINANCE",
                    started_at,
                ),
            )

    return len(rows_to_upsert), "OK"
