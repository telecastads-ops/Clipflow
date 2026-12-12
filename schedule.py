"""Sync schedule: 07:00 and 17:00 Asia/Kolkata. Stored/compared in UTC. Pure."""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SYNC_TIMES = (time(7, 0), time(17, 0))


def _slots_for_local_date(d) -> list[datetime]:
    return [datetime.combine(d, t, tzinfo=IST).astimezone(timezone.utc) for t in SYNC_TIMES]


def latest_slot_at_or_before(now_utc: datetime) -> datetime:
    local_date = now_utc.astimezone(IST).date()
    slots = _slots_for_local_date(local_date - timedelta(days=1)) + _slots_for_local_date(local_date)
    return max(s for s in slots if s <= now_utc)


def next_slot_after(now_utc: datetime) -> datetime:
    local_date = now_utc.astimezone(IST).date()
    slots = _slots_for_local_date(local_date) + _slots_for_local_date(local_date + timedelta(days=1))
    return min(s for s in slots if s > now_utc)


def is_due(now_utc: datetime, last_run_utc: datetime | None) -> bool:
    """A sync is due if the most recent scheduled slot has not been covered by a run yet.
    Survives restarts: a missed slot runs once on the next worker tick (no backfill storm)."""
    slot = latest_slot_at_or_before(now_utc)
    return last_run_utc is None or last_run_utc < slot


def to_local(dt_utc: datetime) -> datetime:
    return dt_utc.astimezone(IST)
