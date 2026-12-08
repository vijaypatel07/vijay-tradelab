"""Integration tests for STOP_LIMIT, positional tracking, history, reset, watchlists, and extended endpoints."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient

from tests.conftest import FakeMarketDataService

USER_POS = "33333333-3333-4333-8333-333333333333"
HEADERS = {"X-Dev-User-Id": USER_POS}


def _create_portfolio(client: TestClient, initial_capital: str = "500000.00") -> dict:
    resp = client.post(
        "/api/v1/portfolios",
        json={
            "name": "Positional Core Book",
            "market": "NSE",
            "initial_capital": initial_capital,
            "charge_profile": "NSE_CNC",
        },
        headers=HEADERS,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_stop_limit_order_validation_and_execution_flow(
    client: TestClient,
    fake_market_service: FakeMarketDataService,
) -> None:
    portfolio = _create_portfolio(client)
    pid = portfolio["id"]
    fake_market_service.set_price("RELIANCE", Decimal("2500.00"))

    # Missing limit_price on STOP_LIMIT must fail validation cleanly
    bad_resp = client.post(
        "/api/v1/orders",
        json={
            "portfolio_id": pid,
            "symbol": "RELIANCE",
            "side": "BUY",
            "order_type": "STOP_LIMIT",
            "quantity": "10",
            "stop_price": "2550.00",
            "idempotency_key": "stop-limit-missing-limit-01",
        },
        headers=HEADERS,
    )
    assert bad_resp.status_code == 422 or bad_resp.status_code == 400

    # Place BUY STOP_LIMIT (stop=2550, limit=2575) when CMP=2500 -> stays OPEN
    open_resp = client.post(
        "/api/v1/orders",
        json={
            "portfolio_id": pid,
            "symbol": "RELIANCE",
            "side": "BUY",
            "order_type": "STOP_LIMIT",
            "quantity": "10",
            "stop_price": "2550.00",
            "limit_price": "2575.00",
            "intended_holding_months": 6,
            "thesis": "Breakout above 2550 multi-month resistance",
            "idempotency_key": "stop-limit-buy-01",
        },
        headers=HEADERS,
    )
    assert open_resp.status_code == 200, open_resp.text
    order = open_resp.json()
    assert order["status"] == "OPEN"
    assert order["order_type"] == "STOP_LIMIT"
    assert order["intended_holding_months"] == 6

    # Price spikes past limit (2600 > 2575) -> must NOT fill above limit!
    fake_market_service.set_price("RELIANCE", Decimal("2600.00"))
    proc_above = client.post(
        "/api/v1/orders/process-resting",
        json={"portfolio_id": pid},
        headers=HEADERS,
    )
    assert proc_above.status_code == 200
    assert proc_above.json() == []

    # Price pulls back inside trigger & limit zone (2560 <= 2575 and >= 2550) -> FILLS!
    fake_market_service.set_price("RELIANCE", Decimal("2560.00"))
    proc_fill = client.post(
        "/api/v1/orders/process-resting",
        json={"portfolio_id": pid},
        headers=HEADERS,
    )
    assert proc_fill.status_code == 200
    filled_list = proc_fill.json()
    assert len(filled_list) == 1
    assert filled_list[0]["status"] == "FILLED"
    assert Decimal(filled_list[0]["filled_quantity"]) == Decimal("10.0000")


def test_positional_tracking_trade_history_and_non_destructive_reset(
    client: TestClient,
    fake_market_service: FakeMarketDataService,
) -> None:
    portfolio = _create_portfolio(client, initial_capital="200000.00")
    pid = portfolio["id"]
    fake_market_service.set_price("TCS", Decimal("3800.00"))

    # Create strategy
    strat = client.post(
        "/api/v1/strategies",
        json={
            "name": "Quarterly Compounder",
            "category": "POSITIONAL",
            "target_rr": "3.00",
            "default_timeframe": "1wk",
            "rules_markdown": "Weekly breakout with trailing EMA50.",
        },
        headers=HEADERS,
    ).json()

    # Enter positional BUY with 9m holding preference and structured notes
    buy_resp = client.post(
        "/api/v1/orders",
        json={
            "portfolio_id": pid,
            "symbol": "TCS",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": "10",
            "strategy_id": strat["id"],
            "planned_sl": "3500.00",
            "planned_target": "4600.00",
            "intended_holding_months": 9,
            "thesis": "IT deal pipeline recovery over 9 months",
            "entry_reason": "Weekly base breakout above 3750",
            "risk_factors": "US BFSI slowdown",
            "market_conditions": "Nifty IT leading recovery",
            "conviction": 4,
            "idempotency_key": "pos-buy-tcs-01",
        },
        headers=HEADERS,
    )
    assert buy_resp.status_code == 200, buy_resp.text

    # Verify workspace position contains positional fields
    ws = client.get(f"/api/v1/portfolios/{pid}/summary", headers=HEADERS).json()
    assert len(ws["positions"]) == 1
    pos = ws["positions"][0]
    assert pos["intended_holding_months"] == 9
    assert pos["investment_thesis"] == "IT deal pipeline recovery over 9 months"
    assert pos["strategy_name"] == "Quarterly Compounder"
    assert pos["company_name"] != ""
    assert pos["days_held"] == 0

    # Verify journal auto-entry stored structured reasons
    journal_items = client.get(
        f"/api/v1/journal?portfolio_id={pid}&symbol=TCS", headers=HEADERS
    ).json()
    assert len(journal_items) == 1
    assert journal_items[0]["intended_holding_months"] == 9
    assert journal_items[0]["entry_reason"] == "Weekly base breakout above 3750"
    assert journal_items[0]["risk_factors"] == "US BFSI slowdown"

    # Partial SELL at higher price to lock realized profit
    fake_market_service.set_price("TCS", Decimal("4100.00"))
    sell_resp = client.post(
        "/api/v1/orders",
        json={
            "portfolio_id": pid,
            "symbol": "TCS",
            "side": "SELL",
            "order_type": "MARKET",
            "quantity": "4",
            "exit_reason": "Partial profit booking near resistance",
            "idempotency_key": "pos-sell-tcs-01",
        },
        headers=HEADERS,
    )
    assert sell_resp.status_code == 200, sell_resp.text

    # Check permanent Trade History endpoint & monthly/yearly aggregations
    hist_resp = client.get(
        f"/api/v1/trades?portfolio_id={pid}&sort_by=realized_net_pnl&sort_dir=desc",
        headers=HEADERS,
    )
    assert hist_resp.status_code == 200, hist_resp.text
    hist = hist_resp.json()
    assert hist["total_count"] == 2
    assert hist["closed_trades_count"] == 1
    assert hist["winning_trades_count"] == 1
    assert Decimal(hist["win_rate_pct"]) == Decimal("100.00")
    assert Decimal(hist["total_gain_inr"]) > Decimal("0.00")
    assert Decimal(hist["overall_return_pct"]) > Decimal("0.00")
    buy_row = next(t for t in hist["trades"] if t["side"] == "BUY")
    sell_row = next(t for t in hist["trades"] if t["side"] == "SELL")
    assert Decimal(sell_row["entry_price"]) == Decimal(buy_row["execution_price"])
    assert Decimal(sell_row["entry_price"]) >= Decimal("3800.0000")
    assert Decimal(sell_row["exit_price"]) == Decimal(sell_row["execution_price"])
    assert Decimal(sell_row["exit_price"]) > Decimal("4000.0000")
    assert Decimal(sell_row["pnl_pct"]) > Decimal("0.00")
    assert sell_row["holding_days"] == 0
    assert sell_row["holding_period_label"] != ""
    assert len(hist["monthly_summaries"]) == 1
    assert len(hist["yearly_summaries"]) == 1
    assert hist["yearly_summaries"][0]["sell_trades"] == 1
    assert hist["yearly_summaries"][0]["winning_exits"] == 1

    sym_hist = client.get(
        f"/api/v1/trades/symbol/TCS?portfolio_id={pid}",
        headers=HEADERS,
    )
    assert sym_hist.status_code == 200
    assert sym_hist.json()["total_count"] == 2

    # Check analytics stock & day-of-week attribution
    analytics_resp = client.get(
        f"/api/v1/analytics/{pid}", headers=HEADERS
    )
    assert analytics_resp.status_code == 200, analytics_resp.text
    analytics = analytics_resp.json()
    assert len(analytics["stock_attribution"]) == 1
    assert analytics["stock_attribution"][0]["symbol"] == "TCS"
    assert len(analytics["day_of_week_attribution"]) == 5

    # Reject reset without typed RESET confirmation
    bad_reset = client.post(
        f"/api/v1/portfolios/{pid}/reset",
        json={"confirm_text": "nope", "clear_open_positions": True},
        headers=HEADERS,
    )
    assert bad_reset.status_code in (400, 422)

    # Confirm RESET: clears open positions, restores custom capital, preserves trade history & journal!
    reset_resp = client.post(
        f"/api/v1/portfolios/{pid}/reset",
        json={
            "confirm_text": "RESET",
            "new_initial_capital": "500000.00",
            "clear_open_positions": True,
        },
        headers=HEADERS,
    )
    assert reset_resp.status_code == 200, reset_resp.text
    reset_data = reset_resp.json()
    assert reset_data["archived_positions"] == 1
    assert reset_data["preserved_trade_count"] == 2
    assert Decimal(reset_data["portfolio"]["cash_balance"]) == Decimal("500000.00")

    # Permanent history and journal remain completely intact!
    hist_after = client.get(f"/api/v1/trades?portfolio_id={pid}", headers=HEADERS).json()
    assert hist_after["total_count"] == 2
    journal_after = client.get(f"/api/v1/journal?portfolio_id={pid}", headers=HEADERS).json()
    assert len(journal_after) == 2

    # Account export returns full backup
    export_resp = client.get("/api/v1/account/export", headers=HEADERS)
    assert export_resp.status_code == 200
    export_data = export_resp.json()
    assert len(export_data["portfolios"]) == 1
    assert len(export_data["portfolios"][0]["trade_history"]) == 2


def test_market_overview_watchlists_and_extended_backtest_routes(
    client: TestClient,
) -> None:
    status_resp = client.get("/api/v1/market/status", headers=HEADERS)
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] in ("OPEN", "PRE_OPEN", "POST_CLOSE", "CLOSED")

    overview_resp = client.get("/api/v1/market/overview", headers=HEADERS)
    assert overview_resp.status_code == 200
    ov = overview_resp.json()
    assert len(ov["indices"]) == 5

    quotes_resp = client.get("/api/v1/market/quotes?symbols=RELIANCE,TCS", headers=HEADERS)
    assert quotes_resp.status_code == 200
    assert len(quotes_resp.json()) == 2

    depth_resp = client.get("/api/v1/market/depth/RELIANCE", headers=HEADERS)
    assert depth_resp.status_code == 200
    assert len(depth_resp.json()["bids"]) == 5
    assert len(depth_resp.json()["asks"]) == 5

    assert (
        client.get("/api/v1/derivatives/option-chain/RELIANCE", headers=HEADERS).status_code
        == 404
    )
    assert (
        client.post("/api/v1/derivatives/payoff", json={}, headers=HEADERS).status_code
        == 404
    )

    telemetry_resp = client.get("/api/v1/system/telemetry", headers=HEADERS)
    assert telemetry_resp.status_code == 200
    assert telemetry_resp.json()["db_healthy"] is True

    search_resp = client.get("/api/v1/market/search?q=NIFTY", headers=HEADERS)
    assert search_resp.status_code == 200
    assert any(item["symbol"] == "^NSEI" for item in search_resp.json())

    # Extended indicators on weekly/monthly candles
    candles = client.get(
        "/api/v1/market/candles/RELIANCE?timeframe=1wk&bars=60", headers=HEADERS
    ).json()
    assert candles["market_status"] in ("OPEN", "PRE_OPEN", "POST_CLOSE", "CLOSED")
    assert len(candles["indicators"]) == len(candles["bars"])
    assert "bb_upper" in candles["indicators"][-1]
    assert "sma200" in candles["indicators"][-1]

    # Watchlist rename & reorder with live quotes
    wl = client.post(
        "/api/v1/watchlists", json={"name": "Swing Ideas"}, headers=HEADERS
    ).json()
    wid = wl["id"]
    client.post(
        f"/api/v1/watchlists/{wid}/items",
        json={"symbol": "INFY", "exchange": "NSE", "notes": "Long term"},
        headers=HEADERS,
    )
    client.post(
        f"/api/v1/watchlists/{wid}/items",
        json={"symbol": "TCS", "exchange": "NSE", "notes": "IT bellwether"},
        headers=HEADERS,
    )
    renamed = client.patch(
        f"/api/v1/watchlists/{wid}",
        json={"name": "Positional Focus"},
        headers=HEADERS,
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Positional Focus"

    reordered = client.put(
        f"/api/v1/watchlists/{wid}/reorder",
        json={"symbols": ["TCS", "INFY"]},
        headers=HEADERS,
    )
    assert reordered.status_code == 200
    assert [it["symbol"] for it in reordered.json()["items"]] == ["TCS", "INFY"]

    enriched_wls = client.get(
        "/api/v1/watchlists?include_quotes=true", headers=HEADERS
    ).json()
    target_wl = next(w for w in enriched_wls if w["id"] == wid)
    assert target_wl["items"][0]["last_price"] is not None

    # New backtest templates SMA_CROSS and BOLLINGER_MEAN_REVERSION
    for tpl in ("SMA_CROSS", "BOLLINGER_MEAN_REVERSION"):
        bt_resp = client.post(
            "/api/v1/backtests/run",
            json={
                "run_name": f"Test {tpl}",
                "strategy_template": tpl,
                "symbols": ["RELIANCE"],
                "timeframe": "1d",
                "start_date": "2025-01-01",
                "end_date": "2025-05-30",
            },
            headers=HEADERS,
        )
        assert bt_resp.status_code == 200, bt_resp.text
