from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from signals.reporting import (
    SURVIVORSHIP_WARNING,
    compute_metrics,
    render_markdown,
    save_report,
    split_metrics,
)


def _trade(
    *,
    net_pnl: float,
    r: float,
    exit_date: str,
    signal_date: str = "2024-01-02",
    gross_pnl: float | None = None,
    charges: float = 0.0,
    holding_days: int = 5,
    symbol: str = "TEST",
    exit_reason: str = "T2",
) -> dict:
    return {
        "symbol": symbol,
        "signal_date": date.fromisoformat(signal_date),
        "entry_date": date.fromisoformat(signal_date),
        "exit_date": date.fromisoformat(exit_date),
        "net_pnl": net_pnl,
        "gross_pnl": net_pnl + charges if gross_pnl is None else gross_pnl,
        "charges": charges,
        "r_multiple": r,
        "holding_days": holding_days,
        "final_exit_reason": exit_reason,
    }


def test_metrics_no_losses_profit_factor_is_none() -> None:
    trades = [
        _trade(net_pnl=100.0, r=1.0, exit_date="2024-02-01"),
        _trade(net_pnl=50.0, r=0.5, exit_date="2024-02-02"),
    ]
    m = compute_metrics(trades, label="all")
    assert m["sample_size"] == 2
    assert m["trade_count"] == 2
    assert m["win_rate_pct"] == 100.0
    assert m["profit_factor"] is None
    assert m["avg_r"] == 0.75
    assert m["expectancy_r"] == 0.75
    assert m["expectancy_inr"] == 75.0
    assert m["total_r"] == 1.5
    assert m["total_net_pnl"] == 150.0
    assert m["top5_profit_share_pct"] == 100.0
    assert m["top5_gross_profit_share_pct"] == 100.0
    assert m["by_year"]["2024"]["trade_count"] == 2


def test_metrics_negative_total_has_na_top5_share_and_gross_share() -> None:
    trades = [
        _trade(net_pnl=100.0, r=1.0, exit_date="2024-02-01"),
        _trade(net_pnl=-300.0, r=-3.0, exit_date="2024-02-02"),
    ]
    m = compute_metrics(trades)
    assert m["total_net_pnl"] == -200.0
    assert m["top5_profit_share_pct"] is None
    assert m["top5_gross_profit_share_pct"] == 100.0
    assert m["win_rate_pct"] == 50.0
    assert m["profit_factor"] == 0.3333
    assert m["expectancy_r"] == -1.0
    assert m["expectancy_inr"] == -100.0
    assert m["max_drawdown_r"] == 3.0


def test_empty_metrics_are_zero_and_none() -> None:
    m = compute_metrics([])
    assert m["sample_size"] == 0
    assert m["win_rate_pct"] == 0.0
    assert m["avg_r"] == 0.0
    assert m["profit_factor"] is None
    assert m["max_drawdown_r"] == 0.0
    assert m["top5_profit_share_pct"] is None
    assert m["by_year"] == {}


def test_top5_concentration_and_drawdown_ordering_by_exit_date() -> None:
    # Input deliberately out of exit-date order. Net P&L 350, top-5 sum 400.
    trades = [
        _trade(net_pnl=70.0, r=0.7, exit_date="2024-01-10", symbol="E"),
        _trade(net_pnl=100.0, r=1.0, exit_date="2024-01-01", symbol="A"),
        _trade(net_pnl=-50.0, r=-0.5, exit_date="2024-01-05", symbol="D"),
        _trade(net_pnl=90.0, r=0.9, exit_date="2024-01-03", symbol="C"),
        _trade(net_pnl=80.0, r=0.8, exit_date="2024-01-02", symbol="B"),
        _trade(net_pnl=60.0, r=0.6, exit_date="2024-01-04", symbol="F"),
    ]
    m = compute_metrics(trades)
    assert m["total_net_pnl"] == 350.0
    assert m["win_rate_pct"] == 83.33
    assert m["top5_profit_share_pct"] == round(100.0 * 400.0 / 350.0, 2)
    assert m["top5_gross_profit_share_pct"] == 100.0
    # Exit-date order: A 1.0, B ->1.8, C->2.7, F->3.3, D->2.8, E->3.5.
    # Peak 3.3, trough 2.8 => 0.5 R drawdown (not the loss ordering).
    assert m["max_drawdown_r"] == 0.5
    # Year table keyed by exit year.
    trades.append(_trade(net_pnl=10.0, r=0.1, exit_date="2025-01-02", signal_date="2024-12-30", symbol="G"))
    m2 = compute_metrics(trades)
    assert sorted(m2["by_year"]) == ["2024", "2025"]
    assert m2["by_year"]["2025"]["trade_count"] == 1


def test_split_assignment_by_signal_date_not_exit_date() -> None:
    is_trade = _trade(
        net_pnl=10.0, r=0.2, signal_date="2024-06-30", exit_date="2024-07-10"
    )
    oos_trade = _trade(
        net_pnl=20.0, r=0.4, signal_date="2024-07-01", exit_date="2024-07-02"
    )
    split = split_metrics([is_trade, oos_trade], date(2024, 6, 30))
    assert split["all"]["sample_size"] == 2
    assert split["in_sample"]["sample_size"] == 1
    assert split["in_sample"]["total_net_pnl"] == 10.0
    assert split["out_of_sample"]["sample_size"] == 1
    assert split["out_of_sample"]["total_net_pnl"] == 20.0
    assert split["in_sample"]["label"] == "in_sample"
    assert split["in_sample"]["end_date"] == "2024-06-30"


def test_render_markdown_and_save_report_artifacts(tmp_path: Path) -> None:
    trades = [
        _trade(net_pnl=100.0, r=1.0, exit_date="2024-02-01", charges=5.0),
        _trade(
            net_pnl=-40.0,
            r=-0.4,
            signal_date="2024-02-15",
            exit_date="2024-02-02",
            charges=5.0,
        ),
    ]
    metrics = split_metrics(trades, date(2024, 1, 31), start_date=date(2023, 1, 1), end_date=date(2024, 12, 31))
    payload = {
        "mode": "swing",
        "generated_at": "2024-03-01T10:00:00+05:30",
        "start": "2023-01-01",
        "end": "2024-12-31",
        "split_date": "2024-01-31",
        "split_fraction": 0.7,
        "config_hash": "abc123",
        "universe": {"name": "nifty500", "loaded": 1, "requested": 1},
        "data_coverage": {"symbols_loaded": 1},
        "skipped": {"gap_below_trigger": 2},
        "results_calendar": {"provider": "UnknownEarningsCalendar", "symbols_known": 0, "coverage_pct": 0.0},
        "metrics": metrics,
        "sensitivity": {
            "enabled": True,
            "rows": [
                {"axis": "default", "value": None, "is_default": True, "trade_count": 2, "win_rate_pct": 50.0, "avg_r": 0.3, "profit_factor": 2.5, "max_drawdown_r": 1.4, "total_r": 0.6},
                {"axis": "stop_atr_buffer", "value": 0.5, "is_default": False, "trade_count": 2, "win_rate_pct": 50.0, "avg_r": 0.25, "profit_factor": 2.0, "max_drawdown_r": 1.5, "total_r": 0.5},
            ],
        },
        "warnings": [SURVIVORSHIP_WARNING],
        "caveats": ["Caveat one.", "Caveat two."],
        "metadata": {"elapsed_seconds": 1.2, "sample_size_all": 2},
        "disclaimer": "Personal use, not investment advice.",
    }
    md = render_markdown(payload)
    assert md.startswith("# SWING Backtest Report")
    assert SURVIVORSHIP_WARNING in md
    assert "| Trades (sample size) | 2 | 1 | 1 |" in md
    assert "| 2024 | 2 | 50.00 | 0.3000 | 60.00 | 2.5000 |" in md
    assert "stop_atr_buffer=0.5" in md
    assert "Caveat two." in md
    assert "Personal use, not investment advice." in md

    generated = datetime.fromisoformat("2024-03-01T10:00:00+05:30")
    json_path, md_path = save_report(payload, tmp_path, mode="swing", generated_at=generated)
    assert json_path.name == "backtest_swing_latest.json"
    assert md_path.name == "backtest_swing_latest.md"
    assert (tmp_path / "backtest_swing_20240301_100000.json").is_file()
    assert (tmp_path / "backtest_swing_20240301_100000.md").is_file()
    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["mode"] == "swing"
    assert loaded["metrics"]["all"]["sample_size"] == 2
    # JSON is strict (no NaN / custom date objects) and the payload is complete.
    assert loaded["warnings"] == [SURVIVORSHIP_WARNING]
