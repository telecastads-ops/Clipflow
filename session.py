"""Signed session cookies and CSRF tokens (double-submit pattern)."""
from __future__ import annotations

import hmac
import secrets

from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SESSION_COOKIE = "clipflow_session"
CSRF_COOKIE = "clipflow_csrf"
CSRF_HEADER = "x-csrf-token"
SESSION_MAX_AGE = 60 * 60 * 24 * 7
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _ser(secret: str, salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(secret, salt=salt)


def make_session(secret: str, user_id: int) -> str:
    return _ser(secret, "session").dumps({"uid": user_id})


def read_session(secret: str, token: str | None, max_age: int = SESSION_MAX_AGE) -> int | None:
    if not token:
        return None
    try:
        data = _ser(secret, "session").loads(token, max_age=max_age)
        return int(data["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


def make_oauth_state(secret: str, user_id: int) -> str:
    return _ser(secret, "oauth-state").dumps({"uid": user_id, "n": secrets.token_urlsafe(8)})


def read_oauth_state(secret: str, state: str | None, max_age: int = 600) -> int | None:
    if not state:
        return None
    try:
        return int(_ser(secret, "oauth-state").loads(state, max_age=max_age)["uid"])
    except (BadSignature, SignatureExpired, KeyError, ValueError, TypeError):
        return None


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_ok(method: str, cookie_value: str | None, header_value: str | None) -> bool:
    """State-changing requests must send a header equal to the CSRF cookie."""
    if method.upper() in SAFE_METHODS:
        return True
    if not cookie_value or not header_value:
        return False
    return hmac.compare_digest(cookie_value, header_value)
