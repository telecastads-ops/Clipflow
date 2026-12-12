"""ClipFlow web API. Run: uvicorn app.main:app"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import requests
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db, get_engine, utcnow
from app.models import (
    ClippingJob, ClipMetadata, ConnectedChannel, GeneratedClip, Niche, OAuthToken, PerformanceSnapshot,
    PublishingJob, PublishedVideo, TrendSnapshot, User, UserSettings,
)
from app.security import session as sec
from app.security.crypto import TokenCipher
from app.security.passwords import hash_password, verify_password
from app.security.ratelimit import RateLimiter
from app.security.redact import configure_logging
from app.seed import ensure_settings, seed_niches, sync_providers
from app.services import jobcore as jc
from app.services import metadata as md
from app.services import quota
from app.services import scoring
from app.services.clipping import ProviderUnavailable, retry_job_manually, start_job
from app.services.discovery import run_discovery, serialize_video
from app.services.providers.registry import build_registry, describe
from app.services.publishing import PublishBlocked, enqueue_publish, retry_publish_manually, validate_auto_publish_ready
from app.services.rights_db import add_evidence
from app.services.youtube import oauth
from app.services.youtube.api import QuotaExceeded, YouTubeData
from app.services.http import PermanentError

app = FastAPI(title="ClipFlow API", version="0.2.0")
_login_limit = RateLimiter(10, 300)
_api_limit = RateLimiter(120, 60)


@app.on_event("startup")
def _startup():
    configure_logging()
    s = get_settings()
    from app.db import session_scope
    with session_scope() as db:
        seed_niches(db)
        sync_providers(db, s)


app.add_middleware(
    CORSMiddleware, allow_origins=[get_settings().frontend_origin], allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["content-type", sec.CSRF_HEADER],
)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    client = request.client.host if request.client else "?"
    if request.url.path.startswith("/api/") and not _api_limit.allow(client):
        return Response("Too many requests", status_code=429)
    if request.url.path.startswith("/api/") and request.method not in sec.SAFE_METHODS:
        if not sec.csrf_ok(request.method, request.cookies.get(sec.CSRF_COOKIE), request.headers.get(sec.CSRF_HEADER)):
            return Response("CSRF check failed", status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


# ------------------------------------------------------------------ auth
def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = sec.read_session(get_settings().secret_key, request.cookies.get(sec.SESSION_COOKIE))
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Sign in required")
    return user


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=200)


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    s = get_settings()
    client = request.client.host if request.client else "?"
    if not _login_limit.allow(client):
        raise HTTPException(429, "Too many sign-in attempts; wait a few minutes")
    if not s.owner_email or not s.owner_password:
        raise HTTPException(503, "OWNER_EMAIL and OWNER_PASSWORD are not configured")
    user = db.execute(select(User).where(User.email == body.email.lower())).scalar_one_or_none()
    if user is None and body.email.lower() == s.owner_email.lower():
        user = User(email=s.owner_email.lower(), password_hash=hash_password(s.owner_password))
        db.add(user)
        db.commit()
        ensure_settings(db, user.id)
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    response.set_cookie(sec.SESSION_COOKIE, sec.make_session(s.secret_key, user.id), httponly=True,
                        secure=s.cookie_secure, samesite=s.cookie_samesite, max_age=sec.SESSION_MAX_AGE)
    response.set_cookie(sec.CSRF_COOKIE, sec.new_csrf_token(), httponly=False,
                        secure=s.cookie_secure, samesite=s.cookie_samesite, max_age=sec.SESSION_MAX_AGE)
    return {"ok": True}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(sec.SESSION_COOKIE)
    response.delete_cookie(sec.CSRF_COOKIE)
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user)):
    return {"email": user.email}


# ------------------------------------------------------------------ health
@app.get("/api/health")
def health():
    """Liveness plus database reachability. No secrets or config values are returned."""
    db_ok = True
    try:
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "unreachable",
            "time_utc": utcnow().isoformat()}


@app.get("/api/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = get_settings()
    cfg = ensure_settings(db, user.id)
    now = utcnow()
    from app.jobs.sync import get_state
    st = get_state(db)
    return {
        "youtube_api": "API key configured" if s.youtube_api_key else "Not connected",
        "oauth": "Client configured" if s.google_client_id else "Not connected",
        "channels": db.execute(select(ConnectedChannel)).scalars().count() if False else
                    len(db.execute(select(ConnectedChannel.id)).all()),
        "auto_publish": {"enabled": cfg.auto_publish_enabled, "paused": cfg.auto_publish_paused,
                         "blockers": validate_auto_publish_ready(db, cfg) if cfg.auto_publish_enabled else []},
        "last_sync_utc": st.last_run_at.isoformat() if st.last_run_at else None,
        "last_sync_status": st.last_status,
        "last_sync_message": st.last_message,
        "quota": quota.summary(db, now, cfg.daily_search_budget),
        "providers": [describe(p) for p in build_registry(s).values()],
    }


# ------------------------------------------------------------------ settings & niches
@app.get("/api/niches")
def list_niches(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Niche).order_by(Niche.sort_order)).scalars().all()
    return [{"id": n.id, "name": n.name, "category": n.category, "keywords": [k.keyword for k in n.keywords]} for n in rows]


class NicheIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    keywords: list[str] = Field(default_factory=list, max_length=50)


@app.post("/api/niches")
def create_niche(body: NicheIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    n = Niche(name=body.name.strip(), category="Custom")
    from app.models import NicheKeyword
    n.keywords = [NicheKeyword(keyword=k.strip()[:120]) for k in body.keywords if k.strip()]
    db.add(n)
    db.commit()
    return {"id": n.id}


class SettingsIn(BaseModel):
    selected_niche_id: int | None = None
    relevance_threshold: float | None = Field(default=None, ge=0, le=100)
    weights: dict | None = None
    search_results_per_query: int | None = Field(default=None, ge=1, le=50)
    max_candidates: int | None = Field(default=None, ge=1, le=50)
    daily_search_budget: int | None = Field(default=None, ge=1, le=100)
    default_visibility: str | None = Field(default=None, pattern="^(public|unlisted|private)$")
    description_template: str | None = Field(default=None, max_length=2000)
    max_clips_per_job: int | None = Field(default=None, ge=1, le=10)
    made_for_kids: bool | None = None


@app.get("/api/settings")
def get_user_settings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = ensure_settings(db, user.id)
    return {
        "selected_niche_id": c.selected_niche_id, "relevance_threshold": c.relevance_threshold,
        "weights": scoring.Weights.from_dict(c.weights).as_dict(),
        "search_results_per_query": c.search_results_per_query, "max_candidates": c.max_candidates,
        "daily_search_budget": c.daily_search_budget, "default_visibility": c.default_visibility,
        "description_template": c.description_template, "max_clips_per_job": c.max_clips_per_job,
        "made_for_kids": c.made_for_kids, "auto_publish_enabled": c.auto_publish_enabled,
        "auto_publish_paused": c.auto_publish_paused,
        "auto_publish_channel_id": c.auto_publish_channel_id,
        "auto_publish_consented_at": c.auto_publish_consented_at.isoformat() if c.auto_publish_consented_at else None,
    }


@app.patch("/api/settings")
def update_settings(body: SettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = ensure_settings(db, user.id)
    data = body.model_dump(exclude_none=True)
    if "weights" in data:
        try:
            data["weights"] = scoring.Weights.from_dict(data["weights"]).as_dict()
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    for k, v in data.items():
        setattr(c, k, v)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ discovery
class DiscoverIn(BaseModel):
    niche_id: int | None = None
    keyword: str | None = Field(default=None, max_length=120)
    creative_commons_only: bool = False


def _yt_client(db: Session, cfg: UserSettings) -> YouTubeData:
    s = get_settings()
    if not s.youtube_api_key:
        raise HTTPException(503, "YouTube API key is not configured (Not connected)")
    on_call, allow = quota.hooks(db, utcnow, cfg.daily_search_budget)
    return YouTubeData(s.youtube_api_key, session=requests.Session(), on_call=on_call, allow_call=allow)


@app.post("/api/discovery/search")
def discover(body: DiscoverIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    cfg = ensure_settings(db, user.id)
    niche = db.get(Niche, body.niche_id) if body.niche_id else None
    if body.niche_id and niche is None:
        raise HTTPException(404, "Niche not found")
    if not niche and not body.keyword:
        raise HTTPException(422, "Choose a niche or enter a keyword")
    yt = _yt_client(db, cfg)
    try:
        res = run_discovery(db, yt, cfg, utcnow(), niche=niche, keyword=body.keyword,
                            creative_commons_only=body.creative_commons_only)
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc))
    db.commit()
    return {"searched": res.searched_keywords, "errors": res.errors,
            "videos": [serialize_video(v, cfg.relevance_threshold) for v in res.videos]}


@app.get("/api/discovery/videos")
def list_videos(niche_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models import DiscoveredVideo
    cfg = ensure_settings(db, user.id)
    q = select(DiscoveredVideo).order_by(DiscoveredVideo.trend_score.desc().nulls_last()).limit(100)
    if niche_id:
        q = q.where(DiscoveredVideo.niche_id == niche_id)
    return [serialize_video(v, cfg.relevance_threshold) for v in db.execute(q).scalars()]


class EvidenceIn(BaseModel):
    kind: str = Field(pattern="^(creator_permission|cc_confirmation|denied)$")
    source: str = Field(min_length=3, max_length=500)
    note: str = Field(default="", max_length=1000)


@app.post("/api/discovery/videos/{video_pk}/evidence")
def add_video_evidence(video_pk: int, body: EvidenceIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    from app.models import DiscoveredVideo
    v = db.get(DiscoveredVideo, video_pk)
    if not v:
        raise HTTPException(404, "Video not found")
    try:
        d = add_evidence(db, v, body.kind, body.source, body.note, actor=user.email)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    db.commit()
    return {"rights_status": d.status.value, "rule": d.rule, "reason": d.reason}


@app.get("/api/trends")
def trends(niche_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(TrendSnapshot).where(TrendSnapshot.niche_id == niche_id)
                      .order_by(TrendSnapshot.captured_at)).scalars().all()
    return [{"keyword": r.keyword, "captured_at": r.captured_at.isoformat(), "video_count": r.video_count,
             "avg_views_per_hour": r.avg_views_per_hour, "avg_engagement_rate": r.avg_engagement_rate,
             "avg_trend_score": r.avg_trend_score, "new_uploads_24h": r.new_uploads_24h} for r in rows]


# ------------------------------------------------------------------ clipping
class ClipStartIn(BaseModel):
    video_pk: int
    provider: str = Field(pattern="^[a-z]+$", max_length=40)


@app.post("/api/clipping/jobs")
def create_clip_job(body: ClipStartIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.models import DiscoveredVideo
    cfg = ensure_settings(db, user.id)
    video = db.get(DiscoveredVideo, body.video_pk)
    provider = build_registry(get_settings()).get(body.provider)
    if not video or not provider:
        raise HTTPException(404, "Video or provider not found")
    try:
        job = start_job(db, video, provider, cfg, utcnow())
    except ProviderUnavailable as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return {"job_id": job.id, "status": job.status, "reason": job.last_error}


@app.get("/api/clipping/jobs")
def list_clip_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(ClippingJob).order_by(ClippingJob.id.desc()).limit(100)).scalars().all()
    return [{"id": j.id, "video_title": j.video.title, "provider": j.provider_slug, "status": j.status,
             "attempts": j.attempts, "last_error": j.last_error, "provider_job_id": j.provider_job_id}
            for j in rows]


@app.post("/api/clipping/jobs/{job_id}/retry")
def retry_clip_job(job_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(ClippingJob, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    try:
        retry_job_manually(job, utcnow())
    except jc.InvalidTransition as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return {"status": job.status}


# ------------------------------------------------------------------ publish
@app.get("/api/clips")
def list_clips(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(GeneratedClip).order_by(GeneratedClip.id.desc()).limit(200)).scalars().all()
    return [{"id": c.id, "title": c.title, "source_title": c.job.video.title,
             "source_url": f"https://www.youtube.com/watch?v={c.job.video.video_id}",
             "provider": c.job.provider_slug, "status": c.status, "preview_url": c.preview_url,
             "duration_seconds": c.duration_seconds, "provider_score": c.provider_score,
             "metadata": _meta(c.metadata_row)} for c in rows]


def _meta(m: ClipMetadata | None):
    if m is None:
        return None
    return {"title": m.title, "description": m.description, "hashtags": m.hashtags or [], "tags": m.tags or [],
            "category_id": m.category_id, "privacy": m.privacy, "made_for_kids": m.made_for_kids,
            "video_type": m.video_type, "trim_start": m.trim_start, "trim_end": m.trim_end,
            "scheduled_at": m.scheduled_at.isoformat() if m.scheduled_at else None}


class MetaIn(BaseModel):
    title: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    hashtags: list[str] | None = Field(default=None, max_length=15)
    tags: list[str] | None = Field(default=None, max_length=50)
    category_id: str | None = Field(default=None, pattern="^[0-9]{1,2}$")
    privacy: str | None = Field(default=None, pattern="^(public|unlisted|private)$")
    made_for_kids: bool | None = None
    video_type: str | None = Field(default=None, pattern="^(short|long)$")
    trim_start: float | None = Field(default=None, ge=0, le=36000)
    trim_end: float | None = Field(default=None, ge=0, le=36000)
    scheduled_at: datetime | None = None


@app.patch("/api/clips/{clip_id}/metadata")
def edit_metadata(clip_id: int, body: MetaIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.get(GeneratedClip, clip_id)
    if not c or not c.metadata_row:
        raise HTTPException(404, "Clip not found")
    data = body.model_dump(exclude_none=True)
    for k, v in data.items():
        setattr(c.metadata_row, k, v)
    c.metadata_row.edited_by_user = True
    errs = md.validate_for_upload(c.metadata_row.title, c.metadata_row.description, c.metadata_row.tags or [],
                                  c.metadata_row.privacy)
    from app.services import editing
    errs += editing.validate_range(c.metadata_row.trim_start, c.metadata_row.trim_end, c.duration_seconds)
    errs += md.validate_video_type(c.metadata_row.video_type,
                                   md.effective_duration(c.duration_seconds, c.metadata_row.trim_start, c.metadata_row.trim_end))
    if errs:
        db.rollback()
        raise HTTPException(422, "; ".join(errs))
    db.commit()
    return _meta(c.metadata_row)


@app.delete("/api/clips/{clip_id}")
def delete_clip(clip_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Removes the clip from ClipFlow only. A video already uploaded to YouTube is NOT deleted there."""
    c = db.get(GeneratedClip, clip_id)
    if not c:
        raise HTTPException(404, "Clip not found")
    active = db.execute(select(PublishingJob.id).where(
        PublishingJob.clip_id == clip_id, PublishingJob.status.in_(["Queued", "Uploading", "Retry Scheduled"]))).first()
    if active:
        raise HTTPException(409, "This clip is uploading or queued. Wait until it finishes, then delete.")
    db.delete(c)
    db.commit()
    return {"ok": True}


@app.get("/api/clips/{clip_id}/neighbors")
def clip_neighbors(clip_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = [i for (i,) in db.execute(select(GeneratedClip.id).order_by(GeneratedClip.id.desc())).all()]
    if clip_id not in ids:
        raise HTTPException(404, "Clip not found")
    pos = ids.index(clip_id)
    return {"previous": ids[pos - 1] if pos > 0 else None,
            "next": ids[pos + 1] if pos + 1 < len(ids) else None}


@app.put("/api/published/{youtube_video_id}/thumbnail")
async def set_published_thumbnail(youtube_video_id: str, request: Request, user: User = Depends(current_user),
                                  db: Session = Depends(get_db)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", youtube_video_id):
        raise HTTPException(422, "Invalid video id")
    pub = db.execute(select(PublishedVideo).where(PublishedVideo.youtube_video_id == youtube_video_id)).scalar_one_or_none()
    if not pub:
        raise HTTPException(404, "Video was not published by ClipFlow")
    body = await request.body()
    mime = request.headers.get("content-type", "").split(";")[0].strip()
    from app.services.publishing import NeedsReconnect, access_token_for
    from app.services.youtube import upload as yup
    s = get_settings()
    try:
        token = access_token_for(db, pub.channel, s, TokenCipher(s.token_encryption_key), utcnow())
        yup.set_thumbnail(token, youtube_video_id, body, mime)
    except NeedsReconnect as exc:
        raise HTTPException(409, str(exc))
    except PermanentError as exc:
        raise HTTPException(422, str(exc))
    return {"ok": True}


@app.get("/api/capabilities")
def capabilities():
    """Honest status of each feature. Nothing is simulated."""
    s = get_settings()
    return [
        {"feature": "Discovery (YouTube search)", "status": "API key configured" if s.youtube_api_key else "Not connected"},
        {"feature": "Upload Short or long video", "status": "Available after OAuth" if s.google_client_id else "Not connected"},
        {"feature": "Clip trimming (ffmpeg)", "status": "Available on server with ffmpeg"},
        {"feature": "Custom thumbnail", "status": "Available after OAuth; YouTube may refuse per channel"},
        {"feature": "Comments and views", "status": "Available after YouTube key"},
        {"feature": "Live streaming", "status": "Not available: needs YouTube Live Streaming API access, not built"},
        {"feature": "Community posts", "status": "Not available: YouTube provides no public API to create posts"},
    ]


class PublishIn(BaseModel):
    clip_id: int
    channel_id: int


@app.post("/api/publish/manual")
def manual_publish(body: PublishIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """User pressed Publish. Enqueues an idempotent job; the worker performs the upload."""
    clip = db.get(GeneratedClip, body.clip_id)
    channel = db.get(ConnectedChannel, body.channel_id)
    if not clip or not channel:
        raise HTTPException(404, "Clip or channel not found")
    try:
        job = enqueue_publish(db, clip, channel, "manual", utcnow())
    except PublishBlocked as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return {"publishing_job_id": job.id, "status": job.status}


@app.get("/api/publish/jobs")
def list_publish_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(PublishingJob).order_by(PublishingJob.id.desc()).limit(100)).scalars().all()
    return [{"id": p.id, "clip_title": p.clip.title, "channel": p.channel.title, "trigger": p.trigger,
             "status": p.status, "progress_pct": p.progress_pct, "error": p.error,
             "youtube_url": f"https://www.youtube.com/watch?v={p.youtube_video_id}" if p.youtube_video_id else None}
            for p in rows]


@app.post("/api/publish/jobs/{job_id}/retry")
def retry_publish(job_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(PublishingJob, job_id)
    if not p:
        raise HTTPException(404, "Not found")
    try:
        retry_publish_manually(p, utcnow())
    except jc.InvalidTransition as exc:
        raise HTTPException(409, str(exc))
    db.commit()
    return {"status": p.status}


class AutoPublishIn(BaseModel):
    enabled: bool
    consent: bool = False
    channel_id: int | None = None
    paused: bool | None = None


@app.post("/api/publish/auto")
def set_auto_publish(body: AutoPublishIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = ensure_settings(db, user.id)
    if body.paused is not None:
        c.auto_publish_paused = body.paused
    if body.channel_id is not None:
        c.auto_publish_channel_id = body.channel_id
    if body.consent and c.auto_publish_consented_at is None:
        c.auto_publish_consented_at = utcnow()
    if body.enabled is False:
        c.auto_publish_enabled = False          # immediate OFF, always allowed
    elif body.enabled:
        problems = validate_auto_publish_ready(db, c)
        if problems:
            db.commit()
            raise HTTPException(409, "Auto Publish cannot be enabled: " + "; ".join(problems))
        c.auto_publish_enabled = True
    db.commit()
    return {"enabled": c.auto_publish_enabled, "paused": c.auto_publish_paused}


@app.get("/api/channels")
def list_channels(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(ConnectedChannel).where(ConnectedChannel.user_id == user.id)).scalars().all()
    return [{"id": c.id, "title": c.title, "youtube_channel_id": c.youtube_channel_id,
             "authorization": (c.token.status if c.token else "missing")} for c in rows]


@app.get("/api/published/{youtube_video_id}/comments")
def published_comments(youtube_video_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", youtube_video_id):
        raise HTTPException(422, "Invalid video id")
    cfg = ensure_settings(db, user.id)
    yt = _yt_client(db, cfg)
    try:
        return {"comments": yt.comments(youtube_video_id)}
    except QuotaExceeded as exc:
        raise HTTPException(429, str(exc))


@app.get("/api/published")
def list_published(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(PublishedVideo).order_by(PublishedVideo.id.desc()).limit(200)).scalars().all()
    out = []
    for p in rows:
        latest = db.execute(select(PerformanceSnapshot).where(PerformanceSnapshot.youtube_video_id == p.youtube_video_id)
                            .order_by(PerformanceSnapshot.captured_at.desc()).limit(1)).scalars().first()
        out.append({"youtube_video_id": p.youtube_video_id, "title": p.title, "url": p.url,
                    "published_at": p.published_at.isoformat(),
                    "latest_views": latest.views if latest else None,
                    "latest_snapshot_utc": latest.captured_at.isoformat() if latest else None})
    return out


# ------------------------------------------------------------------ YouTube OAuth
def row_is_new_and_full(db: Session, uid: int, youtube_channel_id: str, owned: int) -> bool:
    """True when connecting this channel would exceed the two-channel maximum."""
    exists = db.execute(select(ConnectedChannel.id).where(
        ConnectedChannel.youtube_channel_id == youtube_channel_id, ConnectedChannel.user_id == uid)).first()
    return exists is None and owned >= 2


@app.get("/api/auth/google/start")
def google_login_start():
    """Sign in to ClipFlow with Gmail (identity only, owner account only)."""
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret and s.google_login_redirect_uri):
        raise HTTPException(503, "Google sign-in is not configured (Not connected)")
    state = sec.make_oauth_state(s.secret_key, 0)
    return RedirectResponse(oauth.build_login_url(s.google_client_id, s.google_login_redirect_uri, state), status_code=302)


@app.get("/api/auth/google/callback")
def google_login_callback(code: str, state: str, db: Session = Depends(get_db)):
    s = get_settings()
    if sec.read_oauth_state(s.secret_key, state) is None:
        raise HTTPException(400, "Invalid or expired sign-in state")
    try:
        tok = oauth.exchange_code(s.google_client_id, s.google_client_secret, s.google_login_redirect_uri, code)
        email = oauth.verified_email(tok["access_token"])
    except PermanentError as exc:
        raise HTTPException(400, str(exc))
    if not s.owner_email or email != s.owner_email.lower():
        raise HTTPException(403, "This Google account is not allowed to use ClipFlow")
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        user = User(email=email, password_hash="!google-only")   # unusable password hash: password login disabled
        db.add(user)
        db.commit()
        ensure_settings(db, user.id)
    resp = RedirectResponse(s.frontend_origin + "/", status_code=302)
    resp.set_cookie(sec.SESSION_COOKIE, sec.make_session(s.secret_key, user.id), httponly=True,
                    secure=s.cookie_secure, samesite=s.cookie_samesite, max_age=sec.SESSION_MAX_AGE)
    resp.set_cookie(sec.CSRF_COOKIE, sec.new_csrf_token(), httponly=False,
                    secure=s.cookie_secure, samesite=s.cookie_samesite, max_age=sec.SESSION_MAX_AGE)
    return resp


@app.get("/api/oauth/youtube/start")
def oauth_start(switch_account: bool = False, user: User = Depends(current_user)):
    s = get_settings()
    if not (s.google_client_id and s.google_client_secret and s.google_redirect_uri):
        raise HTTPException(503, "Google OAuth is not configured (Not connected)")
    state = sec.make_oauth_state(s.secret_key, user.id)
    return {"auth_url": oauth.build_auth_url(s.google_client_id, s.google_redirect_uri, state,
                                             switch_account=switch_account)}


@app.get("/api/clipping/tools")
def clipping_tools(user: User = Depends(current_user)):
    """All clipping tools with honest status and the server setting that connects each one."""
    s = get_settings()
    env_for = {"klap": "KLAP_API_KEY", "vizard": "VIZARD_API_KEY", "opusclip": "OPUSCLIP_API_KEY"}
    return [{**describe(p), "connect_with": env_for.get(p.slug, "")} for p in build_registry(s).values()]


@app.get("/api/oauth/youtube/callback")
def oauth_callback(code: str, state: str, db: Session = Depends(get_db)):
    s = get_settings()
    uid = sec.read_oauth_state(s.secret_key, state)
    if uid is None:
        raise HTTPException(400, "Invalid or expired authorization state")
    tok = oauth.exchange_code(s.google_client_id, s.google_client_secret, s.google_redirect_uri, code)
    channels = oauth.list_my_channels(tok["access_token"])
    if not channels:
        raise HTTPException(400, "No YouTube channel found for this Google account")
    cipher = TokenCipher(s.token_encryption_key)
    cfg = ensure_settings(db, uid)
    for ch in channels[:1]:      # one channel per authorization; the owner may connect a second (max 2)
        owned = len(db.execute(select(ConnectedChannel.id).where(ConnectedChannel.user_id == uid)).all())
        if row_is_new_and_full(db, uid, ch["channel_id"], owned):
            raise HTTPException(409, "Maximum of two channels reached")
        row = db.execute(select(ConnectedChannel).where(ConnectedChannel.youtube_channel_id == ch["channel_id"])).scalar_one_or_none()
        if row is None:
            row = ConnectedChannel(user_id=uid, youtube_channel_id=ch["channel_id"], title=ch["title"][:200])
            db.add(row)
            db.flush()
        if tok.get("refresh_token") or row.token is None:
            if not tok.get("refresh_token"):
                raise HTTPException(400, "Google did not return a refresh token; reconnect with consent")
            if row.token is None:
                row.token = OAuthToken(channel_id=row.id, refresh_token_enc="")
            row.token.refresh_token_enc = cipher.encrypt(tok["refresh_token"])
            row.token.access_token_enc = cipher.encrypt(tok["access_token"])
            row.token.expires_at = tok["expires_at"]
            row.token.scopes = tok.get("scope", "")
            row.token.status = "ok"
    db.commit()
    return Response(status_code=302, headers={"Location": s.frontend_origin + "/settings?connected=1"})


@app.delete("/api/channels/{channel_id}")
def disconnect_channel(channel_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = db.get(ConnectedChannel, channel_id)
    if not ch or ch.user_id != user.id:
        raise HTTPException(404, "Channel not found")
    db.delete(ch)
    db.commit()
    return {"ok": True}
