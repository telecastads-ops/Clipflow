import random
from datetime import datetime, timedelta, timezone

import pytest

from app.services import jobcore as j
from app.services import schedule as sch

UTC = timezone.utc


def test_backoff_exponential_and_capped():
    assert [j.backoff_seconds(i) for i in (1, 2, 3, 4)] == [30, 60, 120, 240]
    assert j.backoff_seconds(20) == 1800
    assert j.backoff_seconds(0) == 30


def test_backoff_jitter_bounded():
    rng = random.Random(1)
    d = j.backoff_seconds(2, jitter=0.5, rng=rng)
    assert 60 <= d <= 90


def test_retries_are_bounded():
    assert j.can_retry(4, 5)
    assert not j.can_retry(5, 5)


def test_allowed_transitions():
    j.check_transition(j.CLIP_ALLOWED, j.READY, j.SUBMITTED)
    j.check_transition(j.CLIP_ALLOWED, j.PROCESSING, j.COMPLETED)
    with pytest.raises(j.InvalidTransition):
        j.check_transition(j.CLIP_ALLOWED, j.REJECTED, j.READY)
    with pytest.raises(j.InvalidTransition):
        j.check_transition(j.CLIP_ALLOWED, j.COMPLETED, j.PROCESSING)
    with pytest.raises(j.InvalidTransition):
        j.check_transition(j.PUB_ALLOWED, j.P_PUBLISHED, j.P_UPLOADING)


def test_blocked_publish_is_never_claimed_and_only_manually_retryable():
    assert j.P_BLOCKED not in j.PUB_CLAIMABLE
    assert j.PUB_ALLOWED[j.P_BLOCKED] == {j.P_RETRY}
    with pytest.raises(j.InvalidTransition):
        j.check_transition(j.PUB_ALLOWED, j.P_BLOCKED, j.P_UPLOADING)


def test_lock_expiry():
    now = datetime(2026, 1, 1, tzinfo=UTC)
    assert j.lock_expired(None, now)
    assert j.lock_expired(now - timedelta(seconds=1), now)
    assert not j.lock_expired(now + timedelta(seconds=5), now)


def test_ist_slots_are_0130_and_1130_utc():
    now = datetime(2026, 12, 6, 0, 0, tzinfo=UTC)
    assert sch.next_slot_after(now) == datetime(2026, 12, 6, 1, 30, tzinfo=UTC)
    now = datetime(2026, 12, 6, 2, 0, tzinfo=UTC)
    assert sch.next_slot_after(now) == datetime(2026, 12, 6, 11, 30, tzinfo=UTC)
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    assert sch.next_slot_after(now) == datetime(2026, 12, 7, 1, 30, tzinfo=UTC)


def test_latest_slot():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    assert sch.latest_slot_at_or_before(now) == datetime(2026, 12, 6, 11, 30, tzinfo=UTC)
    now = datetime(2026, 12, 6, 0, 10, tzinfo=UTC)
    assert sch.latest_slot_at_or_before(now) == datetime(2026, 12, 5, 11, 30, tzinfo=UTC)


def test_is_due_logic_survives_restart():
    now = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    assert sch.is_due(now, None)
    assert sch.is_due(now, datetime(2026, 12, 6, 1, 30, tzinfo=UTC))      # missed 17:00 IST slot
    assert not sch.is_due(now, datetime(2026, 12, 6, 11, 31, tzinfo=UTC))  # already ran for slot


def test_local_display_is_ist():
    d = sch.to_local(datetime(2026, 12, 6, 1, 30, tzinfo=UTC))
    assert (d.hour, d.minute) == (7, 0)
