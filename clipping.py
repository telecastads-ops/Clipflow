"""Clipping job creation (rights + relevance + provider gates) and automatic candidate replacement."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClippingJob, DiscoveredVideo, Niche, UserSettings
from app.services import jobcore as jc
from app.services.notify import log_event, notify
from app.services.providers.base import ClippingProvider
from app.services.rights import Rights, pick_eligible
from app.services.rights_db import evaluate_and_record


class ProviderUnavailable(Exception):
    pass


def youtube_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def set_status(job: ClippingJob, new: str) -> None:
    jc.check_transition(jc.CLIP_ALLOWED, job.status, new)
    job.status = new


def _existing_active_job(db: Session, video_pk: int, slug: str) -> ClippingJob | None:
    return db.execute(select(ClippingJob).where(
        ClippingJob.video_id == video_pk, ClippingJob.provider_slug == slug,
        ClippingJob.status.notin_([jc.REJECTED, jc.FAILED]))).scalars().first()


def start_job(db: Session, video: DiscoveredVideo, provider: ClippingProvider, cfg: UserSettings,
              now: datetime, options: dict | None = None) -> ClippingJob:
    """Selected -> Checking Rights -> Rejected | Ready. Raises ProviderUnavailable (no job created)
    when the provider has no usable, verified API integration - never simulates success."""
    if not provider.can_auto_clip():
        raise ProviderUnavailable(
            f"{provider.name}: {provider.integration_status()}. Automatic clipping is unavailable; "
            f"use the provider's website manually ({provider.website})."
        )
    existing = _existing_active_job(db, video.id, provider.slug)
    if existing:
        return existing

    opts = {"max_clip_count": cfg.max_clips_per_job, **(options or {})}
    job = ClippingJob(video_id=video.id, provider_slug=provider.slug, status=jc.SELECTED, options=opts)
    db.add(job)
    db.flush()
    set_status(job, jc.CHECKING)

    decision = evaluate_and_record(db, video)
    if decision.status is not Rights.TRUE:
        set_status(job, jc.REJECTED)
        job.last_error = f"Rights {decision.status.value}: {decision.reason}"
        notify(db, "rights_rejected", f"'{video.title[:60]}' rejected ({decision.status.value}): {decision.reason}")
        log_event(db, "clip_rejected_rights", {"video_id": video.video_id, "rule": decision.rule})
        db.flush()
        return job

    if (video.relevance or 0) < cfg.relevance_threshold:
        set_status(job, jc.REJECTED)
        job.last_error = f"Niche relevance {video.relevance} is below the threshold {cfg.relevance_threshold}"
        db.flush()
        return job

    set_status(job, jc.READY)
    job.next_run_at = now
    log_event(db, "clip_job_ready", {"job_id": job.id, "video_id": video.video_id, "provider": provider.slug})
    db.flush()
    return job


@dataclass
class AutoPickOutcome:
    job: ClippingJob | None
    checked: int
    rejected: int
    message: str


def auto_pick_and_start(db: Session, cfg: UserSettings, niche: Niche, provider: ClippingProvider,
                        now: datetime) -> AutoPickOutcome:
    """Walk the stored, ranked candidates for the niche; accept TRUE only; skip FALSE/REVIEW up to
    cfg.max_candidates. If nothing qualifies: 'No eligible video found'."""
    cands = db.execute(
        select(DiscoveredVideo).where(DiscoveredVideo.niche_id == niche.id,
                                      DiscoveredVideo.relevance >= cfg.relevance_threshold)
        .order_by(DiscoveredVideo.trend_score.desc().nulls_last())
    ).scalars().all()
    cands = [c for c in cands if _existing_active_job(db, c.id, provider.slug) is None]
    pick = pick_eligible(cands, lambda v: evaluate_and_record(db, v), cfg.max_candidates)
    if pick.chosen is None:
        if pick.rejected:
            notify(db, "rights_rejected", f"{len(pick.rejected)} candidate(s) rejected by the rights gate; none eligible.")
        db.flush()
        return AutoPickOutcome(None, pick.checked, len(pick.rejected), pick.message)
    job = start_job(db, pick.chosen, provider, cfg, now)
    return AutoPickOutcome(job, pick.checked, len(pick.rejected), "ok")


def retry_job_manually(job: ClippingJob, now: datetime) -> None:
    if job.status != jc.FAILED:
        raise jc.InvalidTransition("Only failed jobs can be retried")
    set_status(job, jc.RETRY)
    job.attempts = 0
    job.next_run_at = now
    job.last_error = None
