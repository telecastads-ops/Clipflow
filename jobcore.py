"""Job state machine and retry maths. Pure."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

# Clipping job statuses
SELECTED = "Selected"
CHECKING = "Checking Rights"
REJECTED = "Rejected"
READY = "Ready"
SUBMITTED = "Submitted"
PROCESSING = "Processing"
COMPLETED = "Completed"
FAILED = "Failed"
RETRY = "Retry Scheduled"

CLIP_ALLOWED: dict[str, set[str]] = {
    SELECTED: {CHECKING},
    CHECKING: {REJECTED, READY},
    READY: {SUBMITTED, RETRY, FAILED, REJECTED},
    SUBMITTED: {PROCESSING, COMPLETED, FAILED, RETRY},
    PROCESSING: {PROCESSING, COMPLETED, FAILED, RETRY},
    RETRY: {SUBMITTED, PROCESSING, COMPLETED, FAILED, RETRY, REJECTED},
    FAILED: {RETRY},          # manual retry control
    REJECTED: set(),
    COMPLETED: set(),
}
CLIP_CLAIMABLE = (READY, SUBMITTED, PROCESSING, RETRY)

# Publishing job statuses
P_QUEUED = "Queued"
P_UPLOADING = "Uploading"
P_PUBLISHED = "Published"
P_FAILED = "Failed"
P_RETRY = "Retry Scheduled"
P_BLOCKED = "Blocked"   # rights gate refused

PUB_ALLOWED: dict[str, set[str]] = {
    P_QUEUED: {P_UPLOADING, P_BLOCKED, P_FAILED},
    P_UPLOADING: {P_PUBLISHED, P_RETRY, P_FAILED, P_UPLOADING, P_BLOCKED},
    P_RETRY: {P_UPLOADING, P_FAILED, P_BLOCKED, P_RETRY},
    P_FAILED: {P_RETRY},
    P_PUBLISHED: set(),
    P_BLOCKED: {P_RETRY},   # only via manual retry after the user records new evidence; gate re-runs
}
PUB_CLAIMABLE = (P_QUEUED, P_UPLOADING, P_RETRY)


class InvalidTransition(ValueError):
    pass


def check_transition(table: dict[str, set[str]], current: str, new: str) -> None:
    if new not in table.get(current, set()):
        raise InvalidTransition(f"{current!r} -> {new!r} is not allowed")


def backoff_seconds(attempt: int, base: float = 30.0, cap: float = 1800.0, jitter: float = 0.0,
                    rng: random.Random | None = None) -> float:
    """Exponential backoff: base * 2**(attempt-1), capped. attempt starts at 1."""
    if attempt < 1:
        attempt = 1
    delay = min(cap, base * (2 ** (attempt - 1)))
    if jitter:
        r = (rng or random).random()
        delay += delay * jitter * r
    return delay


def next_retry_at(now: datetime, attempt: int, **kw) -> datetime:
    return now + timedelta(seconds=backoff_seconds(attempt, **kw))


def can_retry(attempts: int, max_attempts: int) -> bool:
    """Never retry indefinitely."""
    return attempts < max_attempts


def lock_expired(locked_until: datetime | None, now: datetime) -> bool:
    return locked_until is None or locked_until <= now
