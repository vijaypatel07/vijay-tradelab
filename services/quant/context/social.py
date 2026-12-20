"""Optional social context: Google Trends (pytrends) and official Reddit (PRAW).

Both libraries are optional and imported lazily inside their adapters. Missing
libraries, credentials or data produce explicit NO_DATA statuses; social data
can never create or upgrade a BUY.
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Optional, Protocol, Sequence

from signals.calendar import IST
from signals.config import SignalConfig

from .models import MentionMetrics, SocialData, SourceStatus

logger = logging.getLogger("context.social")

_TAGS_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


class OptionalDependencyMissing(RuntimeError):
    """Raised lazily when an optional context dependency is not installed."""

    def __init__(self, package: str) -> None:
        super().__init__(f"{package} is not installed")
        self.package = package


class RedditNotConfigured(RuntimeError):
    """Raised when Reddit API credentials are missing."""


@dataclass(frozen=True)
class RedditPost:
    created_at: datetime
    title: str
    sentiment: Optional[float] = None


class TrendsProvider(Protocol):
    name: str

    def fetch(self, symbol: str, company_name: str, baseline_days: int) -> list[tuple[date, float]]: ...


class RedditProvider(Protocol):
    name: str

    def fetch(self, symbol: str, company_name: str, baseline_days: int) -> list[RedditPost]: ...


def _clean(text: Any) -> str:
    return _WS_RE.sub(" ", _TAGS_RE.sub(" ", str(text or ""))).strip()


_NEGATIVE_WORDS = (
    "fraud",
    "scam",
    "crash",
    "fall",
    "falls",
    "falling",
    "loss",
    "losses",
    "downgrade",
    "sell",
    "selloff",
    "overvalued",
    "bubble",
    "risk",
    "weak",
    "default",
    "probe",
    "penalty",
    "lawsuit",
    "recall",
    "shutdown",
    "bearish",
    "dump",
)
_POSITIVE_WORDS = (
    "buy",
    "bullish",
    "profit",
    "growth",
    "breakout",
    "upgrade",
    "strong",
    "rally",
    "surge",
    "beat",
    "undervalued",
)


def keyword_social_sentiment(text: str) -> float:
    """Simple deterministic sentiment in [-1, 1] for social post titles."""
    lower = _clean(text).lower()
    neg = sum(1 for w in _NEGATIVE_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))
    pos = sum(1 for w in _POSITIVE_WORDS if re.search(rf"\b{re.escape(w)}\b", lower))
    total = neg + pos
    if total == 0:
        return 0.0
    return max(-1.0, min(1.0, (pos - neg) / total))


def _cutoff_day(completed_session: date, now: datetime) -> date:
    now_ist = now.astimezone(IST) if now.tzinfo else now.replace(tzinfo=IST)
    today_ist = now_ist.date()
    # Always exclude the current (incomplete) day, and never go past the signal session.
    return min(completed_session, today_ist - timedelta(days=1))


def calculate_mention_metrics(
    source: str,
    points: Sequence[tuple[date, float]],
    *,
    completed_session: date,
    now: datetime,
    config: SignalConfig,
    negative_points: Optional[Sequence[tuple[date, float]]] = None,
) -> Optional[MentionMetrics]:
    """Compute latest-completed-day spike vs prior baseline (current day excluded)."""
    soc = config.context.social
    cutoff = _cutoff_day(completed_session, now)
    by_day: dict[date, float] = {}
    for day, value in points:
        if day is None or day > cutoff:
            continue
        try:
            v = float(value)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(v):
            continue
        by_day[day] = by_day.get(day, 0.0) + v
    if not by_day:
        return None
    dates = sorted(by_day)
    latest_date = dates[-1]
    latest_value = by_day[latest_date]
    baseline_days = int(soc.baseline_days)
    baseline_start = latest_date - timedelta(days=baseline_days)
    baseline = [
        by_day[d]
        for d in dates
        if baseline_start <= d < latest_date
    ]
    cadence_limited = source == "GOOGLE_TRENDS"
    if len(baseline) < int(soc.min_baseline_samples):
        return MentionMetrics(
            source=source,
            as_of=latest_date,
            latest_date=latest_date,
            latest_value=latest_value,
            baseline_mean=(sum(baseline) / len(baseline)) if baseline else None,
            spike_ratio=None,
            zscore=None,
            spike=False,
            samples=len(baseline),
            cadence_limited=cadence_limited,
        )
    mean = sum(baseline) / len(baseline)
    variance = sum((x - mean) ** 2 for x in baseline) / len(baseline)
    std = math.sqrt(max(0.0, variance))
    ratio = (latest_value / mean) if mean > 0 else None
    zscore = ((latest_value - mean) / std) if std > 0 else None
    ratio_ok = ratio is not None and ratio >= float(soc.spike_ratio)
    z_ok = zscore is not None and zscore >= float(soc.spike_zscore)
    if soc.spike_mode == "ratio_and_zscore":
        spike = bool(ratio_ok and z_ok)
    else:
        spike = bool(ratio_ok or z_ok)

    negative_score: Optional[float] = None
    negative_spike = False
    if negative_points:
        neg_map = {d: float(v) for d, v in negative_points if d is not None and v is not None and math.isfinite(float(v))}
        if latest_date in neg_map:
            negative_score = neg_map[latest_date]
            if (
                negative_score <= float(soc.negative_buzz_score)
                and latest_value >= max(1.0, mean * float(soc.negative_buzz_ratio))
            ):
                negative_spike = True

    return MentionMetrics(
        source=source,
        as_of=latest_date,
        latest_date=latest_date,
        latest_value=latest_value,
        baseline_mean=mean,
        spike_ratio=ratio,
        zscore=zscore,
        spike=spike,
        samples=len(baseline),
        negative_score=negative_score,
        negative_spike=negative_spike,
        cadence_limited=cadence_limited,
    )


class GoogleTrendsProvider:
    name = "GOOGLE_TRENDS"

    def __init__(self, *, geo: str = "IN") -> None:
        self._geo = geo

    def fetch(self, symbol: str, company_name: str, baseline_days: int) -> list[tuple[date, float]]:
        try:
            from pytrends.request import TrendReq  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            raise OptionalDependencyMissing("pytrends") from exc
        keyword = (company_name or symbol).strip()[:90] or symbol
        timeframe = f"today {max(int(baseline_days) + 10, 35)}d"
        try:
            client = TrendReq(hl="en-IN", tz=-330, timeout=(5, 10))
            client.build_payload([keyword], timeframe=timeframe, geo=self._geo)
            frame = client.interest_over_time()
        except TypeError:
            # Older pytrends versions may not accept timeout kwarg.
            client = TrendReq(hl="en-IN", tz=-330)
            client.build_payload([keyword], timeframe=timeframe, geo=self._geo)
            frame = client.interest_over_time()
        if frame is None or len(frame) == 0 or keyword not in frame.columns:
            return []
        points: list[tuple[date, float]] = []
        for ts, row in frame.iterrows():
            day = ts.date() if hasattr(ts, "date") else ts
            try:
                value = float(row[keyword])
            except (TypeError, ValueError, KeyError):
                continue
            if math.isfinite(value):
                points.append((day, value))
        return points


class RedditProviderAdapter:
    name = "REDDIT"

    def __init__(
        self,
        *,
        client_id: str = "",
        client_secret: str = "",
        user_agent: str = "VijayTradeLab/1.0 (personal research)",
        subreddits: Sequence[str] = ("IndiaInvestments", "IndianStockMarket"),
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._client_id = client_id.strip()
        self._client_secret = client_secret.strip()
        self._user_agent = user_agent.strip() or "VijayTradeLab/1.0"
        self._subreddits = tuple(s for s in subreddits if str(s).strip())
        self._now_fn = now_fn

    def fetch(self, symbol: str, company_name: str, baseline_days: int) -> list[RedditPost]:
        if not self._client_id or not self._client_secret:
            raise RedditNotConfigured("Reddit client credentials are not configured")
        try:
            import praw  # type: ignore[import-not-found]
        except Exception as exc:  # noqa: BLE001
            raise OptionalDependencyMissing("praw") from exc
        reddit = praw.Reddit(
            client_id=self._client_id,
            client_secret=self._client_secret,
            user_agent=self._user_agent,
        )
        now = self._now_fn()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        since = now.astimezone(timezone.utc) - timedelta(days=int(baseline_days) + 5)
        query = (company_name or symbol).strip() or symbol
        posts: list[RedditPost] = []
        seen: set[str] = set()
        for sub_name in self._subreddits or ("IndiaInvestments",):
            try:
                subreddit = reddit.subreddit(sub_name)
                submissions = subreddit.search(query, sort="new", time_filter="month", limit=100)
                for submission in submissions:
                    created = datetime.fromtimestamp(float(submission.created_utc), tz=timezone.utc)
                    if created < since:
                        continue
                    ident = str(getattr(submission, "id", "") or submission.title)
                    if ident in seen:
                        continue
                    seen.add(ident)
                    title = _clean(getattr(submission, "title", ""))
                    if not title:
                        continue
                    posts.append(
                        RedditPost(
                            created_at=created,
                            title=title,
                            sentiment=keyword_social_sentiment(title),
                        )
                    )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Reddit search failed for r/%s: %s", sub_name, str(exc)[:160])
                if not posts:
                    raise
        return posts


class SocialService:
    def __init__(
        self,
        config: SignalConfig,
        *,
        trends_provider: Optional[TrendsProvider] = None,
        reddit_provider: Optional[RedditProvider] = None,
        reddit_client_id: str = "",
        reddit_client_secret: str = "",
        reddit_user_agent: str = "",
        now_fn: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._config = config
        self._now_fn = now_fn
        self._trends = trends_provider or GoogleTrendsProvider()
        subreddits = config.context.social.reddit_subreddits
        self._reddit = reddit_provider or RedditProviderAdapter(
            client_id=reddit_client_id,
            client_secret=reddit_client_secret,
            user_agent=reddit_user_agent,
            subreddits=subreddits,
            now_fn=now_fn,
        )

    def fetch(
        self,
        symbol: str,
        exchange: str,
        company_name: str,
        *,
        completed_session: date,
        refresh: bool = False,
    ) -> SocialData:
        cfg = self._config.context
        soc = cfg.social
        if not (cfg.enabled and soc.enabled):
            return SocialData(
                source_statuses=(
                    SourceStatus(
                        name="Google Trends interest",
                        status="DISABLED",
                        detail="Social context disabled in config.",
                    ),
                    SourceStatus(
                        name="Reddit mentions",
                        status="DISABLED",
                        detail="Social context disabled in config.",
                    ),
                )
            )
        now = self._now_fn()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        statuses: list[SourceStatus] = []
        flags: list[str] = []
        trends_metrics: Optional[MentionMetrics] = None
        reddit_metrics: Optional[MentionMetrics] = None

        if not soc.trends_enabled:
            statuses.append(
                SourceStatus(name="Google Trends interest", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                points = self._trends.fetch(symbol, company_name, int(soc.baseline_days)) or []
                trends_metrics = calculate_mention_metrics(
                    "GOOGLE_TRENDS",
                    points,
                    completed_session=completed_session,
                    now=now,
                    config=self._config,
                )
                if trends_metrics is not None:
                    if trends_metrics.cadence_limited:
                        flags.append("trends_cadence_limited")
                    statuses.append(
                        SourceStatus(
                            name="Google Trends interest",
                            status="OK",
                            detail=(
                                f"Latest completed {trends_metrics.latest_date.isoformat()} "
                                f"value {trends_metrics.latest_value:.1f} vs baseline "
                                f"{(trends_metrics.baseline_mean or 0.0):.1f} "
                                f"({trends_metrics.samples} baseline day(s); daily cadence limited)."
                            ),
                            as_of=trends_metrics.latest_date.isoformat(),
                        )
                    )
                else:
                    statuses.append(
                        SourceStatus(
                            name="Google Trends interest",
                            status="NO_DATA",
                            detail="No data for completed days.",
                            as_of=now.isoformat(),
                        )
                    )
            except OptionalDependencyMissing as exc:
                flags.append("trends_library_missing")
                statuses.append(
                    SourceStatus(
                        name="Google Trends interest",
                        status="NO_DATA",
                        detail=f"No data ({exc.package} not installed; install requirements-context.txt).",
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Google Trends provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Google Trends interest",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:140]})",
                    )
                )

        if not soc.reddit_enabled:
            statuses.append(
                SourceStatus(name="Reddit mentions", status="DISABLED", detail="Disabled in config.")
            )
        else:
            try:
                posts = self._reddit.fetch(symbol, company_name, int(soc.baseline_days)) or []
                counts: dict[date, float] = {}
                neg_scores: dict[date, list[float]] = {}
                for post in posts:
                    created = post.created_at
                    if created.tzinfo is None:
                        created = created.replace(tzinfo=timezone.utc)
                    day = created.astimezone(IST).date()
                    counts[day] = counts.get(day, 0.0) + 1.0
                    sentiment = (
                        float(post.sentiment)
                        if post.sentiment is not None
                        else keyword_social_sentiment(post.title)
                    )
                    neg_scores.setdefault(day, []).append(max(-1.0, min(1.0, sentiment)))
                if counts:
                    neg_points = [
                        (day, sum(vals) / len(vals))
                        for day, vals in neg_scores.items()
                        if vals
                    ]
                    reddit_metrics = calculate_mention_metrics(
                        "REDDIT",
                        [(d, counts[d]) for d in sorted(counts)],
                        completed_session=completed_session,
                        now=now,
                        config=self._config,
                        negative_points=neg_points,
                    )
                if reddit_metrics is not None:
                    statuses.append(
                        SourceStatus(
                            name="Reddit mentions",
                            status="OK",
                            detail=(
                                f"Latest completed {reddit_metrics.latest_date.isoformat()}: "
                                f"{reddit_metrics.latest_value:.0f} post(s) vs baseline "
                                f"{(reddit_metrics.baseline_mean or 0.0):.2f}."
                            ),
                            as_of=reddit_metrics.latest_date.isoformat(),
                        )
                    )
                else:
                    statuses.append(
                        SourceStatus(
                            name="Reddit mentions",
                            status="NO_DATA",
                            detail="No data for completed days.",
                            as_of=now.isoformat(),
                        )
                    )
            except OptionalDependencyMissing as exc:
                flags.append("reddit_library_missing")
                statuses.append(
                    SourceStatus(
                        name="Reddit mentions",
                        status="NO_DATA",
                        detail=f"No data ({exc.package} not installed; install requirements-context.txt).",
                    )
                )
            except RedditNotConfigured as exc:
                flags.append("reddit_not_configured")
                statuses.append(
                    SourceStatus(
                        name="Reddit mentions",
                        status="NO_DATA",
                        detail=f"No data ({exc}).",
                    )
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Reddit provider failed for %s: %s", symbol, str(exc)[:160])
                statuses.append(
                    SourceStatus(
                        name="Reddit mentions",
                        status="NO_DATA",
                        detail=f"No data ({str(exc)[:140]})",
                    )
                )

        return SocialData(
            trends=trends_metrics,
            reddit=reddit_metrics,
            source_statuses=tuple(statuses),
            flags=tuple(dict.fromkeys(flags)),
        )
