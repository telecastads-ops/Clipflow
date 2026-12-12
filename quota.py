"""Daily YouTube API usage tracking. Quota resets at midnight Pacific Time."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ApiQuotaUsage

PT = ZoneInfo("America/Los_Angeles")


def pacific_day(now: datetime):
    return now.astimezone(PT).date()


def next_quota_reset(now: datetime) -> datetime:
    local = now.astimezone(PT)
    midnight = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone(now.tzinfo)


def usage_row(db: Session, now: datetime) -> ApiQuotaUsage:
    day = pacific_day(now)
    row = db.execute(select(ApiQuotaUsage).where(ApiQuotaUsage.day == day)).scalar_one_or_none()
    if row is None:
        try:
            with db.begin_nested():
                row = ApiQuotaUsage(day=day, search_calls=0, other_units=0, upload_calls=0)
                db.add(row)
                db.flush()
        except IntegrityError:
            row = db.execute(select(ApiQuotaUsage).where(ApiQuotaUsage.day == day)).scalar_one()
    return row


def hooks(db: Session, now_fn, daily_search_budget: int):
    """(on_call, allow_call) for YouTubeData."""
    def on_call(kind: str, units: int) -> None:
        row = usage_row(db, now_fn())
        if kind == "search":
            row.search_calls += units
        else:
            row.other_units += units
        db.flush()

    def allow_call(kind: str) -> bool:
        if kind != "search":
            return True
        return usage_row(db, now_fn()).search_calls < daily_search_budget

    return on_call, allow_call


def summary(db: Session, now: datetime, daily_search_budget: int) -> dict:
    row = usage_row(db, now)
    return {
        "day_pacific": str(row.day), "search_calls": row.search_calls, "search_budget": daily_search_budget,
        "search_hard_limit_documented": 100, "other_units": row.other_units, "upload_calls": row.upload_calls,
        "resets_at": next_quota_reset(now).isoformat(),
    }
