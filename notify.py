from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AutomationLog, Notification, NotificationSetting

KINDS = [
    "clip_complete", "clip_failed", "rights_rejected", "upload_complete", "upload_failed",
    "oauth_expired", "quota_exhausted", "sync_complete",
]


def notify(db: Session, kind: str, message: str) -> None:
    """In-app notification. Honors per-kind preference (default enabled)."""
    pref = db.execute(select(NotificationSetting).where(NotificationSetting.kind == kind)).scalars().first()
    if pref is not None and not pref.enabled:
        return
    db.add(Notification(kind=kind, message=message[:1000]))


def log_event(db: Session, event: str, detail: dict | None = None, level: str = "info") -> None:
    db.add(AutomationLog(event=event, detail=detail, level=level))
