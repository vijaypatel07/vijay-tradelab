"""Backtest metrics, Markdown rendering and JSON artifacts."""

from __future__ import annotations

import json
import math
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SURVIVORSHIP_WARNING = (
    "SURVIVORSHIP BIAS WARNING: this backtest applies the current Nifty 500 "
    "constituent list to historical dates, and free Yahoo Finance data has no "
    "reliable delisted/removed/merged names. Results are therefore biased "
    "optimistic; treat them as research, not an expected return."
)

BASE_CAVEATS = (
    "Signals are evaluated on the completed daily close and enter at the next session's open; "
    "the entry-trigger gap rule can skip a signal.",
    "When a stop and a target are both touched in one bar, the stop is assumed to trigger first "
    "(pessimistic). Gap opens fill at the worse open.",
    "Overlapping positions across different symbols are allowed and each trade is sized from the "
    "configured capital without compounding; this is a trade-sequence study, not a "
    "capital-constrained portfolio simulation.",
    "Max drawdown is measured in R on cumulative net-R ordered by trade exit date, not as a "
    "capital-feasible portfolio drawdown.",
    "Adjusted prices are retroactively adjusted for splits/dividends; costs are modeled from "
    "config, not actual fills.",
    "Trades are assigned to in-sample or out-of-sample by signal date, so an in-sample "
    "trade may exit after the split date.",
    "The in-sample sensitivity grid uses data truncated at the split date (positions open "
    "there are closed at the split-date close, and a signal on the last truncated bar is "
    "skipped), so its default row can differ slightly from the headline in-sample block; "
    "out-of-sample data is evaluated once with the frozen default configuration and is "
    "never used for selection.",
)


def _get(trade: Any, key: str) -> Any:
    if isinstance(trade, Mapping):
        return trade[key]
    return getattr(trade, key)


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _safe_mean(values: Sequence[float]) -> float:
    return float(sum(values) / len(values)) if values else 0.0


def _profit_factor(pnls: Sequence[float]) -> float | None:
    gross_profit = sum(x for x in pnls if x > 0)
    gross_loss = abs(sum(x for x in pnls if x < 0))
    if gross_loss <= 0:
        return None
    return round(gross_profit / gross_loss, 4)


def _max_drawdown_r(rs: Sequence[float]) -> float:
    equity = 0.0
    peak = 0.0
    worst = 0.0
    for r in rs:
        equity += float(r)
        peak = max(peak, equity)
        worst = max(worst, peak - equity)
    return round(worst, 6)


def _subset_metrics(trades: Sequence[Any]) -> dict[str, Any]:
    count = len(trades)
    pnls = [float(_get(t, "net_pnl")) for t in trades]
    rs = [float(_get(t, "r_multiple")) for t in trades]
    wins = [x for x in pnls if x > 0]
    win_rate = round(100.0 * len(wins) / count, 2) if count else 0.0
    ordered = sorted(
        trades,
        key=lambda t: (
            str(_get(t, "exit_date")),
            str(_get(t, "symbol")),
            str(_get(t, "signal_date")),
        ),
    )
    ordered_r = [float(_get(t, "r_multiple")) for t in ordered]
    total_net = float(sum(pnls))
    gross_profit = float(sum(x for x in pnls if x > 0))
    top5 = sorted((x for x in pnls if x > 0), reverse=True)[:5]
    top5_sum = float(sum(top5))
    top5_net_share = round(100.0 * top5_sum / total_net, 2) if total_net > 0 else None
    top5_gross_share = round(100.0 * top5_sum / gross_profit, 2) if gross_profit > 0 else None
    holds = [float(_get(t, "holding_days")) for t in trades]
    return {
        "sample_size": count,
        "trade_count": count,
        "win_rate_pct": win_rate,
        "avg_r": round(_safe_mean(rs), 4) if count else 0.0,
        "expectancy_r": round(_safe_mean(rs), 4) if count else 0.0,
        "expectancy_inr": round(_safe_mean(pnls), 2) if count else 0.0,
        "profit_factor": _profit_factor(pnls) if count else None,
        "max_drawdown_r": _max_drawdown_r(ordered_r) if count else 0.0,
        "total_r": round(float(sum(rs)), 4),
        "total_net_pnl": round(total_net, 2),
        "total_gross_pnl": round(float(sum(float(_get(t, "gross_pnl")) for t in trades)), 2),
        "total_charges": round(float(sum(float(_get(t, "charges")) for t in trades)), 2),
        "avg_holding_days": round(_safe_mean(holds), 2) if count else 0.0,
        "top5_profit_share_pct": top5_net_share,
        "top5_gross_profit_share_pct": top5_gross_share,
    }


def compute_metrics(
    trades: Sequence[Any],
    *,
    label: str = "all",
    start_date: date | str | None = None,
    end_date: date | str | None = None,
) -> dict[str, Any]:
    """Headline metrics plus a year-by-year (by exit year) breakdown."""
    base = _subset_metrics(trades)
    by_year: dict[str, dict[str, Any]] = {}
    years = sorted({str(_as_date(_get(t, "exit_date")).year) for t in trades if _get(t, "exit_date")})
    for year in years:
        subset = [t for t in trades if str(_as_date(_get(t, "exit_date")).year) == year]
        by_year[year] = _subset_metrics(subset)
    base.update(
        {
            "label": label,
            "start_date": str(start_date) if start_date else None,
            "end_date": str(end_date) if end_date else None,
            "by_year": by_year,
        }
    )
    return base


def split_metrics(
    trades: Sequence[Any],
    split_date: date | str,
    *,
    start_date: date | str | None = None,
    end_date: date | str | None = None,
) -> dict[str, dict[str, Any]]:
    """Assign trades by signal date: <= split date is in-sample, > is out-of-sample."""
    split = _as_date(split_date)
    assert split is not None
    is_trades = [t for t in trades if _as_date(_get(t, "signal_date")) <= split]  # type: ignore[operator]
    oos_trades = [t for t in trades if _as_date(_get(t, "signal_date")) > split]  # type: ignore[operator]
    return {
        "all": compute_metrics(trades, label="all", start_date=start_date, end_date=end_date),
        "in_sample": compute_metrics(is_trades, label="in_sample", start_date=start_date, end_date=split),
        "out_of_sample": compute_metrics(oos_trades, label="out_of_sample", start_date=split, end_date=end_date),
    }


def _fmt(value: Any, digits: int = 2) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return "N/A"
        return f"{value:,.{digits}f}"
    return str(value)


def _metrics_table(metrics: Mapping[str, Mapping[str, Any]]) -> list[str]:
    cols = ["all", "in_sample", "out_of_sample"]
    lines = [
        "| Metric | All | In-sample | Out-of-sample |",
        "|---|---:|---:|---:|",
    ]
    rows: list[tuple[str, str, int]] = [
        ("Trades (sample size)", "trade_count", 0),
        ("Win rate %", "win_rate_pct", 2),
        ("Average R (net)", "avg_r", 4),
        ("Expectancy R (net)", "expectancy_r", 4),
        ("Expectancy INR/trade", "expectancy_inr", 2),
        ("Profit factor", "profit_factor", 4),
        ("Max drawdown (R, trade sequence)", "max_drawdown_r", 2),
        ("Total R (net)", "total_r", 2),
        ("Net P&L (INR)", "total_net_pnl", 2),
        ("Charges (INR)", "total_charges", 2),
        ("Avg holding days", "avg_holding_days", 2),
        ("Top-5 / total net profit %", "top5_profit_share_pct", 2),
        ("Top-5 / gross profit %", "top5_gross_profit_share_pct", 2),
    ]
    for label, key, digits in rows:
        vals = " | ".join(_fmt(metrics.get(c, {}).get(key), digits) for c in cols)
        lines.append(f"| {label} | {vals} |")
    return lines


def _year_table(metrics_by_year: Mapping[str, Mapping[str, Any]]) -> list[str]:
    lines = [
        "| Exit year | Trades | Win rate % | Avg R | Net P&L | Profit factor |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for year in sorted(metrics_by_year):
        m = metrics_by_year[year]
        lines.append(
            f"| {year} | {m.get('trade_count', 0)} | {_fmt(m.get('win_rate_pct'), 2)} | "
            f"{_fmt(m.get('avg_r'), 4)} | {_fmt(m.get('total_net_pnl'), 2)} | "
            f"{_fmt(m.get('profit_factor'), 4)} |"
        )
    if len(lines) == 2:
        lines.append("| — | 0 | N/A | N/A | N/A | N/A |")
    return lines


def _sensitivity_table(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    lines = [
        "| Axis | Variant | Trades | Win rate % | Avg R | Profit factor | Max DD R | Total R |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        name = "default" if row.get("is_default") else f"{row.get('axis')}={row.get('value')}"
        lines.append(
            f"| {row.get('axis') or 'default'} | {name} | {row.get('trade_count', 0)} | "
            f"{_fmt(row.get('win_rate_pct'), 2)} | {_fmt(row.get('avg_r'), 4)} | "
            f"{_fmt(row.get('profit_factor'), 4)} | {_fmt(row.get('max_drawdown_r'), 2)} | "
            f"{_fmt(row.get('total_r'), 2)} |"
        )
    if len(rows) == 0:
        lines.append("| — | disabled | — | — | — | — | — | — |")
    return lines


def render_markdown(payload: Mapping[str, Any]) -> str:
    mode = str(payload.get("mode", "")).upper()
    lines: list[str] = [f"# {mode} Backtest Report", ""]
    if payload.get("warnings"):
        lines.append("> **" + str(payload["warnings"][0]) + "**")
        lines.append("")
    meta = payload.get("metadata") or {}
    lines.extend(
        [
            f"- Generated: {payload.get('generated_at')}",
            f"- Period: {payload.get('start')} to {payload.get('end')} "
            f"(IS/OOS split date {payload.get('split_date')}, fraction {payload.get('split_fraction')})",
            f"- Config hash: {payload.get('config_hash')}",
            f"- Universe: {payload.get('universe', {}).get('name')} "
            f"({payload.get('universe', {}).get('loaded')} loaded / "
            f"{payload.get('universe', {}).get('requested')} requested)",
            f"- Data coverage: {json.dumps(payload.get('data_coverage', {}), default=str)}",
            f"- Skipped entries: {json.dumps(payload.get('skipped', {}), default=str)}",
            f"- Results calendar coverage: {json.dumps(payload.get('results_calendar', {}), default=str)}",
            "",
            "## Headline metrics (net of costs)",
            "",
            *_metrics_table(payload.get("metrics", {})),
            "",
            "## Year by year (by exit year, all trades)",
            "",
            *_year_table((payload.get("metrics", {}).get("all", {}) or {}).get("by_year", {})),
            "",
            "## In-sample parameter sensitivity (grid uses IS data only; OOS untouched)",
            "",
            *_sensitivity_table(payload.get("sensitivity", {}).get("rows", [])),
            "",
            "## Caveats and assumptions",
            "",
        ]
    )
    for caveat in payload.get("caveats", []):
        lines.append(f"- {caveat}")
    if meta:
        lines.append("")
        lines.append("## Run metadata")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(meta, indent=2, default=str, sort_keys=True))
        lines.append("```")
    lines.append("")
    lines.append("*Personal use, not investment advice.*")
    lines.append("")
    return "\n".join(lines)


def _json_default(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return asdict(value)
    return str(value)


def save_report(
    payload: Mapping[str, Any],
    out_dir: str | Path,
    *,
    mode: str,
    generated_at: datetime | None = None,
) -> tuple[Path, Path]:
    """Write latest JSON/Markdown plus timestamped copies. Returns (json, markdown)."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    ts = (generated_at or datetime.now()).strftime("%Y%m%d_%H%M%S")
    base = f"backtest_{mode}"
    latest_json = target / f"{base}_latest.json"
    latest_md = target / f"{base}_latest.md"
    stamp_json = target / f"{base}_{ts}.json"
    stamp_md = target / f"{base}_{ts}.md"
    json_text = json.dumps(payload, indent=2, sort_keys=True, default=_json_default)
    md_text = render_markdown(payload)
    for path in (latest_json, stamp_json):
        path.write_text(json_text, encoding="utf-8")
    for path in (latest_md, stamp_md):
        path.write_text(md_text, encoding="utf-8")
    return latest_json, latest_md
