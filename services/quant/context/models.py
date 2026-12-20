"""Typed models for the separate, downgrade-only context layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

from signals.models import CoreSignal


def _iso(value: Optional[datetime | date | str]) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def safe_http_url(value: Any) -> str:
    raw = str(value or "").strip()
    if len(raw) > 1000:
        return ""
    lower = raw.lower()
    if lower.startswith("http://") or lower.startswith("https://"):
        return raw
    return ""


def _num(value: Optional[float], digits: int = 4) -> Optional[float]:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return round(f, digits)


@dataclass(frozen=True)
class SourceStatus:
    name: str
    status: str  # OK | NO_DATA | ERROR | DISABLED
    detail: str = ""
    as_of: Optional[str] = None
    url: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail or ("No data" if self.status != "OK" else ""),
            "as_of": self.as_of,
            "url": safe_http_url(self.url) or None,
        }


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    published_at: Optional[datetime]
    source: str
    raw_text: str = ""
    publisher: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "url": safe_http_url(self.url),
            "published_at": _iso(self.published_at),
            "source": self.source,
            "publisher": self.publisher,
            "raw_text": self.raw_text[:800],
        }


@dataclass(frozen=True)
class EventClassification:
    event_type: str
    direction: str  # POSITIVE | NEGATIVE | NEUTRAL | MIXED
    severity: str  # LOW | MEDIUM | HIGH | SEVERE
    summary: str
    classification: str = "LLM"  # LLM | KEYWORD | FALLBACK


@dataclass(frozen=True)
class ClassifiedNewsItem:
    item: NewsItem
    event_type: str
    direction: str
    severity: str
    summary: str
    classification: str
    severe: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload = self.item.to_dict()
        payload.update(
            {
                "event_type": self.event_type,
                "direction": self.direction,
                "severity": self.severity,
                "summary": self.summary,
                "classification": self.classification,
                "severe": bool(self.severe),
            }
        )
        return payload


@dataclass(frozen=True)
class ShareholdingQuarter:
    quarter_end: date
    as_of: Optional[date]
    fii_pct: Optional[float]
    dii_pct: Optional[float]
    mf_pct: Optional[float]
    promoter_pct: Optional[float]
    promoter_pledged_pct: Optional[float] = None
    source: str = ""

    def institutional_total(self) -> Optional[float]:
        values = (self.fii_pct, self.dii_pct, self.mf_pct)
        if any(v is None for v in values):
            return None
        return float(sum(values))  # type: ignore[arg-type]

    def to_dict(self) -> dict[str, Any]:
        return {
            "quarter_end": self.quarter_end.isoformat(),
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "fii_pct": _num(self.fii_pct, 2),
            "dii_pct": _num(self.dii_pct, 2),
            "mf_pct": _num(self.mf_pct, 2),
            "promoter_pct": _num(self.promoter_pct, 2),
            "promoter_pledged_pct": _num(self.promoter_pledged_pct, 2),
            "institutional_total_pct": _num(self.institutional_total(), 2),
            "source": self.source,
        }


@dataclass(frozen=True)
class DeliveryPoint:
    date: date
    pct: Optional[float]

    def to_dict(self) -> dict[str, Any]:
        return {"date": self.date.isoformat(), "pct": _num(self.pct, 2)}


@dataclass(frozen=True)
class DealRecord:
    date: date
    deal_type: str = "BULK"
    side: str = ""
    quantity: Optional[float] = None
    price: Optional[float] = None
    client: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date.isoformat(),
            "deal_type": self.deal_type,
            "side": self.side,
            "quantity": _num(self.quantity, 0),
            "price": _num(self.price, 2),
            "client": self.client[:120],
        }


@dataclass(frozen=True)
class FnoSnapshot:
    as_of: date
    pcr: Optional[float] = None
    oi_change_pct: Optional[float] = None
    price_change_pct: Optional[float] = None
    build_up: str = "UNKNOWN"

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of.isoformat(),
            "pcr": _num(self.pcr, 3),
            "oi_change_pct": _num(self.oi_change_pct, 2),
            "price_change_pct": _num(self.price_change_pct, 2),
            "build_up": self.build_up,
        }


@dataclass(frozen=True)
class FlowSnapshot:
    as_of: date
    fii_net: Optional[float] = None
    dii_net: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of": self.as_of.isoformat(),
            "fii_net": _num(self.fii_net, 2),
            "dii_net": _num(self.dii_net, 2),
        }


@dataclass(frozen=True)
class InstitutionsData:
    shareholding: tuple[ShareholdingQuarter, ...] = ()
    delivery: tuple[DeliveryPoint, ...] = ()
    deals: tuple[DealRecord, ...] = ()
    fno: Optional[FnoSnapshot] = None
    flows: Optional[FlowSnapshot] = None
    source_statuses: tuple[SourceStatus, ...] = ()
    shareholding_lag_days: Optional[int] = None
    flags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "shareholding": [q.to_dict() for q in self.shareholding],
            "delivery": [d.to_dict() for d in self.delivery],
            "deals": [d.to_dict() for d in self.deals],
            "fno": self.fno.to_dict() if self.fno is not None else None,
            "flows": self.flows.to_dict() if self.flows is not None else None,
            "shareholding_lag_days": self.shareholding_lag_days,
            "sources": [s.to_dict() for s in self.source_statuses],
            "flags": list(self.flags),
        }


@dataclass(frozen=True)
class MentionMetrics:
    source: str  # GOOGLE_TRENDS | REDDIT
    as_of: Optional[date] = None
    latest_date: Optional[date] = None
    latest_value: Optional[float] = None
    baseline_mean: Optional[float] = None
    spike_ratio: Optional[float] = None
    zscore: Optional[float] = None
    spike: bool = False
    samples: int = 0
    negative_score: Optional[float] = None
    negative_spike: bool = False
    cadence_limited: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "as_of": self.as_of.isoformat() if self.as_of else None,
            "latest_date": self.latest_date.isoformat() if self.latest_date else None,
            "latest_value": _num(self.latest_value, 3),
            "baseline_mean": _num(self.baseline_mean, 3),
            "spike_ratio": _num(self.spike_ratio, 3),
            "zscore": _num(self.zscore, 3),
            "spike": bool(self.spike),
            "samples": int(self.samples),
            "negative_score": _num(self.negative_score, 3),
            "negative_spike": bool(self.negative_spike),
            "cadence_limited": bool(self.cadence_limited),
        }


@dataclass(frozen=True)
class SocialData:
    trends: Optional[MentionMetrics] = None
    reddit: Optional[MentionMetrics] = None
    source_statuses: tuple[SourceStatus, ...] = ()
    flags: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "trends": self.trends.to_dict() if self.trends is not None else None,
            "reddit": self.reddit.to_dict() if self.reddit is not None else None,
            "sources": [s.to_dict() for s in self.source_statuses],
            "flags": list(self.flags),
        }


@dataclass(frozen=True)
class EuphoriaInputs:
    close: float
    ema: Optional[float] = None
    atr: Optional[float] = None
    rsi: Optional[float] = None
    as_of: Optional[date] = None


@dataclass(frozen=True)
class ContextSnapshot:
    enabled: bool = True
    news_enabled: bool = True
    institutions_enabled: bool = True
    social_enabled: bool = True
    news: tuple[ClassifiedNewsItem, ...] = ()
    news_sources: tuple[SourceStatus, ...] = ()
    institutions: InstitutionsData = field(default_factory=InstitutionsData)
    social: SocialData = field(default_factory=SocialData)
    flags: tuple[str, ...] = ()
    generated_at: Optional[datetime] = None

    def all_sources(self) -> tuple[SourceStatus, ...]:
        return tuple(
            [*self.news_sources, *self.institutions.source_statuses, *self.social.source_statuses]
        )


@dataclass(frozen=True)
class RuleTrigger:
    rule_id: str
    action: str  # WAIT | AVOID
    reason: str
    detail: str = ""
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "action": self.action,
            "reason": self.reason,
            "detail": self.detail,
            "source": self.source,
        }


@dataclass(frozen=True)
class ContextApplication:
    core: CoreSignal
    signal: CoreSignal
    core_status: str
    final_status: str
    downgraded: bool
    triggers: tuple[RuleTrigger, ...]
    flags: tuple[str, ...]
    downgrade_reason: Optional[str]

    def decision_dict(self) -> dict[str, Any]:
        return {
            "core_status": self.core_status,
            "final_status": self.final_status,
            "downgraded": bool(self.downgraded),
            "downgrade_reason": self.downgrade_reason,
            "reasons": [t.reason for t in self.triggers],
            "rules": [t.to_dict() for t in self.triggers],
            "flags": list(self.flags),
        }
