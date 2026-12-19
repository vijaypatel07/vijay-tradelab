from __future__ import annotations

import pytest

from app.core.config import Settings
from app.market_data.providers import AngelOneSmartAPIProvider, MarketDataUnavailableError
from app.market_data.service import MarketDataService
from app.schemas.common import Exchange


def test_default_market_data_service_registers_only_angel_one() -> None:
    service = MarketDataService(settings=Settings(_env_file=None))

    assert [item.provider_id for item in service.get_provider_statuses()] == [
        "ANGEL_SMARTAPI"
    ]


def test_quote_failure_does_not_fall_back_to_another_provider(monkeypatch) -> None:
    called = []

    def fail_quote(self, symbol, exchange=Exchange.NSE):
        called.append(self.provider_id)
        raise MarketDataUnavailableError("Angel One unavailable.")

    monkeypatch.setattr(AngelOneSmartAPIProvider, "get_quote", fail_quote)
    service = MarketDataService(
        settings=Settings(
            angel_api_key="test-key",
            angel_client_code="test-client",
            angel_pin="test-pin",
            angel_totp_secret="test-totp",
            _env_file=None,
        )
    )

    with pytest.raises(MarketDataUnavailableError, match="Unable to fetch quote"):
        service.get_quote("RELIANCE", Exchange.NSE)

    assert called == ["ANGEL_SMARTAPI"]
