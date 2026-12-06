"""Tests for dedicated multi-user local accounts and per-user saved workspace settings."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.repository import TradingRepository
from app.main import create_app
from tests.conftest import FakeMarketDataService


class TestDedicatedAccountsAndSavedSettings:
    def test_multi_user_registration_login_and_isolated_saved_preferences(
        self,
        test_app,
        client: TestClient,
        sqlite_repo: TradingRepository,
    ) -> None:
        # 1. User 1 registers a dedicated account
        r1 = client.post(
            "/api/v1/auth/register",
            json={
                "username": "rahul_quant",
                "display_name": "Rahul Sharma",
                "email": "rahul@example.in",
                "password": "StrongPassword#1",
                "initial_capital": "150000.00",
                "preferred_market": "NSE",
                "charge_profile": "NSE_CNC",
            },
        )
        assert r1.status_code == 201, r1.text
        d1 = r1.json()
        token1 = d1["access_token"]
        u1 = d1["user"]
        assert u1["username"] == "rahul_quant"
        assert u1["display_name"] == "Rahul Sharma"
        assert u1["preferences"]["default_portfolio_id"] is not None

        # Duplicate username (case-insensitive) must fail with 409 Conflict
        dup = client.post(
            "/api/v1/auth/register",
            json={
                "username": "RAHUL_QUANT",
                "display_name": "Duplicate",
                "password": "AnotherPassword#2",
            },
        )
        assert dup.status_code == 409

        # 2. User 2 registers a separate dedicated account
        r2 = client.post(
            "/api/v1/auth/register",
            json={
                "username": "priya_trader",
                "display_name": "Priya Nair",
                "password": "PriyaPassword#2",
                "initial_capital": "250000.00",
                "preferred_market": "BOTH",
                "charge_profile": "NSE_MIS",
            },
        )
        assert r2.status_code == 201, r2.text
        d2 = r2.json()
        token2 = d2["access_token"]
        u2 = d2["user"]
        assert u2["user_id"] != u1["user_id"]

        h1 = {"Authorization": f"Bearer {token1}"}
        h2 = {"Authorization": f"Bearer {token2}"}

        # Each user automatically owns only their own starter portfolio
        p1_list = client.get("/api/v1/portfolios", headers=h1).json()
        p2_list = client.get("/api/v1/portfolios", headers=h2).json()
        assert len(p1_list) == 1
        assert len(p2_list) == 1
        assert p1_list[0]["id"] != p2_list[0]["id"]
        assert (
            client.get(
                f"/api/v1/portfolios/{p1_list[0]['id']}/summary", headers=h2
            ).status_code
            == 404
        )

        # 3. User 1 customizes theme, nav_layout, dragged tabs, pinned stocks & desk panels
        custom_prefs = {
            "theme": "light",
            "nav_layout": "top_tabs",
            "compact_density": "comfortable",
            "beginner_explain_mode": False,
            "preferred_market": "NSE",
            "tab_order": [
                "desk",
                "overview",
                "backtest",
                "journal",
                "scanner",
                "analytics",
                "settings",
            ],
            # Attempting to hide 'settings' or invalid IDs must be safely ignored
            "hidden_tabs": ["scanner", "settings", "nonexistent_tab"],
            "pinned_symbol_tabs": ["infy", "RELIANCE", "INFY", "sbin"],
            "desk_panel_order": ["order_ticket", "chart", "watchlist"],
            "overview_panel_order": [
                "positions",
                "kpis",
                "equity_curve",
                "orders",
                "journal",
            ],
            "default_charge_profile": "NSE_MIS",
            "default_slippage_bps": "7.50",
            "default_timeframe": "15m",
            "default_portfolio_id": p1_list[0]["id"],
        }
        patch1 = client.patch(
            "/api/v1/profile/settings",
            json={
                "display_name": "Rahul Pro",
                "preferences": custom_prefs,
            },
            headers=h1,
        )
        assert patch1.status_code == 200, patch1.text
        saved1 = patch1.json()
        assert saved1["display_name"] == "Rahul Pro"
        assert saved1["preferences"]["theme"] == "light"
        assert saved1["preferences"]["nav_layout"] == "top_tabs"
        assert saved1["preferences"]["tab_order"][0] == "desk"
        assert "settings" not in saved1["preferences"]["hidden_tabs"]
        assert "scanner" in saved1["preferences"]["hidden_tabs"]
        assert saved1["preferences"]["pinned_symbol_tabs"] == [
            "INFY",
            "RELIANCE",
            "SBIN",
        ]
        assert saved1["preferences"]["desk_panel_order"] == [
            "order_ticket",
            "chart",
            "watchlist",
        ]

        # 4. Re-login verifies preferences persist cleanly on User 1 and stay isolated from User 2
        bad_login = client.post(
            "/api/v1/auth/login",
            json={"identifier": "rahul_quant", "password": "WrongPassword!"},
        )
        assert bad_login.status_code == 401

        relogin = client.post(
            "/api/v1/auth/login",
            json={"identifier": "rahul@example.in", "password": "StrongPassword#1"},
        )
        assert relogin.status_code == 200
        re_user1 = relogin.json()["user"]
        assert re_user1["display_name"] == "Rahul Pro"
        assert re_user1["preferences"]["theme"] == "light"
        assert re_user1["preferences"]["tab_order"][0] == "desk"

        # User 2 retains their own independent preferences
        u2_settings = client.get("/api/v1/profile/settings", headers=h2).json()
        assert u2_settings["preferences"]["theme"] == "dark"
        assert u2_settings["preferences"]["tab_order"][0] == "overview"
        assert u2_settings["preferences"]["default_charge_profile"] == "NSE_MIS"

        # 5. Account directory exposes safe public summaries without password hashes or emails
        directory = client.get("/api/v1/auth/accounts").json()
        assert len(directory) == 2
        for entry in directory:
            assert "password_hash" not in entry
            assert "email" not in entry

    def test_local_registration_disabled_when_supabase_jwt_configured(
        self,
        sqlite_repo: TradingRepository,
        fake_market_service: FakeMarketDataService,
        tmp_path,
    ) -> None:
        jwt_settings = Settings(
            app_env="development",
            database_url="",
            supabase_jwt_secret="super-secret-supabase-jwt-key-32-chars",
            allow_local_dev_store=True,
            local_sqlite_path=str(tmp_path / "cloud_mode.db"),
            _env_file=None,
        )
        app = create_app(
            settings=jwt_settings,
            repo=sqlite_repo,
            market_service=fake_market_service,
        )
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/auth/register",
                json={
                    "username": "blocked_user",
                    "display_name": "Blocked User",
                    "password": "Password123",
                },
            )
            assert resp.status_code == 403
