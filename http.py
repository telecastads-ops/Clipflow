"""Shared HTTP helpers: timeouts and a transient/permanent error split for bounded retries."""
from __future__ import annotations

import requests

DEFAULT_TIMEOUT = (10, 60)  # connect, read


class TransientError(Exception):
    """Retry later (network error, 429, 5xx)."""


class PermanentError(Exception):
    """Do not retry (4xx other than 429, bad config, rejected input)."""


def classify_status(status: int) -> type[Exception] | None:
    if 200 <= status < 300:
        return None
    if status == 429 or status >= 500:
        return TransientError
    return PermanentError


def request_json(session, method: str, url: str, *, timeout=DEFAULT_TIMEOUT, **kw) -> dict | list:
    """Perform a request and return parsed JSON, raising Transient/PermanentError. Secrets are
    never included in exception messages."""
    try:
        resp = session.request(method, url, timeout=timeout, **kw)
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise TransientError(f"network error calling {_host(url)}: {type(exc).__name__}") from exc
    exc_type = classify_status(resp.status_code)
    if exc_type:
        raise exc_type(f"{_host(url)} returned HTTP {resp.status_code}: {_safe_body(resp)}")
    try:
        return resp.json()
    except ValueError as exc:
        raise PermanentError(f"{_host(url)} returned non-JSON body") from exc


def _host(url: str) -> str:
    return url.split("//", 1)[-1].split("/", 1)[0]


def _safe_body(resp) -> str:
    try:
        return (resp.text or "")[:300]
    except Exception:
        return ""
