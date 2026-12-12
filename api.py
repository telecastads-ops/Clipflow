"""YouTube Data API v3 (public data, API key). Search + video metadata/statistics.

Quota (per Google's documentation checked 2026-12-06; confirm in your Cloud Console):
default 10,000 units/day, with search.list and videos.insert in separate 100-calls/day pools.
Every call is reported through `on_call` so the app can count and enforce a budget.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

import requests

from app.services.http import PermanentError, request_json  # noqa: F401

BASE = "https://www.googleapis.com/youtube/v3"
_DUR = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


class QuotaExceeded(Exception):
    pass


@dataclass
class VideoInfo:
    video_id: str
    title: str
    description: str
    channel_id: str
    channel_title: str
    published_at: datetime | None
    duration_seconds: int | None
    views: int | None
    likes: int | None
    comments: int | None
    thumbnail_url: str | None
    license: str | None          # 'youtube' | 'creativeCommon' | None (not exposed)
    tags: list[str]
    made_for_kids: bool | None


def parse_duration(iso: str | None) -> int | None:
    """ISO-8601 duration (PT1H2M3S) to seconds. Live/unknown returns None."""
    if not iso:
        return None
    m = _DUR.match(iso)
    if not m:
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _int(v) -> int | None:
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_video(item: dict) -> VideoInfo:
    sn = item.get("snippet", {}) or {}
    st = item.get("statistics", {}) or {}
    cd = item.get("contentDetails", {}) or {}
    status = item.get("status", {}) or {}
    thumbs = sn.get("thumbnails", {}) or {}
    thumb = (thumbs.get("high") or thumbs.get("medium") or thumbs.get("default") or {}).get("url")
    return VideoInfo(
        video_id=item["id"],
        title=sn.get("title", ""),
        description=sn.get("description", ""),
        channel_id=sn.get("channelId", ""),
        channel_title=sn.get("channelTitle", ""),
        published_at=parse_time(sn.get("publishedAt")),
        duration_seconds=parse_duration(cd.get("duration")),
        views=_int(st.get("viewCount")),          # hidden stats stay None -> "Not available"
        likes=_int(st.get("likeCount")),
        comments=_int(st.get("commentCount")),
        thumbnail_url=thumb,
        license=status.get("license"),
        tags=list(sn.get("tags", []) or []),
        made_for_kids=status.get("madeForKids"),
    )


class YouTubeData:
    def __init__(self, api_key: str, session=None, on_call: Callable[[str, int], None] | None = None,
                 allow_call: Callable[[str], bool] | None = None):
        if not api_key:
            raise PermanentError("YOUTUBE_API_KEY is not configured (Not connected)")
        self._key = api_key
        self._s = session or requests.Session()
        self._on_call = on_call or (lambda kind, units: None)
        self._allow = allow_call or (lambda kind: True)

    def _get(self, kind: str, path: str, params: dict) -> dict:
        if not self._allow(kind):
            raise QuotaExceeded(f"Daily {kind} budget reached")
        data = request_json(self._s, "GET", f"{BASE}/{path}", params={**params, "key": self._key})  # noqa: E501
        self._on_call(kind, 1)
        return data  # type: ignore[return-value]

    def search(self, query: str, max_results: int = 25, published_after: datetime | None = None,
               creative_commons_only: bool = False, order: str = "relevance",
               region_code: str | None = None) -> list[str]:
        """Keyword search (this is NOT YouTube's Trending feed). Returns video ids only."""
        params: dict = {
            "part": "id", "type": "video", "q": query,
            "maxResults": max(1, min(50, max_results)), "order": order, "safeSearch": "moderate",
        }
        if published_after:
            params["publishedAfter"] = published_after.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if creative_commons_only:
            params["videoLicense"] = "creativeCommon"
        if region_code:
            params["regionCode"] = region_code
        data = self._get("search", "search", params)
        return [i["id"]["videoId"] for i in data.get("items", []) if i.get("id", {}).get("videoId")]

    def videos(self, ids: list[str]) -> list[VideoInfo]:
        out: list[VideoInfo] = []
        for i in range(0, len(ids), 50):  # videos.list takes up to 50 ids per call
            chunk = ids[i : i + 50]
            data = self._get("videos", "videos", {
                "part": "snippet,contentDetails,statistics,status", "id": ",".join(chunk),
                "maxResults": 50,
            })
            out.extend(parse_video(it) for it in data.get("items", []))
        return out

    def comments(self, video_id: str, max_results: int = 20) -> list[dict]:
        """Top-level public comments (commentThreads.list, 1 quota unit). Disabled comments return []."""
        try:
            data = self._get("comments", "commentThreads", {
                "part": "snippet", "videoId": video_id, "maxResults": max(1, min(100, max_results)),
                "order": "time", "textFormat": "plainText",
            })
        except PermanentError as exc:
            if "HTTP 403" in str(exc):   # comments disabled on this video
                return []
            raise
        out = []
        for it in data.get("items", []):
            sn = (it.get("snippet", {}) or {}).get("topLevelComment", {}).get("snippet", {})
            out.append({"author": sn.get("authorDisplayName", ""), "text": sn.get("textDisplay", ""),
                        "likes": _int(sn.get("likeCount")), "published_at": sn.get("publishedAt")})
        return out

    def video_stats(self, ids: list[str]) -> dict[str, dict]:
        """Public statistics only (views/likes/comments) for the performance tracker."""
        res: dict[str, dict] = {}
        for i in range(0, len(ids), 50):
            data = self._get("videos", "videos", {"part": "statistics", "id": ",".join(ids[i:i + 50])})
            for it in data.get("items", []):
                st = it.get("statistics", {}) or {}
                res[it["id"]] = {"views": _int(st.get("viewCount")), "likes": _int(st.get("likeCount")),
                                 "comments": _int(st.get("commentCount"))}
        return res
