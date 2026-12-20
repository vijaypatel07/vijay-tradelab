"""Context layer orchestration: provider cache, snapshot building, downgrade-only apply."""

from __future__ import annotations

import threading
import time as time_mod
from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Any, Callable, Optional

from signals.config import SignalConfig
from signals.models import CoreSignal

from .apply import apply_context, context_to_dict
from .institutions import InstitutionsService
from .models import (
    ContextApplication,
    ContextSnapshot,
    EuphoriaInputs,
    InstitutionsData,
    SocialData,
    SourceStatus,
)
from .news import (
    BseAnnouncementProvider,
    GeminiEventClassifier,
    GoogleNewsProvider,
    NewsClassifier,
    NewsFetcher,
    NseAnnouncementProvider,
)
from .social import SocialService

_NEWS_DISABLED = (
    "Google News RSS",
    "NSE corporate announcements",
    "BSE corporate announcements",
)
_INST_DISABLED = (
    "Shareholding (FII/DII/MF & promoter pledge)",
    "Delivery percentage",
    "Bulk/block deals",
    "F&O open interest / PCR",
    "Market FII/DII flows",
)
_SOCIAL_DISABLED = ("Google Trends interest", "Reddit mentions")


def _disabled_statuses(names: tuple[str, ...], detail: str) -> tuple[SourceStatus, ...]:
    return tuple(SourceStatus(name=n, status="DISABLED", detail=detail) for n in names)


class ContextService:
    """Builds a best-effort context snapshot and applies its downgrade-only rules."""

    def __init__(
        self,
        config: SignalConfig,
        *,
        news_fetcher: Optional[NewsFetcher] = None,
        institutions_service: Optional[InstitutionsService] = None,
        social_service: Optional[SocialService] = None,
        gemini_api_key: str = "",
        reddit_client_id: str = "",
        reddit_client_secret: str = "",
        reddit_user_agent: str = "",
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._config = config
        self._now_fn = now_fn
        timeout = config.context.provider_timeout_seconds
        if news_fetcher is not None:
            self._news = news_fetcher
        else:
            classifier = NewsClassifier(
                config,
                llm_classifier=GeminiEventClassifier(api_key=gemini_api_key)
                if gemini_api_key.strip()
                else None,
            )
            self._news = NewsFetcher(
                config,
                providers=[
                    GoogleNewsProvider(timeout=timeout),
                    NseAnnouncementProvider(timeout=timeout),
                    BseAnnouncementProvider(timeout=timeout),
                ],
                classifier=classifier,
                now_fn=now_fn,
            )
        self._institutions = institutions_service or InstitutionsService(config, now_fn=now_fn)
        self._social = social_service or SocialService(
            config,
            reddit_client_id=reddit_client_id,
            reddit_client_secret=reddit_client_secret,
            reddit_user_agent=reddit_user_agent,
            now_fn=now_fn,
        )
        self._cache_lock = threading.RLock()
        self._cache: dict[tuple[str, str, date], tuple[float, ContextSnapshot]] = {}

    # -- snapshot cache -----------------------------------------------------
    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    def _cache_get(self, key: tuple[str, str, date]) -> Optional[ContextSnapshot]:
        now = time_mod.monotonic()
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires, snapshot = entry
            if now > expires:
                self._cache.pop(key, None)
                return None
            return snapshot

    def _cache_put(self, key: tuple[str, str, date], snapshot: ContextSnapshot) -> None:
        ttl = float(self._config.context.provider_cache_ttl_seconds)
        with self._cache_lock:
            self._cache[key] = (time_mod.monotonic() + ttl, snapshot)

    # -- build --------------------------------------------------------------
    def build_snapshot(
        self,
        symbol: str,
        exchange: str,
        company_name: str,
        *,
        completed_session: date,
        refresh: bool = False,
    ) -> ContextSnapshot:
        cfg = self._config.context
        now = self._now_fn()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        if not cfg.enabled:
            detail = "Context layer disabled in config."
            return ContextSnapshot(
                enabled=False,
                news_enabled=False,
                institutions_enabled=False,
                social_enabled=False,
                news=(),
                news_sources=_disabled_statuses(_NEWS_DISABLED, detail),
                institutions=InstitutionsData(source_statuses=_disabled_statuses(_INST_DISABLED, detail)),
                social=SocialData(source_statuses=_disabled_statuses(_SOCIAL_DISABLED, detail)),
                flags=(),
                generated_at=now,
            )
        key = (symbol.upper(), exchange.upper(), completed_session)
        if not refresh:
            cached = self._cache_get(key)
            if cached is not None:
                return cached

        news_items, news_sources, news_flags = self._news.fetch(
            symbol, exchange, company_name, refresh=refresh
        )
        inst_data = self._institutions.fetch(
            symbol, exchange, as_of=completed_session, refresh=refresh
        )
        social_data = self._social.fetch(
            symbol,
            exchange,
            company_name,
            completed_session=completed_session,
            refresh=refresh,
        )
        flags = tuple(
            dict.fromkeys(
                [
                    *news_flags,
                    *(inst_data.flags if cfg.institutions.enabled else ()),
                    *(social_data.flags if cfg.social.enabled else ()),
                ]
            )
        )
        snapshot = ContextSnapshot(
            enabled=True,
            news_enabled=bool(cfg.news.enabled),
            institutions_enabled=bool(cfg.institutions.enabled),
            social_enabled=bool(cfg.social.enabled),
            news=tuple(news_items),
            news_sources=tuple(news_sources),
            institutions=inst_data,
            social=social_data,
            flags=flags,
            generated_at=now,
        )
        self._cache_put(key, snapshot)
        return snapshot

    # -- apply / serialize --------------------------------------------------
    def apply(
        self,
        core: CoreSignal,
        snapshot: ContextSnapshot,
        *,
        euphoria: Optional[EuphoriaInputs] = None,
    ) -> ContextApplication:
        return apply_context(core, snapshot, self._config, euphoria=euphoria)

    def payload(
        self,
        snapshot: ContextSnapshot,
        application: ContextApplication,
        *,
        euphoria: Optional[EuphoriaInputs] = None,
    ) -> dict[str, Any]:
        return context_to_dict(snapshot, application, self._config, euphoria=euphoria)
