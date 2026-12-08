"""System telemetry and paper-trading leaderboard response schemas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from app.schemas.common import StrictBaseModel


class SystemLeaderboardEntry(StrictBaseModel):
    rank: int
    trader_handle: str
    portfolio_name: str
    return_pct: Decimal
    net_equity: Decimal
    realized_pnl: Decimal
    trades_count: int


class SystemTelemetryResponse(StrictBaseModel):
    status: str
    db_mode: str
    db_healthy: bool
    db_latency_ms: Optional[float] = None
    auth_mode: str
    active_quote_provider: str
    environment: str
    is_vercel: bool
    stats: dict[str, int]
    recent_audit_events: list[dict[str, str]]
    leaderboard: list[SystemLeaderboardEntry]
    timestamp: datetime
    disclaimer: str = "Paper simulation telemetry & sandbox leaderboard."
