"""DB-backed job claiming. FOR UPDATE SKIP LOCKED + an expiring lock means a crashed worker's job
becomes claimable again once locked_until passes (worker restart recovery)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session


def claim_one(db: Session, model, claimable_statuses, now: datetime, lock_seconds: int = 900):
    q = (
        select(model)
        .where(
            model.status.in_(list(claimable_statuses)),
            or_(model.next_run_at.is_(None), model.next_run_at <= now),
            or_(model.locked_until.is_(None), model.locked_until <= now),
        )
        .order_by(model.id)
        .limit(1)
        .with_for_update(skip_locked=True, of=model)
    )
    obj = db.execute(q).scalars().first()
    if obj is not None:
        obj.locked_until = now + timedelta(seconds=lock_seconds)
        db.commit()
    return obj
