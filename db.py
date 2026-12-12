from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@lru_cache
def get_engine():
    return create_engine(get_settings().database_url, pool_pre_ping=True, future=True)


@lru_cache
def _factory():
    return sessionmaker(bind=get_engine(), expire_on_commit=False, future=True)


def get_db():
    """FastAPI dependency: one session per request."""
    db: Session = _factory()()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    """For the worker/scheduler: commit on success, roll back on error."""
    db: Session = _factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
