"""SQLAlchemy models. All timestamps are timezone-aware UTC."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON, BigInteger, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.db import utcnow

JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


def _ts(**kw):
    return mapped_column(DateTime(timezone=True), **kw)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = _ts(default=utcnow)


class UserSettings(Base):
    __tablename__ = "user_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    selected_niche_id: Mapped[int | None] = mapped_column(ForeignKey("niches.id", ondelete="SET NULL"))
    selected_provider: Mapped[str | None] = mapped_column(String(40))
    relevance_threshold: Mapped[float] = mapped_column(Float, default=70.0)
    weights: Mapped[dict | None] = mapped_column(JSONType)
    search_results_per_query: Mapped[int] = mapped_column(Integer, default=25)
    max_candidates: Mapped[int] = mapped_column(Integer, default=10)
    daily_search_budget: Mapped[int] = mapped_column(Integer, default=80)   # below the 100/day API pool
    default_visibility: Mapped[str] = mapped_column(String(10), default="private")
    default_category_id: Mapped[str] = mapped_column(String(4), default="28")
    made_for_kids: Mapped[bool] = mapped_column(Boolean, default=False)
    description_template: Mapped[str | None] = mapped_column(Text)
    max_clips_per_job: Mapped[int] = mapped_column(Integer, default=3)
    # Auto Publish: OFF by default; needs explicit consent + setup
    auto_publish_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_publish_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    auto_publish_consented_at: Mapped[datetime | None] = _ts(nullable=True)
    auto_publish_channel_id: Mapped[int | None] = mapped_column(ForeignKey("connected_channels.id", ondelete="SET NULL"))


class Niche(Base):
    __tablename__ = "niches"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(80), default="Custom")
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("niches.id", ondelete="CASCADE"))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    keywords: Mapped[list["NicheKeyword"]] = relationship(cascade="all, delete-orphan", lazy="selectin")


class NicheKeyword(Base):
    __tablename__ = "niche_keywords"
    __table_args__ = (UniqueConstraint("niche_id", "keyword"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    niche_id: Mapped[int] = mapped_column(ForeignKey("niches.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(120))


class ConnectedChannel(Base):
    __tablename__ = "connected_channels"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    youtube_channel_id: Mapped[str] = mapped_column(String(64), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    connected_at: Mapped[datetime] = _ts(default=utcnow)
    token: Mapped["OAuthToken | None"] = relationship(cascade="all, delete-orphan", uselist=False, lazy="joined")


class OAuthToken(Base):
    __tablename__ = "oauth_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("connected_channels.id", ondelete="CASCADE"), unique=True)
    refresh_token_enc: Mapped[str] = mapped_column(Text)
    access_token_enc: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = _ts(nullable=True)
    scopes: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="ok")     # ok | needs_reconnect
    updated_at: Mapped[datetime] = _ts(default=utcnow, onupdate=utcnow)


class ClippingProviderRow(Base):
    __tablename__ = "clipping_providers"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    website: Mapped[str] = mapped_column(String(200))
    api_support: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text, default="")


class DiscoveredVideo(Base):
    __tablename__ = "discovered_videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[str] = mapped_column(String(20), unique=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    channel_id: Mapped[str] = mapped_column(String(64), default="")
    channel_title: Mapped[str] = mapped_column(String(200), default="")
    published_at: Mapped[datetime | None] = _ts(nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    license: Mapped[str | None] = mapped_column(String(30))
    tags: Mapped[list | None] = mapped_column(JSONType)
    niche_id: Mapped[int | None] = mapped_column(ForeignKey("niches.id", ondelete="SET NULL"), index=True)
    search_keyword: Mapped[str | None] = mapped_column(String(200))
    views_per_hour: Mapped[float | None] = mapped_column(Float)
    engagement_rate: Mapped[float | None] = mapped_column(Float)
    relevance: Mapped[float | None] = mapped_column(Float)
    trend_score: Mapped[float | None] = mapped_column(Float)
    score_explanation: Mapped[dict | None] = mapped_column(JSONType)
    rights_status: Mapped[str] = mapped_column(String(10), default="REVIEW")
    rights_reason: Mapped[str | None] = mapped_column(Text)
    fetched_at: Mapped[datetime] = _ts(default=utcnow)


class RightsCheck(Base):
    """Append-only audit trail: every evaluation and every piece of evidence is a row."""
    __tablename__ = "rights_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("discovered_videos.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))        # 'evaluation' | 'creator_permission' | 'cc_confirmation' | 'denied'
    status: Mapped[str | None] = mapped_column(String(10))
    rule: Mapped[str | None] = mapped_column(String(60))
    reason: Mapped[str | None] = mapped_column(Text)
    evidence_source: Mapped[str | None] = mapped_column(Text)
    evidence_note: Mapped[str | None] = mapped_column(Text)
    covers_clipping: Mapped[bool] = mapped_column(Boolean, default=True)
    actor: Mapped[str] = mapped_column(String(80), default="system")
    created_at: Mapped[datetime] = _ts(default=utcnow)


class ClippingJob(Base):
    __tablename__ = "clipping_jobs"
    __table_args__ = (Index("ix_clipping_jobs_claim", "status", "next_run_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    video_id: Mapped[int] = mapped_column(ForeignKey("discovered_videos.id", ondelete="CASCADE"), index=True)
    provider_slug: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="Selected")
    provider_job_id: Mapped[str | None] = mapped_column(String(100))
    provider_state: Mapped[dict | None] = mapped_column(JSONType)
    options: Mapped[dict | None] = mapped_column(JSONType)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_run_at: Mapped[datetime | None] = _ts(nullable=True)
    locked_until: Mapped[datetime | None] = _ts(nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts(default=utcnow)
    updated_at: Mapped[datetime] = _ts(default=utcnow, onupdate=utcnow)
    video: Mapped[DiscoveredVideo] = relationship(lazy="joined")


class GeneratedClip(Base):
    __tablename__ = "generated_clips"
    __table_args__ = (UniqueConstraint("job_id", "provider_clip_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("clipping_jobs.id", ondelete="CASCADE"), index=True)
    provider_clip_id: Mapped[str] = mapped_column(String(100))
    title: Mapped[str] = mapped_column(Text)
    preview_url: Mapped[str | None] = mapped_column(Text)
    thumbnail_url: Mapped[str | None] = mapped_column(Text)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    provider_score: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="Completed")
    created_at: Mapped[datetime] = _ts(default=utcnow)
    job: Mapped[ClippingJob] = relationship(lazy="joined")
    metadata_row: Mapped["ClipMetadata | None"] = relationship(cascade="all, delete-orphan", uselist=False, lazy="joined")


class ClipMetadata(Base):
    __tablename__ = "clip_metadata"
    id: Mapped[int] = mapped_column(primary_key=True)
    clip_id: Mapped[int] = mapped_column(ForeignKey("generated_clips.id", ondelete="CASCADE"), unique=True)
    title: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list | None] = mapped_column(JSONType)
    tags: Mapped[list | None] = mapped_column(JSONType)
    category_id: Mapped[str] = mapped_column(String(4), default="28")
    privacy: Mapped[str] = mapped_column(String(10), default="private")
    made_for_kids: Mapped[bool] = mapped_column(Boolean, default=False)
    video_type: Mapped[str] = mapped_column(String(10), default="short")   # short | long
    trim_start: Mapped[float | None] = mapped_column(Float, nullable=True)  # seconds, edited in the clip editor
    trim_end: Mapped[float | None] = mapped_column(Float, nullable=True)
    scheduled_at: Mapped[datetime | None] = _ts(nullable=True)
    edited_by_user: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = _ts(default=utcnow, onupdate=utcnow)


class PublishingJob(Base):
    """One row per (clip, channel): the unique constraint plus the idempotency key make a
    duplicate upload of the same clip to the same channel impossible, even across retries."""
    __tablename__ = "publishing_jobs"
    __table_args__ = (
        UniqueConstraint("clip_id", "channel_id"),
        Index("ix_publishing_jobs_claim", "status", "next_run_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    clip_id: Mapped[int] = mapped_column(ForeignKey("generated_clips.id", ondelete="CASCADE"), index=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("connected_channels.id", ondelete="CASCADE"))
    idempotency_key: Mapped[str] = mapped_column(String(100), unique=True)
    trigger: Mapped[str] = mapped_column(String(10), default="manual")   # manual | auto
    status: Mapped[str] = mapped_column(String(20), default="Queued")
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_run_at: Mapped[datetime | None] = _ts(nullable=True)
    locked_until: Mapped[datetime | None] = _ts(nullable=True)
    youtube_video_id: Mapped[str | None] = mapped_column(String(20))
    upload_session_uri: Mapped[str | None] = mapped_column(Text)   # lets a restarted worker resume, not re-upload
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts(default=utcnow)
    updated_at: Mapped[datetime] = _ts(default=utcnow, onupdate=utcnow)
    clip: Mapped[GeneratedClip] = relationship(lazy="joined")
    channel: Mapped[ConnectedChannel] = relationship(lazy="joined")


class PublishedVideo(Base):
    __tablename__ = "published_videos"
    id: Mapped[int] = mapped_column(primary_key=True)
    publishing_job_id: Mapped[int] = mapped_column(ForeignKey("publishing_jobs.id", ondelete="CASCADE"), unique=True)
    youtube_video_id: Mapped[str] = mapped_column(String(20), unique=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("connected_channels.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime] = _ts(default=utcnow)


class PerformanceSnapshot(Base):
    __tablename__ = "performance_snapshots"
    __table_args__ = (UniqueConstraint("youtube_video_id", "captured_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    youtube_video_id: Mapped[str] = mapped_column(String(20), index=True)
    captured_at: Mapped[datetime] = _ts()
    views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)


class TrendSnapshot(Base):
    __tablename__ = "trend_snapshots"
    __table_args__ = (UniqueConstraint("niche_id", "keyword", "captured_at"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    niche_id: Mapped[int] = mapped_column(ForeignKey("niches.id", ondelete="CASCADE"), index=True)
    keyword: Mapped[str] = mapped_column(String(200))
    captured_at: Mapped[datetime] = _ts(index=True)
    video_count: Mapped[int] = mapped_column(Integer)
    avg_views_per_hour: Mapped[float | None] = mapped_column(Float)
    avg_engagement_rate: Mapped[float | None] = mapped_column(Float)
    avg_trend_score: Mapped[float | None] = mapped_column(Float)
    new_uploads_24h: Mapped[int | None] = mapped_column(Integer)


class AutomationLog(Base):
    __tablename__ = "automation_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _ts(default=utcnow, index=True)
    level: Mapped[str] = mapped_column(String(10), default="info")
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict | None] = mapped_column(JSONType)


class NotificationSetting(Base):
    __tablename__ = "notification_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("user_id", "kind"),)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts(default=utcnow, index=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class ApiQuotaUsage(Base):
    """Per Pacific-time day (YouTube quota resets at midnight PT)."""
    __tablename__ = "api_quota_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True)
    search_calls: Mapped[int] = mapped_column(Integer, default=0)
    other_units: Mapped[int] = mapped_column(Integer, default=0)
    upload_calls: Mapped[int] = mapped_column(Integer, default=0)


class SchedulerState(Base):
    __tablename__ = "scheduler_state"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_run_at: Mapped[datetime | None] = _ts(nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(20))
    last_message: Mapped[str | None] = mapped_column(Text)
