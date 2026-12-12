"""One-step job handlers. Each call advances a job a single step and commits, so a restart
resumes from persisted state."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import utcnow
from app.models import (
    ClipMetadata, ClippingJob, GeneratedClip, Niche, PublishedVideo, PublishingJob, UserSettings,
)
from app.security.crypto import TokenCipher
from app.services import jobcore as jc
from app.services import metadata as md
from app.services.clipping import set_status, youtube_url
from app.services.discovery import niche_keywords
from app.services.http import PermanentError, TransientError
from app.services.notify import log_event, notify
from app.services.providers.base import ClippingProvider
from app.services.publishing import (
    NeedsReconnect, access_token_for, maybe_auto_publish,
)
from app.services.quota import next_quota_reset
from app.services.rights import Rights
from app.services.rights_db import evaluate_and_record
from app.services.youtube import upload

log = logging.getLogger("clipflow.jobs")


# ------------------------------------------------------------------ clipping
def _schedule_clip_retry(job: ClippingJob, error: str, now: datetime, max_attempts: int) -> None:
    """Bounded retry with exponential backoff; gives up (Failed) after max_attempts."""
    job.attempts += 1
    job.last_error = error[:500]
    if jc.can_retry(job.attempts, max_attempts):
        set_status(job, jc.RETRY)
        job.next_run_at = jc.next_retry_at(now, job.attempts)
    else:
        set_status(job, jc.FAILED)
        job.next_run_at = None


def _save_clips(db: Session, job: ClippingJob, clips, cfg: UserSettings) -> list[GeneratedClip]:
    video = job.video
    niche = db.get(Niche, video.niche_id) if video.niche_id else None
    existing = {c.provider_clip_id: c for c in db.execute(
        select(GeneratedClip).where(GeneratedClip.job_id == job.id)).scalars()}
    saved = []
    for ref in clips:
        if not ref.preview_url:
            continue                      # never report a clip ready without usable output
        if ref.provider_clip_id in existing:
            saved.append(existing[ref.provider_clip_id])
            continue
        clip = GeneratedClip(job_id=job.id, provider_clip_id=ref.provider_clip_id, title=ref.title,
                             preview_url=ref.preview_url, thumbnail_url=ref.thumbnail_url or video.thumbnail_url,
                             duration_seconds=ref.duration_seconds, provider_score=ref.score)
        draft = md.generate(ref.title, video.title, video.channel_title, video.video_id,
                            niche.name if niche else "", niche_keywords(niche),
                            license_value=video.license, template=cfg.description_template)
        clip.metadata_row = ClipMetadata(
            title=draft.title, description=draft.description, hashtags=draft.hashtags, tags=draft.tags,
            category_id=cfg.default_category_id, privacy=cfg.default_visibility, made_for_kids=cfg.made_for_kids,
            video_type=md.default_video_type(ref.duration_seconds))
        db.add(clip)
        saved.append(clip)
    db.flush()
    return saved


def step_clipping_job(db: Session, job: ClippingJob, registry: dict[str, ClippingProvider],
                      settings: Settings, cfg: UserSettings, now: datetime) -> None:
    provider = registry.get(job.provider_slug)
    max_attempts = settings.max_job_attempts
    poll_every = timedelta(seconds=settings.poll_interval_seconds)
    try:
        if provider is None or not provider.can_auto_clip():
            raise PermanentError("Provider is not available for automatic clipping")

        if not job.provider_job_id:
            # Defense in depth: the gate is re-run immediately before anything leaves the system.
            decision = evaluate_and_record(db, job.video)
            if decision.status is not Rights.TRUE:
                set_status(job, jc.REJECTED)
                job.last_error = f"Rights {decision.status.value}: {decision.reason}"
                notify(db, "rights_rejected", f"Clipping stopped for '{job.video.title[:60]}': {decision.reason}")
                job.locked_until, job.next_run_at = None, None
                db.commit()
                return
            res = provider.submit(youtube_url(job.video.video_id), job.options or {})
            job.provider_job_id, job.provider_state = res.job_id, res.state
            set_status(job, jc.SUBMITTED)
            job.attempts = 0
            job.next_run_at = now + poll_every
            db.commit()      # persist the provider job id immediately (avoid paying twice)
        else:
            out = provider.poll(job.provider_job_id, job.provider_state or {})
            if out.new_state is not None:
                job.provider_state = out.new_state
            if out.state == "completed":
                clips = _save_clips(db, job, out.clips, cfg)
                if not clips:
                    raise PermanentError("Provider reported completion but returned no usable clip output")
                set_status(job, jc.COMPLETED)
                job.next_run_at = None
                notify(db, "clip_complete", f"{len(clips)} clip(s) ready for '{job.video.title[:60]}'")
                for clip in clips:
                    maybe_auto_publish(db, clip, cfg, now)
            elif out.state == "failed":
                set_status(job, jc.FAILED)
                job.last_error = out.error or "Provider reported failure"
                job.next_run_at = None
                notify(db, "clip_failed", f"Clipping failed for '{job.video.title[:60]}': {job.last_error}")
            else:
                if now - job.created_at > timedelta(hours=settings.clip_processing_timeout_hours):
                    set_status(job, jc.FAILED)
                    job.last_error = "Timed out waiting for the provider"
                    job.next_run_at = None
                    notify(db, "clip_failed", f"Clipping timed out for '{job.video.title[:60]}'")
                else:
                    set_status(job, jc.PROCESSING)
                    job.attempts = 0
                    job.next_run_at = now + poll_every
        job.locked_until = None
        db.commit()
    except TransientError as exc:
        db.rollback()
        job = db.get(ClippingJob, job.id)
        _schedule_clip_retry(job, str(exc), now, max_attempts)
        if job.status == jc.FAILED:
            notify(db, "clip_failed", f"Clipping failed after retries: {job.last_error}")
        job.locked_until = None
        db.commit()
    except PermanentError as exc:
        db.rollback()
        job = db.get(ClippingJob, job.id)
        if job.status != jc.FAILED:
            set_status(job, jc.FAILED)
        job.last_error = str(exc)[:500]
        job.next_run_at, job.locked_until = None, None
        notify(db, "clip_failed", f"Clipping failed: {job.last_error}")
        db.commit()


# ---------------------------------------------------------------- publishing
def _fail(db, job, error, notify_msg=None):
    jc.check_transition(jc.PUB_ALLOWED, job.status, jc.P_FAILED)
    job.status, job.error = jc.P_FAILED, error[:500]
    job.next_run_at = job.locked_until = None
    notify(db, "upload_failed", notify_msg or f"Upload failed: {job.error}")
    db.commit()


def step_publish_job(db: Session, job: PublishingJob, registry: dict[str, ClippingProvider],
                     settings: Settings, cipher: TokenCipher, now: datetime, session=None) -> None:
    clip: GeneratedClip = job.clip
    meta = clip.metadata_row
    video = clip.job.video

    if job.youtube_video_id:             # already uploaded: just finish bookkeeping, never re-upload
        _finish_published(db, job, meta)
        return

    # Rights gate re-checked right before any bytes are sent.
    decision = evaluate_and_record(db, video)
    if decision.status is not Rights.TRUE:
        if job.status != jc.P_BLOCKED:
            jc.check_transition(jc.PUB_ALLOWED, job.status, jc.P_BLOCKED)
        job.status = jc.P_BLOCKED
        job.error = f"Rights {decision.status.value}: {decision.reason}"
        job.locked_until = job.next_run_at = None
        notify(db, "upload_failed", f"Publishing blocked for '{meta.title[:50]}': {decision.reason}")
        db.commit()
        return

    path = os.path.join(settings.data_dir, "uploads", f"pub{job.id}.mp4")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    resuming = bool(job.upload_session_uri)
    try:
        token = access_token_for(db, job.channel, settings, cipher, now)
        if job.status != jc.P_UPLOADING:
            jc.check_transition(jc.PUB_ALLOWED, job.status, jc.P_UPLOADING)
            job.status = jc.P_UPLOADING
        job.error = None
        db.commit()

        if resuming and not os.path.exists(path):
            # Session exists but the local file is gone: we cannot verify what YouTube received.
            _fail(db, job, "Upload state lost after a restart. Check the channel for an existing upload "
                           "before retrying, to avoid a duplicate.")
            return
        if not resuming:
            provider = registry.get(clip.job.provider_slug)
            url = None
            if provider is not None:
                url = provider.refresh_clip_url(clip.job.provider_job_id, clip.job.provider_state or {},
                                                clip.provider_clip_id)
            url = url or clip.preview_url
            size = upload.download_to_file(url, path)
            if meta.trim_start is not None or meta.trim_end is not None:
                from app.services import editing
                trimmed = path + ".trim.mp4"
                editing.trim(path, trimmed, meta.trim_start or 0.0, meta.trim_end)
                os.replace(trimmed, path)
                size = os.path.getsize(path)
            resource = upload.build_video_resource(
                meta.title, md.with_shorts_marker(meta.description, meta.video_type), (meta.tags or []),
                meta.category_id, meta.privacy,
                meta.made_for_kids, meta.scheduled_at.strftime("%Y-%m-%dT%H:%M:%SZ") if meta.scheduled_at else None)
            job.upload_session_uri = upload.start_session(token, resource, size)
            db.commit()

        last = {"pct": -10}

        def progress(done: int, total: int) -> None:
            pct = int(done * 100 / total) if total else 0
            if pct - last["pct"] >= 5 or pct == 100:
                last["pct"] = pct
                job.progress_pct = pct
                job.locked_until = utcnow() + timedelta(minutes=15)   # keep the lock while bytes flow
                db.commit()

        body = upload.upload_file(token, job.upload_session_uri, path, progress=progress, resume_existing=resuming)
        job.youtube_video_id = body["id"]
        db.commit()                       # record the confirmed video id before anything else
        _finish_published(db, job, meta)
        _cleanup(path)

    except NeedsReconnect as exc:
        db.rollback()
        job = db.get(PublishingJob, job.id)
        _fail(db, job, str(exc), "Upload failed: channel authorization expired. Reconnect the channel, then retry.")
    except upload.QuotaExhausted:
        db.rollback()
        job = db.get(PublishingJob, job.id)
        job.attempts += 1
        notify(db, "quota_exhausted", "YouTube upload quota exhausted. The upload will retry after the quota resets.")
        if jc.can_retry(job.attempts, settings.max_job_attempts):
            job.status, job.next_run_at = jc.P_RETRY, next_quota_reset(now) + timedelta(minutes=5)
            job.error, job.locked_until = "Upload quota exhausted; retry scheduled", None
            db.commit()
        else:
            _fail(db, job, "Upload quota exhausted repeatedly")
    except TransientError as exc:
        db.rollback()
        job = db.get(PublishingJob, job.id)
        job.attempts += 1
        job.error = str(exc)[:500]
        if jc.can_retry(job.attempts, settings.max_job_attempts):
            job.status, job.next_run_at, job.locked_until = jc.P_RETRY, jc.next_retry_at(now, job.attempts), None
            db.commit()
        else:
            _fail(db, job, job.error)
            _cleanup(path)
    except PermanentError as exc:
        db.rollback()
        job = db.get(PublishingJob, job.id)
        if "expired" in str(exc) and not job.youtube_video_id:
            # Session expired before completion: safe to start a fresh upload.
            job.upload_session_uri = None
            job.attempts += 1
            if jc.can_retry(job.attempts, settings.max_job_attempts):
                job.status, job.next_run_at, job.locked_until = jc.P_RETRY, jc.next_retry_at(now, job.attempts), None
                db.commit()
                return
        _fail(db, job, str(exc))
        _cleanup(path)


def _finish_published(db: Session, job: PublishingJob, meta: ClipMetadata) -> None:
    exists = db.execute(select(PublishedVideo).where(PublishedVideo.publishing_job_id == job.id)).scalars().first()
    if not exists:
        db.add(PublishedVideo(publishing_job_id=job.id, youtube_video_id=job.youtube_video_id,
                              channel_id=job.channel_id, title=meta.title[:100],
                              url=f"https://www.youtube.com/watch?v={job.youtube_video_id}"))
    job.status, job.progress_pct = jc.P_PUBLISHED, 100
    job.next_run_at = job.locked_until = None
    job.error = None
    notify(db, "upload_complete", f"Published '{meta.title[:60]}': https://www.youtube.com/watch?v={job.youtube_video_id}")
    log_event(db, "published", {"job_id": job.id, "youtube_video_id": job.youtube_video_id})
    db.commit()


def _cleanup(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass
