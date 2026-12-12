"""Background worker: python -m app.worker

Single loop: claim due clipping/publishing jobs, run the 07:00/17:00 IST sync when due. State is in
Postgres, so a restart resumes where it left off (expired locks become claimable again)."""
from __future__ import annotations

import logging
import signal
import time

import requests

from app.config import get_settings
from app.db import session_scope, utcnow
from app.jobs.handlers import step_clipping_job, step_publish_job
from app.jobs.queue import claim_one
from app.jobs.sync import run_sync, sync_due
from app.models import ClippingJob, PublishingJob, UserSettings
from app.security.crypto import TokenCipher
from app.security.redact import configure_logging
from app.services import jobcore as jc
from app.services import quota
from app.services.providers.registry import build_registry
from app.services.youtube.api import YouTubeData

log = logging.getLogger("clipflow.worker")
_stop = False


def _handle_stop(*_):
    global _stop
    _stop = True


def _yt(db, settings):
    if not settings.youtube_api_key:
        return None
    cfg = db.query(UserSettings).first()
    budget = cfg.daily_search_budget if cfg else 80
    on_call, allow = quota.hooks(db, utcnow, budget)
    return YouTubeData(settings.youtube_api_key, session=requests.Session(), on_call=on_call, allow_call=allow)


def tick() -> bool:
    """Do at most one unit of work per queue. Returns True if anything ran."""
    settings = get_settings()
    registry = build_registry(settings)
    did = False
    with session_scope() as db:
        now = utcnow()
        cfg = db.query(UserSettings).first()
        job = claim_one(db, ClippingJob, jc.CLIP_CLAIMABLE, now, lock_seconds=300)
        if job is not None and cfg is not None:
            did = True
            step_clipping_job(db, job, registry, settings, cfg, now)

        pub = claim_one(db, PublishingJob, jc.PUB_CLAIMABLE, utcnow(), lock_seconds=900)
        if pub is not None and settings.token_encryption_key:
            did = True
            step_publish_job(db, pub, registry, settings, TokenCipher(settings.token_encryption_key), utcnow())

        if sync_due(db, utcnow()):
            did = True
            run_sync(db, _yt(db, settings), cfg, utcnow())
    return did


def main() -> None:
    configure_logging()
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    log.info("worker started")
    while not _stop:
        try:
            busy = tick()
        except Exception:      # never let one bad tick kill the worker; job state stays in the DB
            log.exception("worker tick failed")
            busy = False
        time.sleep(1 if busy else 5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
