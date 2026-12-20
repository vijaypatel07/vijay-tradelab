"""User account authentication and per-user saved workspace preference schemas."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
import re
from typing import Literal, Optional
from pydantic import Field, field_validator

from app.schemas.common import ChargeProfile, StrictBaseModel

DEFAULT_TAB_ORDER: tuple[str, ...] = (
    "overview",
    "markets",
    "chart",
    "sp1",
    "sp2",
    "desk",
    "holdings",
    "history",
    "watchlist",
    "portfolio",
    "journal",
    "scanner",
    "analytics",
    "backtest",
    "admin",
    "settings",
)
VALID_TAB_IDS = frozenset(DEFAULT_TAB_ORDER)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

DEFAULT_DESK_PANEL_ORDER: tuple[str, ...] = ("watchlist", "chart", "order_ticket")
VALID_DESK_PANEL_IDS = frozenset(DEFAULT_DESK_PANEL_ORDER)

DEFAULT_OVERVIEW_PANEL_ORDER: tuple[str, ...] = (
    "kpis",
    "equity_curve",
    "positions",
    "orders",
    "journal",
)
VALID_OVERVIEW_PANEL_IDS = frozenset(DEFAULT_OVERVIEW_PANEL_ORDER)


def _normalize_ordered_ids(
    values: list[str],
    defaults: tuple[str, ...],
    allowed: frozenset[str],
) -> list[str]:
    """Preserve user's custom drag-and-drop ordering while guaranteeing valid unique IDs."""
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        item = str(raw).strip().lower()
        if item in allowed and item not in seen:
            seen.add(item)
            cleaned.append(item)
    for default_item in defaults:
        if default_item not in seen:
            seen.add(default_item)
            cleaned.append(default_item)
    return cleaned


class UserPreferences(StrictBaseModel):
    """Per-user customizable UI tabs, draggable layout order, and trading defaults."""

    theme: Literal["dark", "light"] = "dark"
    nav_layout: Literal["top_tabs", "sidebar", "both"] = "top_tabs"
    compact_density: Literal["compact", "comfortable"] = "compact"
    beginner_explain_mode: bool = True
    preferred_market: Literal["NSE", "BSE", "BOTH"] = "NSE"
    tab_order: list[str] = Field(default_factory=lambda: list(DEFAULT_TAB_ORDER))
    hidden_tabs: list[str] = Field(default_factory=list)
    pinned_symbol_tabs: list[str] = Field(default_factory=lambda: ["RELIANCE", "TCS"])
    desk_panel_order: list[str] = Field(
        default_factory=lambda: list(DEFAULT_DESK_PANEL_ORDER)
    )
    overview_panel_order: list[str] = Field(
        default_factory=lambda: list(DEFAULT_OVERVIEW_PANEL_ORDER)
    )
    default_charge_profile: ChargeProfile = ChargeProfile.NSE_CNC
    default_slippage_bps: Decimal = Field(ge=0, le=200, default=Decimal("5.00"))
    default_timeframe: Literal["1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo"] = "1d"
    default_order_type: Literal["MARKET", "LIMIT", "STOP", "STOP_LIMIT"] = "MARKET"
    data_refresh_seconds: int = Field(ge=0, le=300, default=30)
    notifications_enabled: bool = True
    default_portfolio_id: Optional[str] = None

    @field_validator("tab_order")
    @classmethod
    def _validate_tab_order(cls, value: list[str]) -> list[str]:
        return _normalize_ordered_ids(value, DEFAULT_TAB_ORDER, VALID_TAB_IDS)

    @field_validator("hidden_tabs")
    @classmethod
    def _validate_hidden_tabs(cls, value: list[str]) -> list[str]:
        # Settings tab can never be hidden so the user always keeps access to preferences.
        seen: set[str] = set()
        out: list[str] = []
        for raw in value:
            tab_id = str(raw).strip().lower()
            if tab_id in VALID_TAB_IDS and tab_id != "settings" and tab_id not in seen:
                seen.add(tab_id)
                out.append(tab_id)
        return out

    @field_validator("pinned_symbol_tabs")
    @classmethod
    def _validate_pinned_symbols(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for raw in value:
            sym = str(raw).strip().upper()
            if sym and len(sym) <= 20 and sym not in seen:
                seen.add(sym)
                out.append(sym)
        return out[:10]

    @field_validator("desk_panel_order")
    @classmethod
    def _validate_desk_panels(cls, value: list[str]) -> list[str]:
        return _normalize_ordered_ids(
            value, DEFAULT_DESK_PANEL_ORDER, VALID_DESK_PANEL_IDS
        )

    @field_validator("overview_panel_order")
    @classmethod
    def _validate_overview_panels(cls, value: list[str]) -> list[str]:
        return _normalize_ordered_ids(
            value, DEFAULT_OVERVIEW_PANEL_ORDER, VALID_OVERVIEW_PANEL_IDS
        )


class UserProfileSettingsResponse(StrictBaseModel):
    user_id: str
    username: Optional[str] = None
    email: Optional[str] = None
    display_name: str
    auth_mode: str
    preferences: UserPreferences
    created_at: Optional[datetime] = None
    updated_at: datetime


class UserProfileSettingsUpdateRequest(StrictBaseModel):
    display_name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    preferences: Optional[UserPreferences] = None

    @field_validator("display_name", mode="before")
    @classmethod
    def _strip_display_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        if not cleaned:
            raise ValueError("Display name cannot be blank.")
        return cleaned


class AccountRegisterRequest(StrictBaseModel):
    username: str = Field(
        min_length=3,
        max_length=32,
        pattern="^[a-zA-Z0-9_.-]+$",
    )
    display_name: str = Field(min_length=2, max_length=60)
    email: Optional[str] = Field(default=None, max_length=120)
    password: str = Field(min_length=6, max_length=128)
    initial_capital: Decimal = Field(gt=0, le=Decimal("1000000000.00"), default=Decimal("100000.00"))
    preferred_market: Literal["NSE", "BSE", "BOTH"] = "NSE"
    charge_profile: ChargeProfile = ChargeProfile.NSE_CNC

    @field_validator("display_name", mode="before")
    @classmethod
    def _strip_reg_display(cls, v: str) -> str:
        return str(v or "").strip()

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip().lower()
        if not cleaned:
            return None
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned


class AccountLoginRequest(StrictBaseModel):
    identifier: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("identifier", mode="before")
    @classmethod
    def _strip_identifier(cls, v: str) -> str:
        return str(v or "").strip()


class AccountAuthResponse(StrictBaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileSettingsResponse


class PublicAccountSummary(StrictBaseModel):
    user_id: str
    username: str
    display_name: str
    created_at: datetime


class PasswordChangeRequest(StrictBaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class ForgotPasswordRequest(StrictBaseModel):
    identifier: str = Field(min_length=2, max_length=120)

    @field_validator("identifier", mode="before")
    @classmethod
    def _strip_forgot_identifier(cls, v: str) -> str:
        return str(v or "").strip()


class ForgotPasswordResponse(StrictBaseModel):
    message: str
    reset_token: Optional[str] = None
    expires_in_minutes: int = 15
    delivery_mode: str = "SIMULATED_IN_APP"


class ResetPasswordRequest(StrictBaseModel):
    reset_token: str = Field(min_length=20, max_length=2048)
    new_password: str = Field(min_length=6, max_length=128)
