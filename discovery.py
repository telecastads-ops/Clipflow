"""Niche/keyword discovery using ONLY the YouTube Data API (keyword search + video statistics).
This is keyword discovery with filters and ranking; it is not YouTube's Trending feed."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DiscoveredVideo, Niche, TrendSnapshot, UserSettings
from app.services import scoring
from app.services.rights_db import evaluate_and_record
from app.services.youtube.api import QuotaExceeded, VideoInfo, YouTubeData


@dataclass
class DiscoveryResult:
    videos: list[DiscoveredVideo] = field(default_factory=list)
    searched_keywords: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def niche_keywords(niche: Niche | None) -> list[str]:
    return [k.keyword for k in niche.keywords] if niche else []


def run_discovery(
    db: Session, yt: YouTubeData, cfg: UserSettings, now: datetime, niche: Niche | None = None,
    keyword: str | None = None, keywords: list[str] | None = None, max_keywords: int = 3,
    recency_days: int = 30, creative_commons_only: bool = False, snapshot_time: datetime | None = None,
) -> DiscoveryResult:
    """Search -> fetch stats -> score -> store -> rights-evaluate -> snapshot."""
    result = DiscoveryResult()
    all_kw = niche_keywords(niche)
    if keyword:
        to_search = [keyword.strip()]
    elif keywords:
        to_search = [k for k in keywords if k in all_kw][:max_keywords] or keywords[:max_keywords]
    else:
        to_search = all_kw[:max_keywords]
    if not to_search:
        result.errors.append("No keywords to search. Pick a niche with keywords or type a keyword.")
        return result

    found: dict[str, str] = {}          # video_id -> keyword that found it
    for kw in to_search:
        try:
            ids = yt.search(kw, max_results=cfg.search_results_per_query,
                            published_after=now - timedelta(days=recency_days),
                            creative_commons_only=creative_commons_only, order="viewCount")
        except QuotaExceeded as exc:
            result.errors.append(f"{exc}. Remaining keywords were not searched.")
            break
        result.searched_keywords.append(kw)
        for vid in ids:
            found.setdefault(vid, kw)
    if not found:
        return result

    infos: list[VideoInfo] = yt.videos(list(found))
    weights = scoring.Weights.from_dict(cfg.weights)
    relevance_keywords = list(dict.fromkeys(all_kw + ([keyword] if keyword else [])))
    metrics = [scoring.VideoMetrics(i.video_id, i.title, i.description, i.tags, i.published_at,
                                    i.views, i.likes, i.comments) for i in infos]
    scored = {s.video_id: s for s in scoring.score_cohort(
        metrics, relevance_keywords, niche.name if niche else "", now, weights, cfg.relevance_threshold)}

    existing = {v.video_id: v for v in db.execute(
        select(DiscoveredVideo).where(DiscoveredVideo.video_id.in_(list(found)))).scalars()}
    rows: list[DiscoveredVideo] = []
    for info in infos:
        sc = scored[info.video_id]
        row = existing.get(info.video_id) or DiscoveredVideo(video_id=info.video_id, title=info.title)
        row.title, row.description = info.title, info.description[:5000]
        row.channel_id, row.channel_title = info.channel_id, info.channel_title
        row.published_at, row.duration_seconds = info.published_at, info.duration_seconds
        row.views, row.likes, row.comments = info.views, info.likes, info.comments
        row.thumbnail_url, row.license, row.tags = info.thumbnail_url, info.license, info.tags
        row.niche_id = niche.id if niche else row.niche_id
        row.search_keyword = found[info.video_id]
        row.views_per_hour, row.engagement_rate = sc.views_per_hour, sc.engagement_rate
        row.relevance, row.trend_score, row.score_explanation = sc.relevance, sc.trend_score, sc.explanation
        row.fetched_at = now
        db.add(row)
        db.flush()
        evaluate_and_record(db, row)
        rows.append(row)

    if niche:
        snap_at = snapshot_time or now
        for kw in result.searched_keywords:
            group = [r for r in rows if r.search_keyword == kw]
            if not group:
                continue
            vph = [r.views_per_hour for r in group if r.views_per_hour is not None]
            eng = [r.engagement_rate for r in group if r.engagement_rate is not None]
            ts = [r.trend_score for r in group if r.trend_score is not None]
            fresh = sum(1 for r in group if r.published_at and now - r.published_at <= timedelta(hours=24))
            already = db.execute(select(TrendSnapshot).where(
                TrendSnapshot.niche_id == niche.id, TrendSnapshot.keyword == kw,
                TrendSnapshot.captured_at == snap_at)).scalars().first()
            if already:
                continue
            db.add(TrendSnapshot(niche_id=niche.id, keyword=kw, captured_at=snap_at, video_count=len(group),
                                 avg_views_per_hour=mean(vph) if vph else None,
                                 avg_engagement_rate=mean(eng) if eng else None,
                                 avg_trend_score=mean(ts) if ts else None, new_uploads_24h=fresh))
    result.videos = sorted(rows, key=lambda r: (r.trend_score or -1), reverse=True)
    return result


def serialize_video(v: DiscoveredVideo, threshold: float) -> dict:
    return {
        "id": v.id, "video_id": v.video_id, "url": f"https://www.youtube.com/watch?v={v.video_id}",
        "title": v.title, "channel_title": v.channel_title, "thumbnail_url": v.thumbnail_url,
        "published_at": v.published_at.isoformat() if v.published_at else None,
        "duration_seconds": v.duration_seconds, "views": v.views, "likes": v.likes, "comments": v.comments,
        "views_per_hour": v.views_per_hour, "engagement_rate": v.engagement_rate,
        "relevance": v.relevance, "trend_score": v.trend_score, "meets_relevance": (v.relevance or 0) >= threshold,
        "band": scoring.band(v.trend_score), "explanation": v.score_explanation,
        "license": v.license, "rights_status": v.rights_status, "rights_reason": v.rights_reason,
        "search_keyword": v.search_keyword,
    }
