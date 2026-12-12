"""Google OAuth 2.0 (web server flow) for YouTube. Server-side only.

Scopes are minimal: upload, and read-only to identify the user's channel. Analytics scope is
requested separately and only if the channel owner opts in.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import requests

from app.services.http import PermanentError, request_json

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
CHANNELS_URL = "https://www.googleapis.com/youtube/v3/channels"

SCOPE_UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPE_READONLY = "https://www.googleapis.com/auth/youtube.readonly"
SCOPE_ANALYTICS = "https://www.googleapis.com/auth/yt-analytics.readonly"
BASE_SCOPES = [SCOPE_UPLOAD, SCOPE_READONLY]


def build_auth_url(client_id: str, redirect_uri: str, state: str, with_analytics: bool = False,
                   switch_account: bool = False) -> str:
    """YouTube channel authorisation. switch_account=True shows Google's account picker
    so the owner can connect a different Google account / channel."""
    scopes = BASE_SCOPES + ([SCOPE_ANALYTICS] if with_analytics else [])
    q = {
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(scopes), "access_type": "offline",
        "prompt": "select_account consent" if switch_account else "consent",
        "include_granted_scopes": "true", "state": state,
    }
    return f"{AUTH_URL}?{urlencode(q)}"


LOGIN_SCOPES = ["openid", "email", "profile"]
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def build_login_url(client_id: str, redirect_uri: str, state: str) -> str:
    """Sign-in with Google for the ClipFlow app itself. Identity only; never grants YouTube access."""
    q = {
        "client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code",
        "scope": " ".join(LOGIN_SCOPES), "prompt": "select_account", "state": state,
    }
    return f"{AUTH_URL}?{urlencode(q)}"


def verified_email(access_token: str, session=None) -> str:
    s = session or requests.Session()
    data = request_json(s, "GET", USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
    if not data.get("email_verified") or not data.get("email"):
        raise PermanentError("Google account email is not verified")
    return str(data["email"]).lower()


def _expiry(expires_in) -> datetime:
    return datetime.now(timezone.utc) + timedelta(seconds=int(expires_in or 3600) - 60)


def exchange_code(client_id: str, client_secret: str, redirect_uri: str, code: str, session=None) -> dict:
    s = session or requests.Session()
    data = request_json(s, "POST", TOKEN_URL, data={
        "client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect_uri,
        "code": code, "grant_type": "authorization_code",
    })
    if "access_token" not in data:
        raise PermanentError("Token exchange returned no access token")
    return {
        "access_token": data["access_token"],
        "refresh_token": data.get("refresh_token"),   # absent if the user already granted and no consent
        "expires_at": _expiry(data.get("expires_in")),
        "scope": data.get("scope", ""),
    }


def refresh_access_token(client_id: str, client_secret: str, refresh_token: str, session=None) -> dict:
    s = session or requests.Session()
    try:
        data = request_json(s, "POST", TOKEN_URL, data={
            "client_id": client_id, "client_secret": client_secret,
            "refresh_token": refresh_token, "grant_type": "refresh_token",
        })
    except PermanentError as exc:
        # invalid_grant => token revoked/expired: caller marks the channel as needing reconnect
        raise TokenRevoked(str(exc)) from exc
    return {"access_token": data["access_token"], "expires_at": _expiry(data.get("expires_in")),
            "scope": data.get("scope", "")}


class TokenRevoked(Exception):
    pass


def list_my_channels(access_token: str, session=None) -> list[dict]:
    s = session or requests.Session()
    data = request_json(s, "GET", CHANNELS_URL, params={"part": "snippet", "mine": "true"},
                        headers={"Authorization": f"Bearer {access_token}"})
    return [{"channel_id": it["id"], "title": it.get("snippet", {}).get("title", "")}
            for it in data.get("items", [])]
