"""Application configuration for the FastAPI Quantitative & Execution Service."""

from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

_QUANT_ROOT = Path(__file__).resolve().parents[2]
_REPO_ROOT = Path(__file__).resolve().parents[4]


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
    supabase_jwt_secret: str = ""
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

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def resolved_sqlite_path(self) -> str:
        raw = self.local_sqlite_path.strip()
        if not raw:
            return str(_QUANT_ROOT / "data" / "quantlab_dev.db")
        if raw == ":memory:":
            return raw
        p = Path(raw)
        if p.is_absolute():
            return str(p)
        return str((_REPO_ROOT / p).resolve())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    if settings.is_production and not settings.database_url:
        raise RuntimeError("DATABASE_URL is mandatory when APP_ENV=production.")
    if settings.is_production and not settings.supabase_jwt_secret:
        raise RuntimeError("SUPABASE_JWT_SECRET is mandatory when APP_ENV=production.")
    return settings
