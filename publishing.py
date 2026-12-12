"""Publishing: gates, idempotent enqueue, token handling. Upload itself runs in the worker."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import ConnectedChannel, GeneratedClip, PublishingJob, UserSettings
from app.security.crypto import TokenCipher
from app.services import jobcore as jc
from app.services.metadata import effective_duration, validate_for_upload, validate_video_type
from app.services.notify import log_event, notify
from app.services.rights import Rights
from app.services.rights_db import evaluate_and_record
from app.services.youtube import oauth


class PublishBlocked(Exception):
    """A gate refused publishing (rights, metadata, channel). The message is user-facing."""


class NeedsReconnect(Exception):
    pass


def idempotency_key(clip_id: int, channel_id: int) -> str:
    return f"clip-{clip_id}-channel-{channel_id}"


def check_gates(db: Session, clip: GeneratedClip, channel: ConnectedChannel, now: datetime) -> None:
    meta = clip.metadata_row
    if meta is None:
        raise PublishBlocked("Clip has no metadata yet")
    errs = validate_for_upload(meta.title, meta.description, meta.tags or [], meta.privacy)
    errs += validate_video_type(meta.video_type, effective_duration(clip.duration_seconds, meta.trim_start, meta.trim_end))
    if meta.scheduled_at and meta.scheduled_at <= now + timedelta(minutes=15):
        errs.append("Scheduled time must be at least 15 minutes in the future")
    if errs:
        raise PublishBlocked("; ".join(errs))
    if channel.token is None or channel.token.status != "ok":
        raise PublishBlocked("Channel needs to be reconnected (authorization missing or expired)")
    if clip.status != "Completed" or not clip.preview_url:
        raise PublishBlocked("Clip is not completed with a usable output")
    decision = evaluate_and_record(db, clip.job.video)
    if decision.status is not Rights.TRUE:
        raise PublishBlocked(f"Rights {decision.status.value}: {decision.reason}")


def enqueue_publish(db: Session, clip: GeneratedClip, channel: ConnectedChannel, trigger: str,
                    now: datetime) -> PublishingJob:
    """Idempotent: one publishing job per (clip, channel), enforced by a unique constraint and key.
    Returns the existing job if one already exists (no second upload is ever queued)."""
    existing = db.execute(select(PublishingJob).where(
        PublishingJob.clip_id == clip.id, PublishingJob.channel_id == channel.id)).scalars().first()
    if existing:
        return existing
    check_gates(db, clip, channel, now)
    job = PublishingJob(clip_id=clip.id, channel_id=channel.id, idempotency_key=idempotency_key(clip.id, channel.id),
                        trigger=trigger, status=jc.P_QUEUED, next_run_at=now)
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
    except IntegrityError:
        return db.execute(select(PublishingJob).where(
            PublishingJob.clip_id == clip.id, PublishingJob.channel_id == channel.id)).scalars().one()
    log_event(db, "publish_enqueued", {"clip_id": clip.id, "channel_id": channel.id, "trigger": trigger})
    return job


def validate_auto_publish_ready(db: Session, cfg: UserSettings) -> list[str]:
    """Requirements before Auto Publish may be switched ON."""
    problems = []
    if cfg.auto_publish_consented_at is None:
        problems.append("Explicit consent has not been recorded")
    if cfg.auto_publish_channel_id is None:
        problems.append("Choose the channel to publish to")
    else:
        ch = db.get(ConnectedChannel, cfg.auto_publish_channel_id)
        if ch is None or ch.token is None or ch.token.status != "ok":
            problems.append("The chosen channel is not connected/authorized")
    if cfg.default_visibility not in {"public", "unlisted", "private"}:
        problems.append("Default visibility is not set")
    if not (cfg.description_template or "").strip():
        problems.append("A metadata template is required (Settings > Metadata template)")
    return problems


def maybe_auto_publish(db: Session, clip: GeneratedClip, cfg: UserSettings, now: datetime) -> PublishingJob | None:
    """Called when a clip completes. Never runs unless Auto Publish is explicitly ON, not paused,
    and fully configured; never publishes FALSE/REVIEW (check_gates re-evaluates rights)."""
    if not cfg.auto_publish_enabled or cfg.auto_publish_paused:
        return None
    if validate_auto_publish_ready(db, cfg):
        return None
    channel = db.get(ConnectedChannel, cfg.auto_publish_channel_id)
    try:
        return enqueue_publish(db, clip, channel, "auto", now)
    except PublishBlocked as exc:
        notify(db, "upload_failed", f"Auto Publish skipped clip '{clip.title[:50]}': {exc}")
        log_event(db, "auto_publish_blocked", {"clip_id": clip.id, "reason": str(exc)}, level="warn")
        return None


def access_token_for(db: Session, channel: ConnectedChannel, settings: Settings, cipher: TokenCipher,
                     now: datetime, session=None) -> str:
    tok = channel.token
    if tok is None or tok.status != "ok":
        raise NeedsReconnect("Channel authorization missing or expired")
    if tok.access_token_enc and tok.expires_at and tok.expires_at > now + timedelta(seconds=60):
        return cipher.decrypt(tok.access_token_enc)
    try:
        new = oauth.refresh_access_token(settings.google_client_id, settings.google_client_secret,
                                         cipher.decrypt(tok.refresh_token_enc), session=session)
    except oauth.TokenRevoked as exc:
        tok.status = "needs_reconnect"
        notify(db, "oauth_expired", f"Authorization for channel '{channel.title}' expired. Reconnect it in Settings.")
        db.commit()
        raise NeedsReconnect("Refresh token rejected; reconnect the channel") from exc
    tok.access_token_enc = cipher.encrypt(new["access_token"])
    tok.expires_at = new["expires_at"]
    db.commit()
    return new["access_token"]


def retry_publish_manually(job: PublishingJob, now: datetime) -> None:
    if job.status not in (jc.P_FAILED, jc.P_BLOCKED):
        raise jc.InvalidTransition("Only failed or blocked publishing jobs can be retried")
    if job.youtube_video_id:
        raise jc.InvalidTransition("This clip already has a YouTube video id; it will not be uploaded again")
    jc.check_transition(jc.PUB_ALLOWED, job.status, jc.P_RETRY)
    job.status = jc.P_RETRY
    job.attempts = 0
    job.next_run_at = now
    job.error = None
