"""Pytest configuration and isolated offline fixtures for NSE QuantLab.

NOTE:
- `FakeMarketDataService` and `UnavailableMarketDataService` exist strictly for
  deterministic offline automated testing so tests never depend on external network
  calls or fabricate quotes in production runtime code.
"""

from __future__ import annotations

import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Optional

import pytest
from fastapi.testclient import TestClient

QUANT_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(QUANT_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(QUANT_SERVICE_ROOT))

from app.core.config import Settings, get_settings  # noqa: E402
from app.db.repository import TradingRepository  # noqa: E402
from app.main import create_app  # noqa: E402
from app.market_data.catalog import (  # noqa: E402
    normalize_symbol,
    resolve_exchange,
)
from app.market_data.providers import (  # noqa: E402
    BaseMarketDataProvider,
    IST,
    MarketDataUnavailableError,
    validate_timeframe,
)
from app.market_data.service import MarketDataService  # noqa: E402
from app.schemas.common import Exchange, FreshnessTier  # noqa: E402
from app.schemas.market import CandleBar, QuoteSnapshot  # noqa: E402

TWO_DP = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def build_deterministic_daily_bars(
    *,
    num_bars: int = 120,
    base_price: Decimal = Decimal("2400.00"),
    start_day: date = date(2025, 1, 1),
    step_delta: Decimal = Decimal("3.50"),
) -> list[CandleBar]:
    """Generate a deterministic daily OHLCV series aligned to 15:30 IST."""
    bars: list[CandleBar] = []
    curr_date = start_day
    prev_close = base_price

    for idx in range(num_bars):
        while curr_date.weekday() >= 5:
            curr_date += timedelta(days=1)

        # Gentle cyclical wave superimposed on steady drift so indicators fire deterministically.
        cycle = Decimal(str(((idx % 14) - 6) * 2))
        open_p = _q2(max(Decimal("10.00"), prev_close + Decimal("1.00")))
        close_p = _q2(max(Decimal("10.00"), open_p + step_delta + cycle))
        high_p = _q2(max(open_p, close_p) + Decimal("12.00"))
        low_p = _q2(max(Decimal("5.00"), min(open_p, close_p) - Decimal("10.00")))
        volume = 1_000_000 + (idx % 10) * 150_000

        bars.append(
            CandleBar(
                ts=datetime.combine(curr_date, time(15, 30), tzinfo=IST),
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                volume=volume,
            )
        )
        prev_close = close_p
        curr_date += timedelta(days=1)

    return bars


class _TestFixtureProvider(BaseMarketDataProvider):
    """Deterministic in-memory provider used strictly inside automated pytest runs."""

    provider_id = "TEST_FIXTURE"
    label = "Offline Test Fixture Feed"
    freshness_tier = FreshnessTier.DELAYED
    cost_label = "₹0 (Test Fixture)"

    _DEFAULT_PRICES: dict[str, Decimal] = {
        "RELIANCE": Decimal("2500.00"),
        "TCS": Decimal("3800.00"),
        "INFY": Decimal("1600.00"),
        "HDFCBANK": Decimal("1700.00"),
        "ICICIBANK": Decimal("1250.00"),
        "SBIN": Decimal("800.00"),
        "ITC": Decimal("450.00"),
    }

    def __init__(self) -> None:
        self._prices: dict[str, Decimal] = dict(self._DEFAULT_PRICES)
        self._prev_closes: dict[str, Decimal] = {
            sym: _q2(price * Decimal("0.99"))
            for sym, price in self._DEFAULT_PRICES.items()
        }
        self._custom_bars: dict[str, list[CandleBar]] = {}

    def is_configured(self) -> bool:
        return True

    def status_notes(self) -> str:
        return "Test-only deterministic market fixture."

    def set_price(self, symbol: str, price: Decimal, prev_close: Optional[Decimal] = None) -> None:
        clean_sym, _, _ = normalize_symbol(symbol)
        self._prices[clean_sym] = _q2(Decimal(str(price)))
        if prev_close is not None:
            self._prev_closes[clean_sym] = _q2(Decimal(str(prev_close)))
        elif clean_sym not in self._prev_closes:
            self._prev_closes[clean_sym] = _q2(self._prices[clean_sym] * Decimal("0.99"))

    def set_bars(self, symbol: str, bars: list[CandleBar]) -> None:
        clean_sym, _, _ = normalize_symbol(symbol)
        self._custom_bars[clean_sym] = list(bars)

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        clean_sym, _, company_name = normalize_symbol(symbol, exchange)
        effective_exchange = resolve_exchange(symbol, exchange)
        last_price = self._prices.get(clean_sym, Decimal("1000.00"))
        prev_close = self._prev_closes.get(clean_sym, _q2(last_price * Decimal("0.99")))
        day_open = _q2((last_price + prev_close) / Decimal("2"))
        day_high = _q2(max(last_price, day_open) * Decimal("1.01"))
        day_low = _q2(min(last_price, day_open) * Decimal("0.99"))

        return self._build_quote(
            clean_symbol=clean_sym,
            effective_exchange=effective_exchange,
            company_name=company_name,
            last_price=last_price,
            prev_close=prev_close,
            day_open=day_open,
            day_high=day_high,
            day_low=day_low,
            volume=1_250_000,
            quote_ts=datetime(2025, 6, 20, 15, 30, tzinfo=IST),
        )

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        _ = validate_timeframe(timeframe)
        clean_sym, _, _ = normalize_symbol(symbol, exchange)

        if clean_sym in self._custom_bars:
            bars = list(self._custom_bars[clean_sym])
        else:
            base = self._prices.get(clean_sym, Decimal("1000.00"))
            bars = build_deterministic_daily_bars(
                num_bars=max(140, limit or 120),
                base_price=_q2(base * Decimal("0.85")),
                start_day=start_date or date(2025, 1, 1),
            )

        filtered = [
            bar
            for bar in bars
            if (start_date is None or bar.ts.date() >= start_date)
            and (end_date is None or bar.ts.date() <= end_date)
        ]
        if limit is not None and limit > 0 and len(filtered) > limit:
            filtered = filtered[-limit:]
        return filtered


class FakeMarketDataService(MarketDataService):
    """Test-only MarketDataService backed by deterministic offline NSE fixtures."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.provider = _TestFixtureProvider()
        super().__init__(
            settings=settings,
            providers=[self.provider],
            bar_cache_store=None,
            quote_ttl_seconds=0.0,
            intraday_ttl_seconds=0.0,
            daily_ttl_seconds=0.0,
        )

    def set_price(
        self,
        symbol: str,
        price: Decimal,
        prev_close: Optional[Decimal] = None,
    ) -> None:
        """Update quote fixture price and clear TTL cache immediately."""
        self.provider.set_price(symbol, price, prev_close=prev_close)
        self.clear_cache()

    def set_bars(self, symbol: str, bars: list[CandleBar]) -> None:
        """Override historical bar series for a symbol and clear TTL cache."""
        self.provider.set_bars(symbol, bars)
        self.clear_cache()


class _FailingProvider(BaseMarketDataProvider):
    """Test-only provider simulating total upstream market feed outage."""

    provider_id = "UNAVAILABLE_FEED"
    label = "Unavailable Upstream Feed"
    freshness_tier = FreshnessTier.DELAYED
    cost_label = "₹0"

    def is_configured(self) -> bool:
        return True

    def status_notes(self) -> str:
        return "Simulated upstream outage."

    def get_quote(self, symbol: str, exchange: Exchange = Exchange.NSE) -> QuoteSnapshot:
        raise MarketDataUnavailableError(
            f"Simulated upstream quote outage for {symbol} ({exchange.value}).",
            symbol=symbol,
            provider=self.provider_id,
        )

    def get_candles(
        self,
        symbol: str,
        exchange: Exchange = Exchange.NSE,
        timeframe: str = "1d",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: Optional[int] = None,
    ) -> list[CandleBar]:
        raise MarketDataUnavailableError(
            f"Simulated upstream candle outage for {symbol} ({exchange.value}, {timeframe}).",
            symbol=symbol,
            provider=self.provider_id,
        )


class UnavailableMarketDataService(MarketDataService):
    """Test-only MarketDataService that always fails closed with MarketDataUnavailableError."""

    def __init__(self, settings: Optional[Settings] = None) -> None:
        super().__init__(
            settings=settings,
            providers=[_FailingProvider()],
            bar_cache_store=None,
            quote_ttl_seconds=0.0,
            intraday_ttl_seconds=0.0,
            daily_ttl_seconds=0.0,
        )


@pytest.fixture()
def dev_settings(tmp_path: Path) -> Settings:
    """Provide isolated local development settings pointing to a temporary SQLite path."""
    get_settings.cache_clear()
    return Settings(
        app_env="development",
        database_url="",
        supabase_url="",
        supabase_jwt_secret="",
        allow_local_dev_store=True,
        local_sqlite_path=str(tmp_path / "test_quantlab.db"),
        _env_file=None,
    )


@pytest.fixture()
def sqlite_repo(tmp_path: Path) -> TradingRepository:
    """Create a fresh isolated SQLite TradingRepository per test."""
    db_file = tmp_path / "quantlab_isolated.db"
    repo = TradingRepository(sqlite_path=str(db_file))
    try:
        yield repo
    finally:
        repo.close()


@pytest.fixture()
def fake_market_service(dev_settings: Settings) -> FakeMarketDataService:
    """Return deterministic offline FakeMarketDataService."""
    return FakeMarketDataService(settings=dev_settings)


@pytest.fixture()
def test_app(
    dev_settings: Settings,
    sqlite_repo: TradingRepository,
    fake_market_service: FakeMarketDataService,
):
    """Create FastAPI app wired to isolated SQLite repo and deterministic market fixtures."""
    return create_app(
        settings=dev_settings,
        repo=sqlite_repo,
        market_service=fake_market_service,
    )


@pytest.fixture()
def client(test_app) -> TestClient:
    """FastAPI TestClient with default local sandbox user header."""
    with TestClient(test_app) as c:
        yield c
