"""YouTube resumable upload (videos.insert, uploadType=resumable), per Google's documented protocol:
POST to start a session -> Location header -> chunked PUTs with Content-Range -> 308 means
continue, 200/201 means complete. Interrupted uploads resume by asking `bytes */TOTAL`.
Success is reported ONLY when YouTube returns the created video resource.
"""
from __future__ import annotations

import os
import time
from typing import Callable

import requests

from app.services.http import PermanentError, TransientError

UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
CHUNK = 256 * 1024 * 8   # 2 MiB, multiple of 256 KiB
RETRY_STATUS = {500, 502, 503, 504}


def build_video_resource(title: str, description: str, tags: list[str], category_id: str,
                         privacy: str, made_for_kids: bool, publish_at_iso: str | None = None) -> dict:
    status: dict = {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(made_for_kids)}
    if publish_at_iso:
        status["privacyStatus"] = "private"   # YouTube requires private + publishAt for scheduling
        status["publishAt"] = publish_at_iso
    return {
        "snippet": {"title": title, "description": description, "tags": tags, "categoryId": category_id},
        "status": status,
    }


def parse_range_header(value: str | None) -> int:
    """'bytes=0-524287' -> next byte offset to send (524288); missing -> 0."""
    if not value:
        return 0
    try:
        return int(value.split("-")[-1]) + 1
    except ValueError:
        return 0


def start_session(access_token: str, resource: dict, size: int, mime: str = "video/mp4", session=None) -> str:
    s = session or requests.Session()
    try:
        r = s.post(
            UPLOAD_URL, params={"uploadType": "resumable", "part": "snippet,status"}, json=resource,
            headers={"Authorization": f"Bearer {access_token}", "X-Upload-Content-Length": str(size),
                     "X-Upload-Content-Type": mime},
            timeout=(10, 60),
        )
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise TransientError("network error starting upload session") from exc
    if r.status_code in RETRY_STATUS or r.status_code == 429:
        raise TransientError(f"upload session start returned HTTP {r.status_code}")
    if r.status_code == 403 and "quota" in (r.text or "").lower():
        raise QuotaExhausted("YouTube upload quota exhausted")
    if r.status_code != 200 or not r.headers.get("Location"):
        raise PermanentError(f"upload session start failed: HTTP {r.status_code}: {(r.text or '')[:300]}")
    return r.headers["Location"]


class QuotaExhausted(PermanentError):
    pass


def upload_file(access_token: str, session_uri: str, path: str, mime: str = "video/mp4",
                progress: Callable[[int, int], None] | None = None, session=None,
                max_resume_attempts: int = 8, sleep=time.sleep, resume_existing: bool = False) -> dict:
    """Upload `path` to an open resumable session. Returns the created video resource.
    With resume_existing=True (worker restarted mid-upload) the session is queried first, so
    an upload that already finished is returned instead of being sent again."""
    s = session or requests.Session()
    total = os.path.getsize(path)
    if total == 0:
        raise PermanentError("clip file is empty")
    offset = 0
    attempts = 0
    if resume_existing:
        state = _query_offset(s, session_uri, total)
        if isinstance(state, dict):
            if not state.get("id"):
                raise PermanentError("upload finished but YouTube returned no video id")
            return state
        offset = state
    with open(path, "rb") as f:
        while True:
            end = min(offset + CHUNK, total) - 1
            f.seek(offset)
            data = f.read(end - offset + 1)
            try:
                r = s.put(
                    session_uri, data=data,
                    headers={"Content-Length": str(len(data)), "Content-Type": mime,
                             "Content-Range": f"bytes {offset}-{end}/{total}"},
                    timeout=(10, 120),
                )
            except (requests.ConnectionError, requests.Timeout):
                r = None
            if r is None or r.status_code in RETRY_STATUS:
                attempts += 1
                if attempts > max_resume_attempts:
                    raise TransientError("upload interrupted too many times")
                sleep(min(60, 2 ** attempts))
                state = _query_offset(s, session_uri, total)
                if isinstance(state, dict):   # upload had actually completed: never re-upload
                    if not state.get("id"):
                        raise PermanentError("upload finished but YouTube returned no video id")
                    return state
                offset = state
                continue
            if r.status_code in (200, 201):
                if progress:
                    progress(total, total)
                body = r.json()
                if not body.get("id"):
                    raise PermanentError("upload finished but YouTube returned no video id")
                return body
            if r.status_code == 308:
                attempts = 0
                offset = parse_range_header(r.headers.get("Range"))
                if progress:
                    progress(offset, total)
                continue
            if r.status_code == 404:
                raise PermanentError("upload session expired; start a new upload")
            if r.status_code == 403 and "quota" in (r.text or "").lower():
                raise QuotaExhausted("YouTube upload quota exhausted")
            raise PermanentError(f"upload failed: HTTP {r.status_code}: {(r.text or '')[:300]}")


def _query_offset(s, session_uri: str, total: int) -> int | dict:
    """Ask YouTube how much it has. Returns the next offset, or the video resource if the
    upload had already completed."""
    try:
        r = s.put(session_uri, headers={"Content-Length": "0", "Content-Range": f"bytes */{total}"},
                  timeout=(10, 60))
    except (requests.ConnectionError, requests.Timeout):
        return 0
    if r.status_code == 308:
        return parse_range_header(r.headers.get("Range"))
    if r.status_code in (200, 201):
        try:
            return r.json()
        except ValueError:
            return 0
    return 0


THUMB_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
THUMB_MAX_BYTES = 2 * 1024 * 1024
THUMB_TYPES = {"image/jpeg", "image/png"}


def set_thumbnail(access_token: str, video_id: str, image: bytes, mime: str, session=None) -> dict:
    """Set a custom thumbnail (thumbnails.set). Channels without custom-thumbnail access get a 403,
    which is reported to the user as-is."""
    if mime not in THUMB_TYPES:
        raise PermanentError("Thumbnail must be JPEG or PNG")
    if not image or len(image) > THUMB_MAX_BYTES:
        raise PermanentError("Thumbnail must be between 1 byte and 2 MB")
    s = session or requests.Session()
    try:
        r = s.post(THUMB_URL, params={"videoId": video_id, "uploadType": "media"}, data=image,
                   headers={"Authorization": f"Bearer {access_token}", "Content-Type": mime},
                   timeout=(10, 60))
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise TransientError("network error setting thumbnail") from exc
    if r.status_code in RETRY_STATUS or r.status_code == 429:
        raise TransientError(f"thumbnail upload returned HTTP {r.status_code}")
    if r.status_code != 200:
        raise PermanentError(f"YouTube refused the thumbnail: HTTP {r.status_code}: {(r.text or '')[:200]}")
    return r.json()


def download_to_file(url: str, dest_path: str, session=None, max_bytes: int = 2 * 1024**3) -> int:
    """Stream a provider clip URL to disk (bounded size). Returns bytes written."""
    s = session or requests.Session()
    try:
        r = s.get(url, stream=True, timeout=(10, 120))
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise TransientError("network error downloading clip") from exc
    if r.status_code in RETRY_STATUS or r.status_code == 429:
        raise TransientError(f"clip download returned HTTP {r.status_code}")
    if r.status_code != 200:
        raise PermanentError(f"clip download failed: HTTP {r.status_code}")
    written = 0
    with open(dest_path, "wb") as out:
        for chunk in r.iter_content(chunk_size=1024 * 1024):
            if not chunk:
                continue
            written += len(chunk)
            if written > max_bytes:
                raise PermanentError("clip exceeds maximum allowed size")
            out.write(chunk)
    return written
