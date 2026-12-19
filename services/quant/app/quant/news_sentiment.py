"""Deterministic finance-headline sentiment scoring for free news feeds.

This is intentionally a small, transparent lexicon model: free news APIs do not
ship sentiment labels, and we never present fabricated social-media scores as
fact. Headline text is treated strictly as untrusted data.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable, Optional

# Multi-word phrases are matched before single tokens (longest first).
_POSITIVE_PHRASES: dict[str, float] = {
    "beats estimates": 1.6,
    "beat estimates": 1.6,
    "tops estimates": 1.5,
    "record profit": 1.5,
    "profit jumps": 1.4,
    "profit rises": 1.2,
    "profit surges": 1.5,
    "profit climbs": 1.2,
    "raises guidance": 1.5,
    "guidance raised": 1.5,
    "order win": 1.4,
    "wins order": 1.4,
    "bags order": 1.4,
    "order worth": 1.0,
    "all-time high": 1.2,
    "all time high": 1.2,
    "52-week high": 1.0,
    "margin expansion": 1.2,
    "strong buy": 1.4,
    "stake increase": 0.8,
    "buyback plan": 1.0,
    "bonus issue": 0.6,
    "block deal": 0.0,
    "net profit": 0.8,
    "revenue growth": 0.8,
    "earnings growth": 0.8,
    "price target raised": 1.3,
    "target price raised": 1.3,
    "upgrade to buy": 1.3,
}

_NEGATIVE_PHRASES: dict[str, float] = {
    "misses estimates": 1.6,
    "miss estimates": 1.6,
    "missed estimates": 1.6,
    "cuts guidance": 1.5,
    "guidance cut": 1.5,
    "profit falls": 1.2,
    "profit drops": 1.2,
    "profit declines": 1.3,
    "net loss": 1.2,
    "margin pressure": 1.2,
    "52-week low": 1.2,
    "sell-off": 1.0,
    "selloff": 0.8,
    "show cause": 1.2,
    "tax demand": 1.0,
    "demand notice": 1.1,
    "insider selling": 0.8,
    "price target cut": 1.3,
    "target price cut": 1.3,
    "downgrade to sell": 1.4,
    "sebi ban": 1.6,
    "trading ban": 1.5,
}

_POSITIVE_WORDS: dict[str, float] = {
    "beat": 1.0,
    "beats": 1.2,
    "surpass": 1.0,
    "surpasses": 1.1,
    "exceeds": 0.8,
    "upgrade": 1.0,
    "upgraded": 1.2,
    "upgrades": 1.1,
    "profit": 0.5,
    "profits": 0.5,
    "profitable": 0.8,
    "growth": 0.6,
    "grows": 0.6,
    "grew": 0.6,
    "surge": 1.0,
    "surges": 1.0,
    "surged": 1.0,
    "rally": 0.8,
    "rallies": 0.8,
    "jump": 0.8,
    "jumps": 0.8,
    "jumped": 0.8,
    "soar": 1.0,
    "soars": 1.0,
    "soared": 1.0,
    "gain": 0.6,
    "gains": 0.6,
    "gained": 0.6,
    "rise": 0.5,
    "rises": 0.5,
    "rose": 0.5,
    "strong": 0.8,
    "strength": 0.6,
    "upbeat": 0.8,
    "optimistic": 0.8,
    "positive": 0.6,
    "bullish": 1.0,
    "breakout": 0.8,
    "outperform": 1.0,
    "outperforms": 1.0,
    "expansion": 0.8,
    "expands": 0.6,
    "approval": 0.8,
    "approved": 0.8,
    "wins": 0.8,
    "won": 0.7,
    "win": 0.6,
    "partnership": 0.5,
    "acquisition": 0.4,
    "acquires": 0.5,
    "dividend": 0.5,
    "bonus": 0.4,
    "buyback": 0.8,
    "record": 0.5,
    "inflow": 0.5,
    "inflows": 0.5,
    "accumulate": 0.6,
    "accumulation": 0.6,
    "recovery": 0.7,
    "rebound": 0.7,
    "rebounds": 0.6,
    "bounces": 0.6,
}

_NEGATIVE_WORDS: dict[str, float] = {
    "miss": 0.9,
    "misses": 1.1,
    "missed": 1.0,
    "disappoint": 1.0,
    "disappoints": 1.1,
    "disappointing": 1.0,
    "downgrade": 1.2,
    "downgraded": 1.3,
    "downgrades": 1.2,
    "loss": 0.9,
    "losses": 0.9,
    "loss-making": 0.9,
    "sell-off": 1.0,
    "selloff": 0.8,
    "fraud": 1.8,
    "probe": 1.4,
    "probes": 1.4,
    "investigation": 1.2,
    "default": 1.5,
    "defaults": 1.5,
    "penalty": 1.2,
    "penalties": 1.1,
    "fined": 1.0,
    "recall": 1.0,
    "recalls": 1.0,
    "layoffs": 1.2,
    "layoff": 1.1,
    "weak": 0.8,
    "weakness": 0.8,
    "decline": 0.8,
    "declines": 0.8,
    "declined": 0.8,
    "fall": 0.7,
    "falls": 0.7,
    "fell": 0.7,
    "slump": 0.9,
    "slumps": 0.9,
    "plunge": 1.1,
    "plunges": 1.1,
    "plummet": 1.2,
    "plummets": 1.2,
    "tumble": 0.9,
    "tumbles": 0.9,
    "drop": 0.6,
    "drops": 0.6,
    "dropped": 0.6,
    "cut": 0.5,
    "cuts": 0.6,
    "resign": 0.9,
    "resigns": 0.9,
    "resignation": 1.0,
    "insolvency": 1.6,
    "bankruptcy": 1.6,
    "bearish": 1.0,
    "concern": 0.5,
    "concerns": 0.6,
    "warning": 0.8,
    "warns": 0.8,
    "lawsuit": 1.0,
    "raid": 1.2,
    "raids": 1.2,
    "ban": 1.0,
    "banned": 1.0,
    "delisting": 1.4,
    "delist": 1.3,
    "pledge": 0.5,
    "pledged": 0.5,
    "strike": 0.6,
    "correction": 0.6,
    "crash": 1.2,
    "crashes": 1.2,
    "slowdown": 0.9,
    "stagnant": 0.7,
    "downturn": 0.9,
}

# Phrases/words that indicate severe, company-specific risk events.
_HIGH_SEVERITY_TERMS: tuple[str, ...] = (
    "fraud",
    "probe",
    "probes",
    "investigation",
    "default",
    "insolvency",
    "bankruptcy",
    "delisting",
    "delist",
    "raid",
    "raids",
    "show cause",
    "tax demand",
    "demand notice",
    "sebi ban",
    "trading ban",
    "banned",
)

_NEGATIONS: frozenset[str] = frozenset(
    {
        "no",
        "not",
        "never",
        "without",
        "fails",
        "fail",
        "failed",
        "unlikely",
        "nor",
        "cannot",
        "cant",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*")
_MAX_PHRASE_TOKENS = 3

_PHRASES: dict[str, float] = {
    **_POSITIVE_PHRASES,
    **{phrase: -weight for phrase, weight in _NEGATIVE_PHRASES.items()},
}
_WORDS: dict[str, float] = {
    **_POSITIVE_WORDS,
    **{word: -weight for word, weight in _NEGATIVE_WORDS.items()},
}
_HIGH_SEVERITY_SET: frozenset[str] = frozenset(_HIGH_SEVERITY_TERMS)


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(str(text or "").lower())


def _is_negated(tokens: list[str], index: int) -> bool:
    start = max(0, index - 2)
    for tok in tokens[start:index]:
        if tok in _NEGATIONS or tok.endswith("n't"):
            return True
    return False


def _scan(text: str) -> tuple[float, Optional[str]]:
    """Return `(raw_signed_weight, first_high_severity_term)` for a text."""
    tokens = _tokenize(text)
    total = 0.0
    severe_term: Optional[str] = None
    i = 0
    while i < len(tokens):
        matched_len = 0
        matched_weight = 0.0
        matched_term = ""
        for n in range(min(_MAX_PHRASE_TOKENS, len(tokens) - i), 1, -1):
            phrase = " ".join(tokens[i : i + n])
            if phrase in _PHRASES:
                matched_len = n
                matched_weight = _PHRASES[phrase]
                matched_term = phrase
                break
        if matched_len == 0:
            word = tokens[i]
            if word in _WORDS:
                matched_len = 1
                matched_weight = _WORDS[word]
                matched_term = word
        if matched_len:
            negated = _is_negated(tokens, i)
            weight = -matched_weight * 0.5 if negated else matched_weight
            total += weight
            if not negated and matched_weight < 0 and matched_term in _HIGH_SEVERITY_SET:
                if severe_term is None:
                    severe_term = matched_term
            i += matched_len
        else:
            i += 1
    return total, severe_term


def _label_from_score(score: float) -> str:
    if score >= 0.15:
        return "BULLISH"
    if score <= -0.15:
        return "BEARISH"
    return "NEUTRAL"


def score_headline(text: str) -> tuple[float, str]:
    """Score a single headline into `(sentiment in [-1, 1], label)`."""
    raw, _ = _scan(text)
    if raw == 0.0:
        return 0.0, "NEUTRAL"
    score = raw / (abs(raw) + 2.0)
    score = round(max(-1.0, min(1.0, score)), 4)
    return score, _label_from_score(score)


def detect_high_severity_negative(text: str) -> bool:
    """Return True when a headline carries an un-negated severe risk term."""
    _, severe = _scan(text)
    return severe is not None


def _coerce_utc(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = parsedate_to_datetime(raw)
            except (TypeError, ValueError, IndexError):
                return None
    else:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def aggregate_sentiment(
    items: Iterable[dict[str, Any]],
    *,
    now: Optional[datetime] = None,
    half_life_days: float = 5.0,
    max_age_days: float = 45.0,
) -> dict[str, Any]:
    """Recency-weighted average sentiment over scored news items.

    Each item needs `sentiment_score` and optionally `published_at`. Items older
    than `max_age_days` are ignored; items without a timestamp get a low weight.
    """
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    weighted_sum = 0.0
    weight_total = 0.0
    used = 0
    bullish = neutral = bearish = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            score = float(item.get("sentiment_score"))
        except (TypeError, ValueError):
            continue
        score = max(-1.0, min(1.0, score))
        label = str(item.get("sentiment_label") or _label_from_score(score)).upper()

        published = _coerce_utc(item.get("published_at"))
        if published is None:
            weight = 0.5
        else:
            age_days = (now_dt - published).total_seconds() / 86400.0
            if age_days > max_age_days:
                continue
            if age_days < 0:
                age_days = 0.0
            weight = 0.5 ** (age_days / max(half_life_days, 0.01))
        weighted_sum += score * weight
        weight_total += weight
        used += 1
        if label == "BULLISH":
            bullish += 1
        elif label == "BEARISH":
            bearish += 1
        else:
            neutral += 1

    if used == 0 or weight_total <= 0:
        return {
            "score": None,
            "label": "UNAVAILABLE",
            "count": 0,
            "bullish": 0,
            "bearish": 0,
            "neutral": 0,
        }
    agg = round(weighted_sum / weight_total, 4)
    return {
        "score": agg,
        "label": _label_from_score(agg),
        "count": used,
        "bullish": bullish,
        "bearish": bearish,
        "neutral": neutral,
    }
