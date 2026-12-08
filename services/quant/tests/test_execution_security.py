"""Integration, accounting invariant, concurrency, provenance, and security tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import jwt
import pytest
from starlette.requests import Request
from fastapi.testclient import TestClient

from app.core.auth import get_client_ip
from app.core.config import Settings, get_settings
from app.db.repository import TradingRepository
from app.main import create_app
from app.quant.charges import apply_slippage
from app.schemas.common import OrderSide
from tests.conftest import FakeMarketDataService, UnavailableMarketDataService

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"


def test_client_ip_ignores_untrusted_forwarded_for_header() -> None:
    request = Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [(b"x-forwarded-for", b"203.0.113.10")],
            "client": ("192.0.2.15", 8000),
            "server": ("testserver", 80),
        }
    )

    assert get_client_ip(request) == "192.0.2.15"


def test_api_responses_include_security_headers(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"


def _create_portfolio(
    client: TestClient,
    *,
    user_id: str = USER_A,
    name: str = "QA Core Portfolio",
    initial_capital: str = "200000.00",
    charge_profile: str = "NSE_CNC",
) -> dict:
    resp = client.post(
        "/api/v1/portfolios",
        json={
            "name": name,
            "market": "NSE",
            "initial_capital": initial_capital,
            "charge_profile": charge_profile,
        },
        headers={"X-Dev-User-Id": user_id},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _assert_accounting_identity(
    client: TestClient,
    portfolio_id: str,
    *,
    user_id: str,
    initial_capital: Decimal,
    deposits: Decimal,
    withdrawals: Decimal,
) -> dict:
    resp = client.get(
        f"/api/v1/portfolios/{portfolio_id}/summary",
        headers={"X-Dev-User-Id": user_id},
    )
    assert resp.status_code == 200, resp.text
    ws = resp.json()

    cash_balance = Decimal(str(ws["summary"]["cash_balance"]))
    realized_net_pnl = Decimal(str(ws["summary"]["realized_pnl"]))

    open_cost = sum(
        (
            (
                Decimal(str(pos["quantity"])) * Decimal(str(pos["avg_entry_price"]))
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for pos in ws["positions"]
        ),
        Decimal("0.00"),
    )
    open_buy_fees = sum(
        (Decimal(str(pos["open_buy_fees"])) for pos in ws["positions"]),
        Decimal("0.00"),
    )

    lhs = (
        initial_capital
        + deposits
        - withdrawals
        + realized_net_pnl
        - open_cost
        - open_buy_fees
    )
    assert abs(lhs - cash_balance) <= Decimal("0.02"), (
        f"Accounting mismatch: lhs={lhs} vs cash_balance={cash_balance}"
    )
    return ws


class TestIdempotencyAndConcurrency:
    def test_sequential_and_concurrent_idempotency_debits_cash_once(
        self,
        test_app,
        client: TestClient,
    ) -> None:
        portfolio = _create_portfolio(client, initial_capital="100000.00")
        pid = portfolio["id"]
        headers = {"X-Dev-User-Id": USER_A}

        seq_payload = {
            "portfolio_id": pid,
            "symbol": "RELIANCE",
            "exchange": "NSE",
            "segment": "CNC",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": "10",
            "slippage_bps": "5.00",
            "idempotency_key": "seq-idem-key-0001",
        }

        r1 = client.post("/api/v1/orders", json=seq_payload, headers=headers)
        r2 = client.post("/api/v1/orders", json=seq_payload, headers=headers)
        assert r1.status_code == 200, r1.text
        assert r2.status_code == 200, r2.text
        assert r1.json() == r2.json()
        assert len(r1.json()["executions"]) == 1

        # Concurrent replay of a brand-new idempotency_key across 8 worker threads
        conc_payload = {
            "portfolio_id": pid,
            "symbol": "INFY",
            "exchange": "NSE",
            "segment": "CNC",
            "side": "BUY",
            "order_type": "MARKET",
            "quantity": "5",
            "slippage_bps": "5.00",
            "idempotency_key": "conc-idem-key-0002",
        }

        def _submit(_idx: int):
            with TestClient(test_app) as local_client:
                return local_client.post("/api/v1/orders", json=conc_payload, headers=headers)

        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(_submit, range(8)))

        assert all(resp.status_code == 200 for resp in responses)
        order_ids = {resp.json()["id"] for resp in responses}
        assert len(order_ids) == 1
        assert all(len(resp.json()["executions"]) == 1 for resp in responses)

        orders_resp = client.get(f"/api/v1/orders?portfolio_id={pid}", headers=headers)
        assert orders_resp.status_code == 200
        assert len(orders_resp.json()) == 2

        ledger_resp = client.get(f"/api/v1/portfolios/{pid}/funds", headers=headers)
        assert ledger_resp.status_code == 200
        debits = [row for row in ledger_resp.json() if row["entry_type"] == "TRADE_DEBIT"]
        assert len(debits) == 2

        _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=Decimal("100000.00"),
            deposits=Decimal("0.00"),
            withdrawals=Decimal("0.00"),
        )


class TestAccountingIdentityAndRestingOrders:
    def test_multi_leg_buy_scale_in_partial_fill_partial_sell_and_full_exit_identity(
        self,
        client: TestClient,
        fake_market_service: FakeMarketDataService,
    ) -> None:
        initial_cap = Decimal("200000.00")
        portfolio = _create_portfolio(client, initial_capital=str(initial_cap))
        pid = portfolio["id"]
        headers = {"X-Dev-User-Id": USER_A}

        dep_resp = client.post(
            f"/api/v1/portfolios/{pid}/funds",
            json={"entry_type": "DEPOSIT", "amount": "50000.00", "note": "Topup"},
            headers=headers,
        )
        assert dep_resp.status_code == 200
        wd_resp = client.post(
            f"/api/v1/portfolios/{pid}/funds",
            json={"entry_type": "WITHDRAW", "amount": "10000.00", "note": "Trim"},
            headers=headers,
        )
        assert wd_resp.status_code == 200
        deposits = Decimal("50000.00")
        withdrawals = Decimal("10000.00")

        # Leg 1: Initial BUY 10 RELIANCE @ 2500.00
        fake_market_service.set_price("RELIANCE", Decimal("2500.00"))
        b1 = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid,
                "symbol": "RELIANCE",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": "10",
                "planned_sl": "2400.00",
                "planned_target": "2750.00",
                "slippage_bps": "5.00",
                "idempotency_key": "leg-1-buy-reliance",
            },
            headers=headers,
        )
        assert b1.status_code == 200, b1.text
        assert b1.json()["status"] == "FILLED"
        _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=initial_cap,
            deposits=deposits,
            withdrawals=withdrawals,
        )

        # Leg 2: Scale-in BUY 10 RELIANCE @ 2600.00 with 50% partial fill (fills 5)
        fake_market_service.set_price("RELIANCE", Decimal("2600.00"))
        b2 = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid,
                "symbol": "RELIANCE",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": "10",
                "max_fill_pct": "50.00",
                "slippage_bps": "5.00",
                "idempotency_key": "leg-2-partial-buy-reliance",
            },
            headers=headers,
        )
        assert b2.status_code == 200, b2.text
        b2_data = b2.json()
        assert b2_data["status"] == "PARTIAL"
        assert Decimal(str(b2_data["filled_quantity"])) == Decimal("5.0000")

        ws = _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=initial_cap,
            deposits=deposits,
            withdrawals=withdrawals,
        )
        assert len(ws["positions"]) == 1
        pos = ws["positions"][0]
        assert Decimal(str(pos["quantity"])) == Decimal("15.0000")

        fill1, _ = apply_slippage(Decimal("2500.00"), OrderSide.BUY, Decimal("5.00"))
        fill2, _ = apply_slippage(Decimal("2600.00"), OrderSide.BUY, Decimal("5.00"))
        expected_avg = (
            (Decimal("10") * fill1 + Decimal("5") * fill2) / Decimal("15")
        ).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        assert Decimal(str(pos["avg_entry_price"])) == expected_avg

        # Cancel remaining unfilled portion of partial BUY order
        cancel_resp = client.post(
            f"/api/v1/orders/{b2_data['id']}/cancel",
            headers=headers,
        )
        assert cancel_resp.status_code == 200
        assert cancel_resp.json()["status"] == "CANCELLED"

        # Leg 3: Partial SELL 6 RELIANCE @ 2700.00
        fake_market_service.set_price("RELIANCE", Decimal("2700.00"))
        s1 = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid,
                "symbol": "RELIANCE",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "SELL",
                "order_type": "MARKET",
                "quantity": "6",
                "slippage_bps": "5.00",
                "idempotency_key": "leg-3-partial-sell-reliance",
            },
            headers=headers,
        )
        assert s1.status_code == 200, s1.text
        assert s1.json()["status"] == "FILLED"
        ws_after_partial_sell = _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=initial_cap,
            deposits=deposits,
            withdrawals=withdrawals,
        )
        assert Decimal(str(ws_after_partial_sell["positions"][0]["quantity"])) == Decimal("9.0000")

        # Leg 4: Full exit SELL remaining 9 RELIANCE @ 2650.00
        fake_market_service.set_price("RELIANCE", Decimal("2650.00"))
        s2 = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid,
                "symbol": "RELIANCE",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "SELL",
                "order_type": "MARKET",
                "quantity": "9",
                "slippage_bps": "5.00",
                "idempotency_key": "leg-4-full-exit-reliance",
            },
            headers=headers,
        )
        assert s2.status_code == 200, s2.text
        ws_final = _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=initial_cap,
            deposits=deposits,
            withdrawals=withdrawals,
        )
        assert ws_final["positions"] == []

    def test_resting_limit_order_remains_open_until_market_moves_and_triggers(
        self,
        client: TestClient,
        fake_market_service: FakeMarketDataService,
    ) -> None:
        portfolio = _create_portfolio(client, initial_capital="100000.00")
        pid = portfolio["id"]
        headers = {"X-Dev-User-Id": USER_A}

        fake_market_service.set_price("TCS", Decimal("3800.00"))
        place_resp = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid,
                "symbol": "TCS",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "5",
                "limit_price": "3700.00",
                "slippage_bps": "5.00",
                "idempotency_key": "resting-limit-tcs-0001",
            },
            headers=headers,
        )
        assert place_resp.status_code == 200, place_resp.text
        order = place_resp.json()
        assert order["status"] == "OPEN"
        assert Decimal(str(order["filled_quantity"])) == Decimal("0.0000")
        assert order["executions"] == []

        # Cash not yet debited while resting OPEN
        ws_open = _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=Decimal("100000.00"),
            deposits=Decimal("0.00"),
            withdrawals=Decimal("0.00"),
        )
        assert Decimal(str(ws_open["summary"]["cash_balance"])) == Decimal("100000.00")

        # Move TCS below limit price and evaluate resting orders
        fake_market_service.set_price("TCS", Decimal("3680.00"))
        proc_resp = client.post(
            f"/api/v1/orders/process-resting?portfolio_id={pid}",
            headers=headers,
        )
        assert proc_resp.status_code == 200, proc_resp.text
        updated = proc_resp.json()
        assert len(updated) == 1
        assert updated[0]["id"] == order["id"]
        assert updated[0]["status"] == "FILLED"
        assert Decimal(str(updated[0]["filled_quantity"])) == Decimal("5.0000")
        assert Decimal(str(updated[0]["executions"][0]["fill_price"])) <= Decimal("3700.00")

        ws_filled = _assert_accounting_identity(
            client,
            pid,
            user_id=USER_A,
            initial_capital=Decimal("100000.00"),
            deposits=Decimal("0.00"),
            withdrawals=Decimal("0.00"),
        )
        assert len(ws_filled["positions"]) == 1
        assert ws_filled["positions"][0]["symbol"] == "TCS"
        assert Decimal(str(ws_filled["summary"]["cash_balance"])) < Decimal("100000.00")


class TestSecurityAndMarketDataProvenance:
    def test_cross_user_isolation_and_spoofed_json_protection(
        self,
        client: TestClient,
    ) -> None:
        portfolio_a = _create_portfolio(
            client, user_id=USER_A, name="User A Private Book", initial_capital="100000.00"
        )
        pid_a = portfolio_a["id"]

        order_a_resp = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid_a,
                "symbol": "RELIANCE",
                "exchange": "NSE",
                "segment": "CNC",
                "side": "BUY",
                "order_type": "LIMIT",
                "quantity": "2",
                "limit_price": "2200.00",
                "thesis": "User A private trade thesis",
                "idempotency_key": "user-a-private-order-1",
            },
            headers={"X-Dev-User-Id": USER_A},
        )
        assert order_a_resp.status_code == 200
        order_a_id = order_a_resp.json()["id"]

        journal_a_resp = client.post(
            "/api/v1/journal",
            json={
                "portfolio_id": pid_a,
                "order_id": order_a_id,
                "symbol": "RELIANCE",
                "side": "BUY",
                "thesis": "Private setup details",
                "emotional_state": "CALM",
            },
            headers={"X-Dev-User-Id": USER_A},
        )
        assert journal_a_resp.status_code == 201
        journal_a_id = journal_a_resp.json()["id"]

        headers_b = {"X-Dev-User-Id": USER_B}
        assert client.get("/api/v1/portfolios", headers=headers_b).json() == []
        assert client.get("/api/v1/journal", headers=headers_b).json() == []
        assert client.get("/api/v1/strategies", headers=headers_b).json() == []

        assert client.get(f"/api/v1/portfolios/{pid_a}/summary", headers=headers_b).status_code == 404
        assert client.get(f"/api/v1/portfolios/{pid_a}/funds", headers=headers_b).status_code == 404
        assert client.get(f"/api/v1/orders?portfolio_id={pid_a}", headers=headers_b).status_code == 404
        assert client.get(f"/api/v1/analytics/{pid_a}", headers=headers_b).status_code == 404
        assert client.post(f"/api/v1/orders/{order_a_id}/cancel", headers=headers_b).status_code == 404
        assert client.patch(
            f"/api/v1/journal/{journal_a_id}",
            json={"exit_reflection": "Tamper attempt"},
            headers=headers_b,
        ).status_code == 404
        assert client.post(
            "/api/v1/journal",
            json={
                "portfolio_id": pid_a,
                "symbol": "RELIANCE",
                "side": "BUY",
                "thesis": "Injected note",
            },
            headers=headers_b,
        ).status_code == 404
        assert client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": pid_a,
                "symbol": "RELIANCE",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": "1",
                "idempotency_key": "user-b-hijack-attempt",
            },
            headers=headers_b,
        ).status_code == 404

        # Spoofed user_id and cash_balance in JSON body must be ignored by server
        spoof_portfolio = client.post(
            "/api/v1/portfolios",
            json={
                "name": "User B Book",
                "market": "NSE",
                "initial_capital": "50000.00",
                "user_id": USER_A,
                "cash_balance": "999999999.00",
            },
            headers=headers_b,
        )
        assert spoof_portfolio.status_code == 201
        spoof_data = spoof_portfolio.json()
        assert Decimal(str(spoof_data["cash_balance"])) == Decimal("50000.00")
        assert len(client.get("/api/v1/portfolios", headers={"X-Dev-User-Id": USER_A}).json()) == 1

        # Spoofed realized_net_pnl / total_charges on order JSON must be ignored
        spoof_order = client.post(
            "/api/v1/orders",
            json={
                "portfolio_id": spoof_data["id"],
                "symbol": "RELIANCE",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": "2",
                "idempotency_key": "user-b-spoof-order-1",
                "user_id": USER_A,
                "realized_net_pnl": "888888.00",
                "total_charges": "0.00",
            },
            headers=headers_b,
        )
        assert spoof_order.status_code == 200
        exec_item = spoof_order.json()["executions"][0]
        assert Decimal(str(exec_item["realized_net_pnl"])) == Decimal("0.00")
        assert Decimal(str(exec_item["total_charges"])) > Decimal("0.00")

    def test_production_config_fails_closed_and_jwt_is_enforced(
        self,
        monkeypatch: pytest.MonkeyPatch,
        sqlite_repo: TradingRepository,
        fake_market_service: FakeMarketDataService,
        tmp_path,
    ) -> None:
        # 1. Production repository creation without DATABASE_URL fails closed
        prod_empty = Settings(
            app_env="production",
            database_url="",
            supabase_jwt_secret="",
            allow_local_dev_store=True,
            _env_file=None,
        )
        with pytest.raises(RuntimeError, match="DATABASE_URL"):
            TradingRepository.from_settings(prod_empty)

        # 2. get_settings() fails closed in production if DATABASE_URL or SUPABASE_JWT_SECRET missing
        try:
            get_settings.cache_clear()
            monkeypatch.setenv("APP_ENV", "production")
            monkeypatch.setenv("DATABASE_URL", "")
            monkeypatch.setenv("SUPABASE_JWT_SECRET", "")
            with pytest.raises(RuntimeError, match="DATABASE_URL"):
                get_settings()

            get_settings.cache_clear()
            monkeypatch.setenv("DATABASE_URL", "postgresql://postgres:pw@localhost:5432/quant")
            monkeypatch.setenv("SUPABASE_JWT_SECRET", "")
            with pytest.raises(RuntimeError, match="SUPABASE_JWT_SECRET"):
                get_settings()
        finally:
            get_settings.cache_clear()

        # 3. When SUPABASE_JWT_SECRET is set, missing Bearer or X-Dev-User-Id returns 401
        jwt_secret = "unit-test-supabase-jwt-secret-32-bytes-long!"
        jwt_settings = Settings(
            app_env="development",
            database_url="",
            supabase_jwt_secret=jwt_secret,
            allow_local_dev_store=True,
            local_sqlite_path=str(tmp_path / "jwt_test.db"),
            _env_file=None,
        )
        jwt_app = create_app(
            settings=jwt_settings,
            repo=sqlite_repo,
            market_service=fake_market_service,
        )
        with TestClient(jwt_app) as jwt_client:
            # Missing Authorization header (even with X-Dev-User-Id) must return 401
            no_auth = jwt_client.get(
                "/api/v1/portfolios",
                headers={"X-Dev-User-Id": USER_A},
            )
            assert no_auth.status_code == 401

            bad_token = jwt_client.get(
                "/api/v1/portfolios",
                headers={"Authorization": "Bearer not-a-valid-jwt"},
            )
            assert bad_token.status_code == 401

            wrong_aud = jwt.encode(
                {
                    "sub": USER_A,
                    "aud": "anon",
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
                },
                jwt_secret,
                algorithm="HS256",
            )
            assert (
                jwt_client.get(
                    "/api/v1/portfolios",
                    headers={"Authorization": f"Bearer {wrong_aud}"},
                ).status_code
                == 401
            )

            valid_token_a = jwt.encode(
                {
                    "sub": USER_A,
                    "aud": "authenticated",
                    "email": "trader-a@example.in",
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
                },
                jwt_secret,
                algorithm="HS256",
            )
            valid_token_b = jwt.encode(
                {
                    "sub": USER_B,
                    "aud": "authenticated",
                    "email": "trader-b@example.in",
                    "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
                },
                jwt_secret,
                algorithm="HS256",
            )

            created_a = jwt_client.post(
                "/api/v1/portfolios",
                json={"name": "JWT Book A", "initial_capital": "100000.00"},
                headers={"Authorization": f"Bearer {valid_token_a}"},
            )
            assert created_a.status_code == 201
            pid_jwt_a = created_a.json()["id"]

            assert (
                jwt_client.get(
                    f"/api/v1/portfolios/{pid_jwt_a}/summary",
                    headers={"Authorization": f"Bearer {valid_token_b}"},
                ).status_code
                == 404
            )

    def test_upstream_market_data_outage_returns_503_and_never_fabricates_prices(
        self,
        dev_settings: Settings,
        sqlite_repo: TradingRepository,
    ) -> None:
        failing_market = UnavailableMarketDataService(settings=dev_settings)
        app = create_app(
            settings=dev_settings,
            repo=sqlite_repo,
            market_service=failing_market,
        )
        headers = {"X-Dev-User-Id": USER_A}

        with TestClient(app) as fail_client:
            portfolio = _create_portfolio(fail_client, user_id=USER_A, initial_capital="100000.00")
            pid = portfolio["id"]

            quote_resp = fail_client.get("/api/v1/market/quote/RELIANCE", headers=headers)
            assert quote_resp.status_code == 503
            assert quote_resp.json()["code"] == "MARKET_DATA_UNAVAILABLE"

            candles_resp = fail_client.get(
                "/api/v1/market/candles/RELIANCE?timeframe=1d&bars=60",
                headers=headers,
            )
            assert candles_resp.status_code == 503
            assert candles_resp.json()["code"] == "MARKET_DATA_UNAVAILABLE"

            order_resp = fail_client.post(
                "/api/v1/orders",
                json={
                    "portfolio_id": pid,
                    "symbol": "RELIANCE",
                    "exchange": "NSE",
                    "segment": "CNC",
                    "side": "BUY",
                    "order_type": "MARKET",
                    "quantity": "10",
                    "idempotency_key": "outage-order-must-fail-503",
                },
                headers=headers,
            )
            assert order_resp.status_code == 503
            assert order_resp.json()["code"] == "MARKET_DATA_UNAVAILABLE"

            backtest_resp = fail_client.post(
                "/api/v1/backtests/run",
                json={
                    "run_name": "Outage Backtest",
                    "strategy_template": "EMA_CROSS",
                    "symbols": ["RELIANCE"],
                    "start_date": "2024-01-01",
                    "end_date": "2024-06-30",
                },
                headers=headers,
            )
            assert backtest_resp.status_code == 503
            assert backtest_resp.json()["code"] == "MARKET_DATA_UNAVAILABLE"

            # Verify zero partial state was mutated on outage
            assert fail_client.get(f"/api/v1/orders?portfolio_id={pid}", headers=headers).json() == []
            raw_portfolio = sqlite_repo.get_portfolio(USER_A, pid)
            assert raw_portfolio["cash_balance"] == Decimal("100000.00")
