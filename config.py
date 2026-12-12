"""Environment-only configuration. Secrets are never hard-coded or logged."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache


def _bool(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    secret_key: str
    token_encryption_key: str
    owner_email: str
    owner_password: str
    frontend_origin: str
    cookie_secure: bool
    cookie_samesite: str
    youtube_api_key: str
    google_client_id: str
    google_client_secret: str
    google_redirect_uri: str
    google_login_redirect_uri: str
    klap_api_key: str
    vizard_api_key: str
    opusclip_api_key: str
    max_job_attempts: int
    poll_interval_seconds: int
    sync_interval_minutes: int
    clip_processing_timeout_hours: int
    data_dir: str

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


_INSECURE = {"", "change-me", "changeme"}


def load_settings() -> Settings:
    s = Settings(
        app_env=os.environ.get("APP_ENV", "development"),
        database_url=os.environ.get(
            "DATABASE_URL", "postgresql+psycopg://clipflow:clipflow@localhost:5432/clipflow"
        ),
        secret_key=os.environ.get("SECRET_KEY", ""),
        token_encryption_key=os.environ.get("TOKEN_ENCRYPTION_KEY", ""),
        owner_email=os.environ.get("OWNER_EMAIL", ""),
        owner_password=os.environ.get("OWNER_PASSWORD", ""),
        frontend_origin=os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173"),
        cookie_secure=_bool("COOKIE_SECURE", False),
        cookie_samesite=os.environ.get("COOKIE_SAMESITE", "lax").lower(),
        youtube_api_key=os.environ.get("YOUTUBE_API_KEY", ""),
        google_client_id=os.environ.get("GOOGLE_CLIENT_ID", ""),
        google_client_secret=os.environ.get("GOOGLE_CLIENT_SECRET", ""),
        google_redirect_uri=os.environ.get("GOOGLE_REDIRECT_URI", ""),
        google_login_redirect_uri=os.environ.get("GOOGLE_LOGIN_REDIRECT_URI", ""),
        klap_api_key=os.environ.get("KLAP_API_KEY", ""),
        vizard_api_key=os.environ.get("VIZARD_API_KEY", ""),
        opusclip_api_key=os.environ.get("OPUSCLIP_API_KEY", ""),
        max_job_attempts=int(os.environ.get("MAX_JOB_ATTEMPTS", "5")),
        poll_interval_seconds=int(os.environ.get("POLL_INTERVAL_SECONDS", "30")),
        sync_interval_minutes=int(os.environ.get("SYNC_INTERVAL_MINUTES", "20")),
        clip_processing_timeout_hours=int(os.environ.get("CLIP_PROCESSING_TIMEOUT_HOURS", "6")),
        data_dir=os.environ.get("DATA_DIR", "/tmp/clipflow"),
    )
    if s.is_production:
        problems = []
        if s.secret_key in _INSECURE or len(s.secret_key) < 32:
            problems.append("SECRET_KEY must be set (32+ chars)")
        if not s.token_encryption_key:
            problems.append("TOKEN_ENCRYPTION_KEY must be set (Fernet key)")
        if not s.cookie_secure:
            problems.append("COOKIE_SECURE must be true in production (HTTPS)")
        if problems:
            raise RuntimeError("Insecure production config: " + "; ".join(problems))
    return s


@lru_cache
def get_settings() -> Settings:
    return load_settings()
