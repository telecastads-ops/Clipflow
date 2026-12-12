"""Scheduled sync (every SYNC_INTERVAL_MINUTES, default 20): performance snapshots + niche trend
snapshots. Only real API data is stored. Missing statistics stay NULL."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Niche, PerformanceSnapshot, PublishedVideo, SchedulerState, UserSettings
from app.services import quota
from app.services.discovery import run_discovery
from app.services.http import PermanentError, TransientError
from app.services.notify import log_event, notify
from datetime import timedelta

from app.config import get_settings
from app.services.youtube.api import QuotaExceeded, YouTubeData

SYNC_NAME = "scheduled_sync"


def sync_slot(now: datetime) -> datetime:
    """Stored timestamp for a sync run: the start of the current minute (UTC)."""
    return now.replace(second=0, microsecond=0)


def get_state(db: Session) -> SchedulerState:
    st = db.get(SchedulerState, SYNC_NAME)
    if st is None:
        st = SchedulerState(name=SYNC_NAME)
        db.add(st)
        db.flush()
    return st


def sync_due(db: Session, now: datetime) -> bool:
    """Due when the configured interval (default 20 minutes) has passed since the last run."""
    last = get_state(db).last_run_at
    minutes = get_settings().sync_interval_minutes
    return last is None or now - last >= timedelta(minutes=minutes)


def snapshot_published(db: Session, yt: YouTubeData, slot: datetime) -> int:
    """Public statistics via videos.list (1 unit per 50 videos). Idempotent per slot."""
    ids = [v for (v,) in db.execute(select(PublishedVideo.youtube_video_id)).all()]
    if not ids:
        return 0
    stats = yt.video_stats(ids)
    written = 0
    for vid in ids:
        if vid not in stats:       # deleted/private: no fabricated numbers
            continue
        dup = db.execute(select(PerformanceSnapshot.id).where(
            PerformanceSnapshot.youtube_video_id == vid, PerformanceSnapshot.captured_at == slot)).first()
        if dup:
            continue
        s = stats[vid]
        db.add(PerformanceSnapshot(youtube_video_id=vid, captured_at=slot, views=s["views"],
                                   likes=s["likes"], comments=s["comments"]))
        written += 1
    return written


def run_sync(db: Session, yt: YouTubeData | None, cfg: UserSettings | None, now: datetime) -> dict:
    """Run one sync. `captured_at` is the minute the run started (UTC). A repeat in the same minute
    is skipped by the unique constraints, so restarts cannot create duplicate rows."""
    slot = sync_slot(now)
    st = get_state(db)
    summary = {"slot": slot.isoformat(), "performance_rows": 0, "niche_snapshots": 0, "errors": []}
    if yt is None:
        st.last_run_at, st.last_status = now, "skipped"
        st.last_message = "YouTube API key not configured (Not connected)"
        db.commit()
        return summary
    try:
        summary["performance_rows"] = snapshot_published(db, yt, slot)
    except QuotaExceeded as exc:
        summary["errors"].append(str(exc))
        notify(db, "quota_exhausted", "YouTube quota budget reached during scheduled sync.")
    except (TransientError, PermanentError) as exc:
        summary["errors"].append(f"performance: {exc}")

    if cfg and cfg.selected_niche_id:
        niche = db.get(Niche, cfg.selected_niche_id)
        if niche:
            try:
                res = run_discovery(db, yt, cfg, now, niche=niche, max_keywords=2, snapshot_time=slot)
                summary["niche_snapshots"] = len(res.searched_keywords)
                summary["errors"].extend(res.errors)
            except QuotaExceeded as exc:
                summary["errors"].append(str(exc))
            except (TransientError, PermanentError) as exc:
                summary["errors"].append(f"niche: {exc}")

    st.last_run_at = now
    st.last_status = "partial" if summary["errors"] else "ok"
    st.last_message = "; ".join(summary["errors"])[:500] or None
    notify(db, "sync_complete", f"Sync finished ({st.last_status}): {summary['performance_rows']} performance rows, "
                                 f"{summary['niche_snapshots']} niche snapshots.")
    log_event(db, "sync", summary)
    db.commit()
    return summary
