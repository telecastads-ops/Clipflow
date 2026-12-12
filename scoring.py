"""Transparent, deterministic trend and relevance scoring.

All scores are COMPARATIVE analytics inside the current candidate set. They are not a
probability of virality and not a forecast of future views.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import datetime

DEFAULT_RELEVANCE_THRESHOLD = 70.0
RECENCY_HALF_LIFE_HOURS = 72.0
MIN_VIEWS_FOR_ENGAGEMENT = 100
GREEN_MIN = 66.0
YELLOW_MIN = 33.0

_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Weights:
    keyword: float = 0.35
    recency: float = 0.15
    velocity: float = 0.30
    engagement: float = 0.20

    def as_dict(self) -> dict[str, float]:
        return {
            "keyword": self.keyword,
            "recency": self.recency,
            "velocity": self.velocity,
            "engagement": self.engagement,
        }

    @staticmethod
    def from_dict(d: dict | None) -> "Weights":
        base = Weights()
        if not d:
            return base
        vals = {}
        for k in ("keyword", "recency", "velocity", "engagement"):
            v = d.get(k, getattr(base, k))
            if not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"weight {k} must be a non-negative number")
            vals[k] = float(v)
        if sum(vals.values()) <= 0:
            raise ValueError("at least one weight must be positive")
        return Weights(**vals)


@dataclass
class VideoMetrics:
    video_id: str
    title: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    published_at: datetime | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None


@dataclass
class ScoreResult:
    video_id: str
    relevance: float
    views_per_hour: float | None
    engagement_rate: float | None
    recency: float | None
    velocity_score: float | None
    engagement_score: float | None
    trend_score: float | None
    band: str
    meets_relevance: bool
    explanation: dict


def tokens(text: str) -> list[str]:
    return _TOKEN.findall((text or "").lower())


def age_hours(published_at: datetime | None, now: datetime) -> float | None:
    if published_at is None:
        return None
    return max((now - published_at).total_seconds() / 3600.0, 0.0)


def views_per_hour(views: int | None, published_at: datetime | None, now: datetime) -> float | None:
    """Views divided by age. Age is floored at 1 hour so brand-new videos do not explode."""
    if views is None or published_at is None:
        return None
    age = age_hours(published_at, now)
    return views / max(age, 1.0)


def engagement_rate(views: int | None, likes: int | None, comments: int | None) -> float | None:
    """(likes + comments) / views, only when views are large enough to be meaningful
    and at least one of likes/comments is actually available."""
    if views is None or views < MIN_VIEWS_FOR_ENGAGEMENT:
        return None
    if likes is None and comments is None:
        return None
    return ((likes or 0) + (comments or 0)) / views


def recency_score(published_at: datetime | None, now: datetime) -> float | None:
    age = age_hours(published_at, now)
    if age is None:
        return None
    return 100.0 * math.pow(0.5, age / RECENCY_HALF_LIFE_HOURS)


def keyword_relevance(
    title: str, description: str, tags: list[str], keywords: list[str], niche_name: str = ""
) -> tuple[float, dict]:
    """0-100 relevance of a video to a niche's keywords.

    Per keyword: exact phrase in title = 100; all tokens in title = 90; all tokens in
    title+description+tags = 75; otherwise 60 * fraction of tokens found in title (max 55).
    Final = best keyword score + 5 per additional keyword that scores >= 75 (cap 100).
    """
    title_l = (title or "").lower()
    t_tokens = set(tokens(title))
    all_tokens = t_tokens | set(tokens(description)) | set(tokens(" ".join(tags or [])))
    kws = [k for k in keywords if k and k.strip()]
    if niche_name and niche_name.strip():
        kws = kws + [niche_name]
    per_kw: dict[str, float] = {}
    for kw in kws:
        k_tokens = tokens(kw)
        if not k_tokens:
            continue
        phrase = " ".join(k_tokens)
        if re.search(r"\b" + re.escape(phrase) + r"\b", " ".join(tokens(title_l))):
            s = 100.0
        elif all(t in t_tokens for t in k_tokens):
            s = 90.0
        elif all(t in all_tokens for t in k_tokens):
            s = 75.0
        else:
            frac = sum(1 for t in k_tokens if t in t_tokens) / len(k_tokens)
            s = min(55.0, 60.0 * frac)
        per_kw[kw] = s
    if not per_kw:
        return 0.0, {"matched": {}}
    ordered = sorted(per_kw.values(), reverse=True)
    bonus = 5.0 * sum(1 for s in ordered[1:] if s >= 75.0)
    score = min(100.0, ordered[0] + bonus)
    return score, {"matched": {k: v for k, v in per_kw.items() if v >= 55.0}}


def percentile_rank(value: float, population: list[float]) -> float:
    """0-100: share of the population strictly below the value (ties count half)."""
    if len(population) < 2:
        return 50.0
    below = sum(1 for p in population if p < value)
    equal = sum(1 for p in population if p == value)
    return 100.0 * (below + 0.5 * (equal - 1 if equal else 0)) / (len(population) - 1)


def band(score: float | None) -> str:
    if score is None:
        return "unavailable"
    if score >= GREEN_MIN:
        return "green"
    if score >= YELLOW_MIN:
        return "yellow"
    return "red"


def score_cohort(
    videos: list[VideoMetrics],
    keywords: list[str],
    niche_name: str,
    now: datetime,
    weights: Weights | None = None,
    relevance_threshold: float = DEFAULT_RELEVANCE_THRESHOLD,
) -> list[ScoreResult]:
    """Score a candidate set. Velocity and engagement are ranked WITHIN the cohort using
    age-normalised views/hour, so old lifetime views are never compared with fresh ones."""
    w = weights or Weights()
    vph = {v.video_id: views_per_hour(v.views, v.published_at, now) for v in videos}
    eng = {v.video_id: engagement_rate(v.views, v.likes, v.comments) for v in videos}
    vph_pop = [x for x in vph.values() if x is not None]
    eng_pop = [x for x in eng.values() if x is not None]

    results: list[ScoreResult] = []
    for v in videos:
        rel, rel_detail = keyword_relevance(v.title, v.description, v.tags, keywords, niche_name)
        rec = recency_score(v.published_at, now)
        vel = percentile_rank(vph[v.video_id], vph_pop) if vph[v.video_id] is not None else None
        eng_s = percentile_rank(eng[v.video_id], eng_pop) if eng[v.video_id] is not None else None
        components = {"keyword": rel, "recency": rec, "velocity": vel, "engagement": eng_s}
        wd = w.as_dict()
        avail = {k: val for k, val in components.items() if val is not None and wd[k] > 0}
        total_w = sum(wd[k] for k in avail)
        trend = sum(avail[k] * wd[k] for k in avail) / total_w if total_w > 0 else None
        results.append(
            ScoreResult(
                video_id=v.video_id,
                relevance=round(rel, 1),
                views_per_hour=None if vph[v.video_id] is None else round(vph[v.video_id], 2),
                engagement_rate=None if eng[v.video_id] is None else round(eng[v.video_id], 4),
                recency=None if rec is None else round(rec, 1),
                velocity_score=None if vel is None else round(vel, 1),
                engagement_score=None if eng_s is None else round(eng_s, 1),
                trend_score=None if trend is None else round(trend, 1),
                band=band(trend),
                meets_relevance=rel >= relevance_threshold,
                explanation={
                    "components": {k: (None if val is None else round(val, 1)) for k, val in components.items()},
                    "weights_used": {k: wd[k] for k in avail},
                    "missing": [k for k, val in components.items() if val is None],
                    **rel_detail,
                    "note": "Comparative score within this result set; not a virality probability or view forecast.",
                },
            )
        )
    return results


def delta_pct(previous: float | None, current: float | None) -> float | None:
    """Percent change between two stored snapshot values; None if not computable."""
    if previous is None or current is None or previous == 0:
        return None
    return (current - previous) / previous * 100.0
