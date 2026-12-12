"""Vizard adapter. Verified against docs.vizard.ai (checked 2026-12-06):
POST {BASE}/project/create  body {lang, preferLength:[0], videoUrl, videoType:2 (YouTube)} -> {code, projectId}
GET  {BASE}/project/query/{projectId} -> {code, videos:[{videoId, videoUrl (valid 7 days), videoMsDuration, title, ...}]}
codes: 2000 ok/done, 1000 processing, 4003 rate limit, other 4xxx failures. Poll about every 30 s.
Auth header: VIZARDAI_API_KEY. API access requires a paid Vizard plan.
"""
from __future__ import annotations

import requests

from app.services.http import PermanentError, TransientError, request_json
from app.services.providers.base import ClipRef, ClippingProvider, PollResult, SubmitResult

BASE = "https://elb-api.vizard.ai/hvizard-server-front/open-api/v1"
VIDEO_TYPE_YOUTUBE = 2
URL_TTL_SECONDS = 7 * 24 * 3600

_FAIL_MESSAGES = {
    4001: "Invalid Vizard API key",
    4002: "Vizard failed to create or finish the project",
    4004: "Unsupported video format",
    4005: "Video is broken, or invalid/too long for the chosen mode",
    4006: "Illegal parameter sent to Vizard",
    4007: "Insufficient remaining Vizard minutes",
    4008: "Vizard could not download the video from this URL",
    4009: "Video URL is invalid",
    4010: "Spoken language could not be detected",
}


class VizardProvider(ClippingProvider):
    slug = "vizard"
    name = "Vizard AI"
    website = "https://vizard.ai"
    api_support = "api"
    notes = "API requires a paid Vizard plan. Source videos must be at least 1 minute long."

    def __init__(self, api_key: str, session=None):
        self._key = api_key
        self._s = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self._key)

    def _call(self, method: str, path: str, **kw) -> dict:
        if not self._key:
            raise PermanentError("VIZARD_API_KEY is not configured (Not connected)")
        data = request_json(self._s, method, f"{BASE}{path}",
                            headers={"VIZARDAI_API_KEY": self._key, "Content-Type": "application/json"}, **kw)
        if not isinstance(data, dict):
            raise PermanentError("Unexpected Vizard response")
        return data

    @staticmethod
    def _raise_for_code(code: int, msg: str | None = None):
        if code == 4003:
            raise TransientError("Vizard rate limit exceeded")
        raise PermanentError(_FAIL_MESSAGES.get(code, f"Vizard error {code}") + (f": {msg}" if msg else ""))

    def submit(self, video_url: str, options: dict) -> SubmitResult:
        body = {"lang": options.get("language", "auto"), "preferLength": [0],
                "videoUrl": video_url, "videoType": VIDEO_TYPE_YOUTUBE}
        data = self._call("POST", "/project/create", json=body)
        code = data.get("code")
        if code != 2000:
            self._raise_for_code(code, data.get("errMsg"))
        pid = data.get("projectId")
        if pid in (None, ""):
            raise PermanentError("Vizard response missing projectId")
        return SubmitResult(str(pid), {})

    def poll(self, job_id: str, state: dict) -> PollResult:
        data = self._call("GET", f"/project/query/{job_id}")
        code = data.get("code")
        if code == 1000:
            return PollResult("processing", new_state=state)
        if code == 2000:
            videos = data.get("videos") or []
            if not videos:   # docs: list can be empty while still processing
                return PollResult("processing", new_state=state)
            clips = []
            for v in videos:
                ms = v.get("videoMsDuration")
                try:
                    score = float(v["viralScore"]) if v.get("viralScore") not in (None, "") else None
                except (TypeError, ValueError):
                    score = None
                clips.append(ClipRef(str(v["videoId"]), v.get("title") or "Clip", v.get("videoUrl"),
                                     duration_seconds=(ms / 1000.0 if isinstance(ms, (int, float)) else None),
                                     score=score, url_expires_in_seconds=URL_TTL_SECONDS))
            return PollResult("completed", clips=clips, new_state=state)
        if code == 4003:
            raise TransientError("Vizard rate limit exceeded")
        return PollResult("failed", error=_FAIL_MESSAGES.get(code, f"Vizard error {code}"))

    def refresh_clip_url(self, job_id: str, state: dict, provider_clip_id: str) -> str | None:
        data = self._call("GET", f"/project/query/{job_id}")
        if data.get("code") != 2000:
            return None
        for v in data.get("videos") or []:
            if str(v.get("videoId")) == provider_clip_id:
                return v.get("videoUrl")
        return None
