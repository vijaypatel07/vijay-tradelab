"""Application configuration for the FastAPI Quantitative & Execution Service."""

from functools import lru_cache
import os
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

_CONFIG_PARENTS = Path(__file__).resolve().parents
_QUANT_ROOT = _CONFIG_PARENTS[2]
_REPO_ROOT = _CONFIG_PARENTS[4] if len(_CONFIG_PARENTS) > 4 else _QUANT_ROOT


class Settings(BaseSettings):
    """Typed environment settings with safe ₹0 local defaults."""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    log_level: str = "INFO"

    # Database & Auth
    database_url: str = ""
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = ""
    app_auth_secret: str = ""
    admin_api_key: str = ""
    allow_local_dev_store: bool = True
    local_sqlite_path: str = "./services/quant/data/quantlab_dev.db"

    # CORS
    cors_origins: str = "http://127.0.0.1:3000,http://localhost:3000"

    # Indian Broker Live APIs (optional, personal demat account)
    angel_api_key: str = ""
    angel_client_code: str = ""
    angel_pin: str = ""
    angel_totp_secret: str = ""
    upstox_access_token: str = ""

    # Free Delayed / Secondary Feeds
    twelvedata_api_key: str = ""

    # Optional LLM Key (deterministic DB analyzer works without any key)
    gemini_api_key: str = ""

    # Optional social-context providers (context layer degrades to "No data" when absent)
    reddit_client_id: str = ""
    reddit_client_secret: str = ""
    reddit_user_agent: str = "VijayTradeLab/1.0 (personal market research)"

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip() and o.strip() != "*"]

    @property
    def is_production(self) -> bool:
        vercel_env = os.environ.get("VERCEL_ENV", "").strip().lower()
        return self.app_env.strip().lower() == "production" or vercel_env == "production"

    @property
    def is_vercel(self) -> bool:
        return bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))

    @property
    def resolved_sqlite_path(self) -> str:
        raw = self.local_sqlite_path.strip()
        if raw == ":memory:":
            return raw
        if self.is_vercel and (not raw or not Path(raw).is_absolute()):
            return "/tmp/vijay_tradelab_dev.db"
        if not raw:
            return str(_QUANT_ROOT / "data" / "quantlab_dev.db")
        p = Path(raw)
        if p.is_absolute():
            return str(p)
        # Prevent nested services/quant/services/quant/data duplication when _REPO_ROOT == _QUANT_ROOT
        if _REPO_ROOT == _QUANT_ROOT and len(p.parts) >= 2 and p.parts[0] == "services" and p.parts[1] == "quant":
            p = Path(*p.parts[2:]) if len(p.parts) > 2 else Path("data/quantlab_dev.db")
        return str((_REPO_ROOT / p).resolve())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    if settings.is_production and not settings.database_url.strip():
        raise RuntimeError("DATABASE_URL is mandatory when APP_ENV=production.")
    if settings.is_production and not (
        settings.supabase_jwt_secret.strip() or settings.app_auth_secret.strip()
    ):
        raise RuntimeError(
            "SUPABASE_JWT_SECRET or APP_AUTH_SECRET is mandatory when APP_ENV=production."
        )
    return settings
