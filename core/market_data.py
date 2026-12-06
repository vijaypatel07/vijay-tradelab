"""Market data fetching (yfinance + optional nselib), stock catalog, and ECharts/Plotly specs."""

from __future__ import annotations

import importlib.util
import time
from datetime import datetime
from typing import Any

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.db import IST

KEY_INDICES: dict[str, str] = {
    "NIFTY 50": "^NSEI",
    "SENSEX": "^BSESN",
    "BANK NIFTY": "^NSEBANK",
}

INDEX_ALIASES: dict[str, str] = {
    "NIFTY": "^NSEI",
    "NIFTY 50": "^NSEI",
    "NIFTY50": "^NSEI",
    "^NSEI": "^NSEI",
    "SENSEX": "^BSESN",
    "^BSESN": "^BSESN",
    "BANKNIFTY": "^NSEBANK",
    "BANK NIFTY": "^NSEBANK",
    "NIFTY BANK": "^NSEBANK",
    "^NSEBANK": "^NSEBANK",
}

POPULAR_NSE_STOCKS: list[str] = [
    "RELIANCE.NS",
    "TCS.NS",
    "HDFCBANK.NS",
    "INFY.NS",
    "ICICIBANK.NS",
    "SBIN.NS",
    "BHARTIARTL.NS",
    "ITC.NS",
    "LT.NS",
    "AXISBANK.NS",
    "KOTAKBANK.NS",
    "HINDUNILVR.NS",
    "BAJFINANCE.NS",
    "MARUTI.NS",
    "TATAMOTORS.NS",
    "SUNPHARMA.NS",
    "TITAN.NS",
    "WIPRO.NS",
    "HCLTECH.NS",
    "NTPC.NS",
    "POWERGRID.NS",
    "ONGC.NS",
    "TATASTEEL.NS",
    "JSWSTEEL.NS",
    "M&M.NS",
    "ADANIENT.NS",
    "ADANIPORTS.NS",
    "TRENT.NS",
    "BEL.NS",
    "ASIANPAINT.NS",
    "DRREDDY.NS",
    "CIPLA.NS",
]

INTERVAL_ALLOWED_PERIODS: dict[str, tuple[str, ...]] = {
    "1m": ("1d", "5d"),
    "5m": ("1d", "5d", "1mo"),
    "15m": ("5d", "1mo"),
    "1h": ("5d", "1mo", "3mo", "6mo"),
    "1d": ("1mo", "3mo", "6mo", "1y", "2y"),
    "1wk": ("6mo", "1y", "2y", "5y"),
}

DEFAULT_PERIOD_FOR_INTERVAL: dict[str, str] = {
    "1m": "5d",
    "5m": "5d",
    "15m": "1mo",
    "1h": "1mo",
    "1d": "6mo",
    "1wk": "1y",
}


def has_nselib() -> bool:
    """Return True if optional nselib package is installed."""
    return importlib.util.find_spec("nselib") is not None


def normalize_indian_symbol(raw_symbol: str) -> str:
    """Normalize an Indian equity or index ticker for Yahoo Finance."""
    cleaned = raw_symbol.strip().upper()
    if not cleaned:
        return ""
    if cleaned in INDEX_ALIASES:
        return INDEX_ALIASES[cleaned]
    if cleaned.startswith("^") or cleaned.endswith(".NS") or cleaned.endswith(".BO"):
        return cleaned
    return f"{cleaned}.NS"


def coerce_period_for_interval(interval: str, requested_period: str | None) -> str:
    """Return a yfinance-safe period for the requested interval."""
    allowed = INTERVAL_ALLOWED_PERIODS.get(interval, ("6mo", "1y"))
    if requested_period in allowed:
        return requested_period
    return DEFAULT_PERIOD_FOR_INTERVAL.get(interval, allowed[0])


def normalize_ohlcv_df(df: pd.DataFrame) -> pd.DataFrame:
    """Standardize OHLCV columns and convert timestamps to IST."""
    if df is None or df.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    out = df.copy()
    if isinstance(out.columns, pd.MultiIndex):
        out.columns = [str(col[0]) for col in out.columns]

    required = ["Open", "High", "Low", "Close"]
    for col in required:
        if col not in out.columns:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])

    if "Volume" not in out.columns:
        out["Volume"] = 0

    out = out[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    if out.empty:
        return out

    idx = pd.DatetimeIndex(out.index)
    if idx.tz is None:
        idx = idx.tz_localize(IST)
    else:
        idx = idx.tz_convert(IST)
    out.index = idx
    return out.sort_index()


def _try_nselib_last_price(symbol: str) -> float | None:
    """Optional nselib quote fallback when installed and yfinance is unavailable."""
    if not has_nselib() or not symbol.endswith(".NS"):
        return None
    try:
        from nselib import capital_market  # type: ignore

        bare = symbol[:-3]
        data = capital_market.price_volume_and_deliverable_position_data(
            symbol=bare, period="1W"
        )
        if data is not None and not data.empty and "ClosePrice" in data.columns:
            val = str(data["ClosePrice"].iloc[-1]).replace(",", "").strip()
            return float(val)
    except Exception:
        return None
    return None


def fetch_ohlcv(
    symbol: str,
    period: str = "5d",
    interval: str = "15m",
    max_retries: int = 2,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Fetch OHLCV candles from yfinance with exponential backoff retries."""
    import yfinance as yf

    norm_symbol = normalize_indian_symbol(symbol)
    if not norm_symbol:
        return pd.DataFrame(), {
            "symbol": "",
            "latency_ms": 0.0,
            "source": "none",
            "error": "Empty symbol",
        }

    safe_period = coerce_period_for_interval(interval, period)
    last_error = ""
    start = time.perf_counter()

    for attempt in range(max_retries + 1):
        try:
            ticker = yf.Ticker(norm_symbol)
            raw = ticker.history(period=safe_period, interval=interval, auto_adjust=False)
            df = normalize_ohlcv_df(raw)
            if not df.empty:
                latency_ms = round((time.perf_counter() - start) * 1000.0, 1)
                return df, {
                    "symbol": norm_symbol,
                    "period": safe_period,
                    "interval": interval,
                    "latency_ms": latency_ms,
                    "source": "yfinance",
                    "error": "",
                }
            last_error = f"No candle data returned for {norm_symbol}."
        except Exception as exc:
            last_error = str(exc)

        if attempt < max_retries:
            time.sleep(0.3 * (2**attempt))

    latency_ms = round((time.perf_counter() - start) * 1000.0, 1)
    return pd.DataFrame(), {
        "symbol": norm_symbol,
        "period": safe_period,
        "interval": interval,
        "latency_ms": latency_ms,
        "source": "yfinance",
        "error": last_error or "Data fetch failed.",
    }


def fetch_quote_snapshot(symbol: str) -> dict[str, Any]:
    """Fetch latest price, daily change, day high/low, volume, and 20-EMA trend."""
    norm_symbol = normalize_indian_symbol(symbol)
    daily_df, daily_meta = fetch_ohlcv(norm_symbol, period="1mo", interval="1d", max_retries=1)
    intraday_df, intra_meta = fetch_ohlcv(norm_symbol, period="5d", interval="5m", max_retries=1)

    if daily_df.empty and intraday_df.empty:
        nselib_ltp = _try_nselib_last_price(norm_symbol)
        if nselib_ltp is not None:
            return {
                "symbol": norm_symbol,
                "ltp": round(nselib_ltp, 2),
                "prev_close": round(nselib_ltp, 2),
                "change": 0.0,
                "change_pct": 0.0,
                "day_high": round(nselib_ltp, 2),
                "day_low": round(nselib_ltp, 2),
                "volume": 0,
                "ema20": None,
                "above_ema20": None,
                "latency_ms": daily_meta.get("latency_ms", 0.0),
                "source": "nselib",
                "error": "",
            }
        return {
            "symbol": norm_symbol,
            "ltp": None,
            "prev_close": None,
            "change": 0.0,
            "change_pct": 0.0,
            "day_high": None,
            "day_low": None,
            "volume": 0,
            "ema20": None,
            "above_ema20": None,
            "latency_ms": daily_meta.get("latency_ms", 0.0),
            "source": "unavailable",
            "error": intra_meta.get("error") or daily_meta.get("error") or "No quote available.",
        }

    if not intraday_df.empty:
        ltp = float(intraday_df["Close"].iloc[-1])
        latest_date = intraday_df.index[-1].date()
        same_day = intraday_df[intraday_df.index.date == latest_date]
        day_high = float(same_day["High"].max())
        day_low = float(same_day["Low"].min())
        volume = int(same_day["Volume"].sum())
        latency_ms = intra_meta.get("latency_ms", 0.0)
    else:
        ltp = float(daily_df["Close"].iloc[-1])
        day_high = float(daily_df["High"].iloc[-1])
        day_low = float(daily_df["Low"].iloc[-1])
        volume = int(daily_df["Volume"].iloc[-1])
        latency_ms = daily_meta.get("latency_ms", 0.0)

    if len(daily_df) >= 2:
        last_daily_date = daily_df.index[-1].date()
        if not intraday_df.empty and last_daily_date < intraday_df.index[-1].date():
            prev_close = float(daily_df["Close"].iloc[-1])
        else:
            prev_close = float(daily_df["Close"].iloc[-2])
    elif not daily_df.empty:
        prev_close = float(daily_df["Open"].iloc[-1])
    else:
        prev_close = float(intraday_df["Open"].iloc[0])

    change = round(ltp - prev_close, 2)
    change_pct = round((change / prev_close) * 100.0, 2) if prev_close > 0 else 0.0

    ema20: float | None = None
    above_ema20: bool | None = None
    month_high: float | None = None
    month_low: float | None = None
    month_return_pct: float | None = None
    if not daily_df.empty:
        month_high = round(float(daily_df["High"].max()), 2)
        month_low = round(float(daily_df["Low"].min()), 2)
        first_close = float(daily_df["Close"].iloc[0])
        if first_close > 0:
            month_return_pct = round(((ltp - first_close) / first_close) * 100.0, 2)
    if len(daily_df) >= 5:
        ema_series = daily_df["Close"].ewm(span=20, adjust=False).mean()
        ema20 = round(float(ema_series.iloc[-1]), 2)
        above_ema20 = ltp >= ema20

    return {
        "symbol": norm_symbol,
        "ltp": round(ltp, 2),
        "prev_close": round(prev_close, 2),
        "change": change,
        "change_pct": change_pct,
        "day_high": round(day_high, 2),
        "day_low": round(day_low, 2),
        "month_high": month_high,
        "month_low": month_low,
        "month_return_pct": month_return_pct,
        "volume": volume,
        "ema20": ema20,
        "above_ema20": above_ema20,
        "latency_ms": latency_ms,
        "source": "yfinance",
        "error": "",
    }


def fetch_candles_for_sl_check(symbol: str, opened_at_iso: str) -> pd.DataFrame:
    """Fetch intraday (or daily fallback) candles covering the time since entry."""
    try:
        opened_dt = datetime.fromisoformat(opened_at_iso)
        if opened_dt.tzinfo is None:
            opened_dt = opened_dt.replace(tzinfo=IST)
        age_days = max(0, (datetime.now(IST) - opened_dt.astimezone(IST)).days)
    except ValueError:
        age_days = 5

    if age_days <= 4:
        df, _ = fetch_ohlcv(symbol, period="5d", interval="5m", max_retries=1)
        if not df.empty:
            return df
    if age_days <= 28:
        df, _ = fetch_ohlcv(symbol, period="1mo", interval="15m", max_retries=1)
        if not df.empty:
            return df

    df, _ = fetch_ohlcv(symbol, period="1y", interval="1d", max_retries=1)
    return df


def build_echarts_candlestick_option(
    df: pd.DataFrame,
    symbol: str,
    interval: str = "15m",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_volume: bool = True,
    open_position: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a TradingView-style Apache ECharts option using dataset.source."""
    if df is None or df.empty:
        return {}

    chart_df = df.copy()
    time_fmt = "%d %b %y" if interval in ("1d", "1wk") else "%d %b %H:%M"
    chart_df["Time"] = chart_df.index.strftime(time_fmt)
    chart_df["Open"] = chart_df["Open"].round(2)
    chart_df["Close"] = chart_df["Close"].round(2)
    chart_df["Low"] = chart_df["Low"].round(2)
    chart_df["High"] = chart_df["High"].round(2)
    chart_df["EMA20"] = chart_df["Close"].ewm(span=20, adjust=False).mean().round(2)
    chart_df["EMA50"] = chart_df["Close"].ewm(span=50, adjust=False).mean().round(2)
    source_df = chart_df[["Time", "Open", "Close", "Low", "High", "Volume", "EMA20", "EMA50"]].reset_index(
        drop=True
    )

    mark_lines: list[dict[str, Any]] = []
    if open_position is not None:
        if open_position.get("avg_entry_price") is not None:
            val = round(float(open_position["avg_entry_price"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "Entry",
                    "lineStyle": {"color": "#38BDF8", "type": "dashed"},
                    "label": {"formatter": f"Entry {val}"},
                }
            )
        if open_position.get("stop_loss") is not None:
            val = round(float(open_position["stop_loss"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "SL",
                    "lineStyle": {"color": "#F23645", "type": "dashed"},
                    "label": {"formatter": f"SL {val}"},
                }
            )
        if open_position.get("target_price") is not None:
            val = round(float(open_position["target_price"]), 2)
            mark_lines.append(
                {
                    "yAxis": val,
                    "name": "Target",
                    "lineStyle": {"color": "#089981", "type": "dashed"},
                    "label": {"formatter": f"Target {val}"},
                }
            )

    candle_series: dict[str, Any] = {
        "name": symbol,
        "type": "candlestick",
        "xAxisIndex": 0,
        "yAxisIndex": 0,
        "encode": {"x": "Time", "y": ["Open", "Close", "Low", "High"]},
        "itemStyle": {
            "color": "#089981",
            "color0": "#F23645",
            "borderColor": "#089981",
            "borderColor0": "#F23645",
        },
    }
    if mark_lines:
        candle_series["markLine"] = {
            "symbol": ["none", "none"],
            "silent": True,
            "data": mark_lines,
        }

    series: list[dict[str, Any]] = [candle_series]
    if show_ema20 and len(source_df) >= 2:
        series.append(
            {
                "name": "EMA 20",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "showSymbol": False,
                "lineStyle": {"width": 1.6, "color": "#2962FF"},
                "encode": {"x": "Time", "y": "EMA20"},
            }
        )
    if show_ema50 and len(source_df) >= 2:
        series.append(
            {
                "name": "EMA 50",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "showSymbol": False,
                "lineStyle": {"width": 1.6, "color": "#F59E0B"},
                "encode": {"x": "Time", "y": "EMA50"},
            }
        )

    if show_volume:
        series.append(
            {
                "name": "Volume",
                "type": "bar",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "encode": {"x": "Time", "y": "Volume"},
                "itemStyle": {"color": "#3B82F6", "opacity": 0.45},
            }
        )
        grids = [
            {"left": "6%", "right": "3%", "top": "10%", "height": "55%"},
            {"left": "6%", "right": "3%", "top": "71%", "height": "15%"},
        ]
        x_axes = [
            {"type": "category", "gridIndex": 0, "boundaryGap": True, "axisLine": {"onZero": False}},
            {
                "type": "category",
                "gridIndex": 1,
                "boundaryGap": True,
                "axisLabel": {"show": False},
                "axisTick": {"show": False},
            },
        ]
        y_axes = [
            {"scale": True, "gridIndex": 0},
            {"scale": True, "gridIndex": 1, "splitNumber": 2, "axisLabel": {"show": False}},
        ]
        zoom_axes = [0, 1]
    else:
        grids = [{"left": "6%", "right": "3%", "top": "10%", "height": "74%"}]
        x_axes = [{"type": "category", "gridIndex": 0, "boundaryGap": True, "axisLine": {"onZero": False}}]
        y_axes = [{"scale": True, "gridIndex": 0}]
        zoom_axes = [0]

    return {
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross"}},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": grids,
        "xAxis": x_axes,
        "yAxis": y_axes,
        "dataZoom": [
            {"type": "inside", "xAxisIndex": zoom_axes, "start": 35, "end": 100},
            {"type": "slider", "xAxisIndex": zoom_axes, "top": "91%", "height": 18, "start": 35, "end": 100},
        ],
        "series": series,
    }


def build_echarts_equity_option(curve_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts equity curve & drawdown spec using dataset.source."""
    if curve_df is None or curve_df.empty:
        return {}

    plot_df = curve_df.copy()
    plot_df["Trade"] = "#" + plot_df["trade_num"].astype(str)
    source_df = plot_df[["Trade", "equity", "drawdown_pct", "symbol", "net_pnl"]].reset_index(
        drop=True
    )

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": [
            {"left": 14, "right": 14, "top": 38, "height": "48%"},
            {"left": 14, "right": 14, "top": "68%", "height": "17%"},
        ],
        "xAxis": [
            {"type": "category", "gridIndex": 0, "boundaryGap": False, "axisTick": {"show": False}},
            {"type": "category", "gridIndex": 1, "axisLabel": {"show": False}, "axisTick": {"show": False}},
        ],
        "yAxis": [
            {"type": "value", "gridIndex": 0, "scale": True, "axisLabel": {"formatter": "₹%,.0f"}},
            {"type": "value", "gridIndex": 1, "axisLabel": {"formatter": "%.1f%%"}},
        ],
        "dataZoom": [
            {"type": "inside", "xAxisIndex": [0, 1]},
            {"type": "slider", "xAxisIndex": [0, 1], "top": "91%", "height": 16},
        ],
        "series": [
            {
                "name": "Equity (₹)",
                "type": "line",
                "xAxisIndex": 0,
                "yAxisIndex": 0,
                "smooth": 0.3,
                "showSymbol": len(source_df) <= 12,
                "areaStyle": {"opacity": 0.18},
                "lineStyle": {"width": 2.5},
                "encode": {"x": "Trade", "y": "equity", "tooltip": ["equity", "net_pnl", "symbol"]},
            },
            {
                "name": "Drawdown (%)",
                "type": "bar",
                "xAxisIndex": 1,
                "yAxisIndex": 1,
                "itemStyle": {"color": "#F23645"},
                "encode": {"x": "Trade", "y": "drawdown_pct"},
            },
        ],
    }


def build_echarts_strategy_bar_option(strat_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts strategy Net P&L & Win Rate comparison chart."""
    if strat_df is None or strat_df.empty:
        return {}

    source_df = strat_df[["Strategy", "Net P&L (₹)", "Win Rate (%)", "Trades"]].reset_index(
        drop=True
    )
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source_df},
        "grid": {"left": 14, "right": 14, "top": 42, "bottom": 12},
        "xAxis": {"type": "category", "axisTick": {"show": False}},
        "yAxis": [
            {"type": "value", "name": "Net P&L", "axisLabel": {"formatter": "₹%,.0f"}},
            {"type": "value", "name": "Win Rate", "min": 0, "max": 100, "axisLabel": {"formatter": "%.0f%%"}},
        ],
        "series": [
            {
                "name": "Net P&L (₹)",
                "type": "bar",
                "barMaxWidth": 42,
                "yAxisIndex": 0,
                "encode": {"x": "Strategy", "y": "Net P&L (₹)"},
            },
            {
                "name": "Win Rate (%)",
                "type": "line",
                "smooth": 0.25,
                "yAxisIndex": 1,
                "encode": {"x": "Strategy", "y": "Win Rate (%)"},
            },
        ],
    }


def build_echarts_allocation_option(df: pd.DataFrame, name_col: str, title: str) -> dict[str, Any]:
    """Build an Apache ECharts donut chart spec for stock or sector allocation."""
    if df is None or df.empty:
        return {}

    source_df = df[[name_col, "Market Value (₹)"]].reset_index(drop=True)
    return {
        "tooltip": {"trigger": "item", "formatter": "{b}: ({d}%)"},
        "legend": {"bottom": 0, "icon": "circle", "itemWidth": 8, "itemHeight": 8},
        "dataset": {"source": source_df},
        "series": [
            {
                "name": title,
                "type": "pie",
                "radius": ["52%", "78%"],
                "center": ["50%", "42%"],
                "padAngle": 2,
                "itemStyle": {"borderRadius": 6},
                "avoidLabelOverlap": True,
                "label": {"show": False},
                "encode": {"itemName": name_col, "value": "Market Value (₹)"},
            }
        ],
    }


def build_echarts_daily_pnl_option(daily_df: pd.DataFrame) -> dict[str, Any]:
    """Build a Zerodha Console-style daily Net P&L bar chart with green/red splits."""
    if daily_df is None or daily_df.empty:
        return {}

    source = daily_df[["Date", "Net P&L (₹)", "Trades", "Win Rate (%)"]].copy()
    source["Profit"] = source["Net P&L (₹)"].where(source["Net P&L (₹)"] >= 0, None)
    source["Loss"] = source["Net P&L (₹)"].where(source["Net P&L (₹)"] < 0, None)
    source = source.reset_index(drop=True)

    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source},
        "grid": {"left": 14, "right": 14, "top": 38, "bottom": 14},
        "xAxis": {"type": "category", "axisTick": {"show": False}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "₹%,.0f"}},
        "series": [
            {
                "name": "Profit",
                "type": "bar",
                "stack": "pnl",
                "barMaxWidth": 34,
                "itemStyle": {"color": "#089981"},
                "encode": {"x": "Date", "y": "Profit", "tooltip": ["Net P&L (₹)", "Trades", "Win Rate (%)"]},
            },
            {
                "name": "Loss",
                "type": "bar",
                "stack": "pnl",
                "barMaxWidth": 34,
                "itemStyle": {"color": "#F23645"},
                "encode": {"x": "Date", "y": "Loss", "tooltip": ["Net P&L (₹)", "Trades", "Win Rate (%)"]},
            },
        ],
    }


def build_candlestick_figure(
    df: pd.DataFrame,
    symbol: str,
    interval: str = "15m",
    show_ema20: bool = True,
    show_ema50: bool = True,
    show_volume: bool = True,
    open_position: dict[str, Any] | None = None,
) -> go.Figure:
    """Build a Plotly candlestick figure with Indian market rangebreaks (kept for compatibility)."""
    rows = 2 if show_volume else 1
    row_heights = [0.76, 0.24] if show_volume else [1.0]

    fig = make_subplots(
        rows=rows,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        row_heights=row_heights,
    )

    if df is None or df.empty:
        fig.update_layout(
            title=f"{symbol} — No chart data available",
            height=480,
            xaxis_rangeslider_visible=False,
        )
        return fig

    fig.add_trace(
        go.Candlestick(
            x=df.index,
            open=df["Open"],
            high=df["High"],
            low=df["Low"],
            close=df["Close"],
            name=symbol,
            increasing_line_color="#089981",
            decreasing_line_color="#F23645",
        ),
        row=1,
        col=1,
    )

    if show_ema20 and len(df) >= 2:
        ema20 = df["Close"].ewm(span=20, adjust=False).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=ema20,
                mode="lines",
                name="EMA 20",
                line=dict(color="#2962FF", width=1.6),
            ),
            row=1,
            col=1,
        )

    if show_ema50 and len(df) >= 2:
        ema50 = df["Close"].ewm(span=50, adjust=False).mean()
        fig.add_trace(
            go.Scatter(
                x=df.index,
                y=ema50,
                mode="lines",
                name="EMA 50",
                line=dict(color="#F59E0B", width=1.6),
            ),
            row=1,
            col=1,
        )

    if open_position is not None:
        avg_entry = open_position.get("avg_entry_price")
        sl = open_position.get("stop_loss")
        tgt = open_position.get("target_price")
        if avg_entry is not None:
            fig.add_hline(
                y=float(avg_entry),
                line_dash="dot",
                line_color="#38BDF8",
                annotation_text=f"Entry ₹{float(avg_entry):,.2f}",
                row=1,
                col=1,
            )
        if sl is not None:
            fig.add_hline(
                y=float(sl),
                line_dash="dash",
                line_color="#F23645",
                annotation_text=f"SL ₹{float(sl):,.2f}",
                row=1,
                col=1,
            )
        if tgt is not None:
            fig.add_hline(
                y=float(tgt),
                line_dash="dash",
                line_color="#089981",
                annotation_text=f"Target ₹{float(tgt):,.2f}",
                row=1,
                col=1,
            )

    if show_volume and "Volume" in df.columns:
        vol_colors = [
            "#089981" if c >= o else "#F23645"
            for o, c in zip(df["Open"], df["Close"])
        ]
        fig.add_trace(
            go.Bar(
                x=df.index,
                y=df["Volume"],
                name="Volume",
                marker_color=vol_colors,
                opacity=0.65,
            ),
            row=2,
            col=1,
        )

    rangebreaks: list[dict[str, Any]] = [dict(bounds=["sat", "mon"])]
    if interval not in ("1d", "1wk"):
        rangebreaks.append(dict(bounds=[15.5, 9.25], pattern="hour"))

    fig.update_xaxes(rangebreaks=rangebreaks)
    fig.update_layout(
        title=f"{symbol} ({interval})",
        height=520 if show_volume else 460,
        xaxis_rangeslider_visible=False,
        margin=dict(l=16, r=16, t=44, b=16),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hovermode="x unified",
    )
    return fig


def is_indian_market_open(now_dt: datetime | None = None) -> tuple[bool, str]:
    """Return (is_open, formatted_ist_time) for NSE/BSE cash market hours (09:15–15:30 IST)."""
    dt = (now_dt.astimezone(IST) if now_dt and now_dt.tzinfo else (now_dt.replace(tzinfo=IST) if now_dt else datetime.now(IST)))
    time_label = dt.strftime("%H:%M IST")
    if dt.weekday() >= 5:
        return False, time_label
    minutes = dt.hour * 60 + dt.minute
    is_open = (9 * 60 + 15) <= minutes <= (15 * 60 + 30)
    return is_open, time_label


def fetch_stock_fundamentals(symbol: str) -> dict[str, Any]:
    """Fetch company fundamentals and 52-week range safely from yfinance."""
    import yfinance as yf

    norm = normalize_indian_symbol(symbol)
    if not norm:
        return {"symbol": "", "error": "Empty symbol"}
    try:
        ticker = yf.Ticker(norm)
        info = ticker.info or {}
        fast = getattr(ticker, "fast_info", None)
        ltp = info.get("currentPrice") or info.get("regularMarketPrice")
        if ltp is None and fast is not None:
            ltp = getattr(fast, "last_price", None)
        w52_high = info.get("fiftyTwoWeekHigh") or (getattr(fast, "year_high", None) if fast else None)
        w52_low = info.get("fiftyTwoWeekLow") or (getattr(fast, "year_low", None) if fast else None)
        mcap = info.get("marketCap") or (getattr(fast, "market_cap", None) if fast else None)

        div_yield = info.get("dividendYield")
        roe = info.get("returnOnEquity")
        return {
            "symbol": norm,
            "company_name": info.get("shortName") or info.get("longName") or norm,
            "sector": info.get("sector") or "Indian Equity",
            "industry": info.get("industry") or "—",
            "current_price": round(float(ltp), 2) if ltp is not None else None,
            "market_cap": float(mcap) if mcap is not None else None,
            "pe_ratio": round(float(info["trailingPE"]), 2) if info.get("trailingPE") else None,
            "pb_ratio": round(float(info["priceToBook"]), 2) if info.get("priceToBook") else None,
            "roe_pct": round(float(roe) * 100.0, 2) if roe is not None else None,
            "dividend_yield_pct": round(float(div_yield) * 100.0, 2) if div_yield is not None else None,
            "fifty_two_week_high": round(float(w52_high), 2) if w52_high is not None else None,
            "fifty_two_week_low": round(float(w52_low), 2) if w52_low is not None else None,
            "beta": round(float(info["beta"]), 2) if info.get("beta") is not None else None,
            "error": "",
        }
    except Exception as exc:
        return {"symbol": norm, "company_name": norm, "error": str(exc)}


def build_echarts_sip_option(sip_df: pd.DataFrame) -> dict[str, Any]:
    """Build an Apache ECharts SIP wealth projection chart using dataset.source."""
    if sip_df is None or sip_df.empty:
        return {}
    source = sip_df[["Year", "Invested (₹)", "Projected Value (₹)", "Est. Gain (₹)"]].reset_index(
        drop=True
    )
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"top": 0, "left": 0, "icon": "roundRect", "itemWidth": 10, "itemHeight": 10},
        "dataset": {"source": source},
        "grid": {"left": 14, "right": 14, "top": 40, "bottom": 16},
        "xAxis": {"type": "category", "boundaryGap": False, "axisTick": {"show": False}},
        "yAxis": {"type": "value", "axisLabel": {"formatter": "₹%,.0f"}},
        "series": [
            {
                "name": "Invested (₹)",
                "type": "line",
                "smooth": 0.25,
                "showSymbol": False,
                "lineStyle": {"width": 2, "type": "dashed"},
                "encode": {"x": "Year", "y": "Invested (₹)"},
            },
            {
                "name": "Projected Value (₹)",
                "type": "line",
                "smooth": 0.3,
                "showSymbol": True,
                "areaStyle": {"opacity": 0.18},
                "lineStyle": {"width": 2.5},
                "encode": {"x": "Year", "y": "Projected Value (₹)", "tooltip": ["Invested (₹)", "Projected Value (₹)", "Est. Gain (₹)"]},
            },
        ],
    }
