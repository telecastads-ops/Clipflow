"""Klap adapter. Endpoints/fields from https://docs.klap.app (checked 2026-12-06):
POST /v2/tasks/video-to-shorts -> {id, status, output_id}; GET /v2/tasks/{id} (processing|ready|error);
GET /v2/projects/{folder_id} -> [{id, name, virality_score, ...}];
POST /v2/projects/{folder_id}/{project_id}/exports -> {id, status, src_url};
GET  /v2/projects/{folder_id}/{project_id}/exports/{export_id} (src_url when ready).
Exports are billed per export, so only the top-N by virality_score are exported.
Pricing figures come from klap.app/api (marketing page) - verify before relying on them.
"""
from __future__ import annotations

import requests

from app.services.http import PermanentError, TransientError, request_json
from app.services.providers.base import ClipRef, ClippingProvider, PollResult, SubmitResult

BASE = "https://api.klap.app/v2"
PRICE_INPUT, PRICE_SHORT, PRICE_EXPORT = 0.44, 0.32, 0.48   # USD, per klap.app/api


class KlapProvider(ClippingProvider):
    slug = "klap"
    name = "Klap"
    website = "https://klap.app"
    api_support = "api"
    notes = "Pay-per-use API; key from klap.app/rest-api."

    def __init__(self, api_key: str, session=None):
        self._key = api_key
        self._s = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self._key)

    def _call(self, method: str, path: str, **kw):
        if not self._key:
            raise PermanentError("KLAP_API_KEY is not configured (Not connected)")
        return request_json(self._s, method, f"{BASE}{path}",
                            headers={"Authorization": f"Bearer {self._key}"}, **kw)

    def estimate_cost(self, options: dict) -> dict:
        n = int(options.get("max_clip_count", 3))
        return {"currency": "USD", "max_amount": round(PRICE_INPUT + n * (PRICE_SHORT + PRICE_EXPORT), 2),
                "basis": "klap.app/api pricing: per input video + per short + per export (upper bound)"}

    def submit(self, video_url: str, options: dict) -> SubmitResult:
        n = max(1, min(int(options.get("max_clip_count", 3)), 10))
        body = {"source_video_url": video_url, "max_clip_count": n}
        if options.get("language"):
            body["language"] = options["language"]
        task = self._call("POST", "/tasks/video-to-shorts", json=body)
        if not isinstance(task, dict) or not task.get("id") or not task.get("output_id"):
            raise PermanentError("Klap response missing task id or output_id")
        return SubmitResult(str(task["id"]), {"folder_id": str(task["output_id"]), "max_exports": n, "exports": {}})

    def poll(self, job_id: str, state: dict) -> PollResult:
        folder = state.get("folder_id")
        if not folder:
            return PollResult("failed", error="Klap job state lost its folder id")
        exports: dict = dict(state.get("exports") or {})

        if not exports:   # stage 1: wait for the task
            task = self._call("GET", f"/tasks/{job_id}")
            status = task.get("status")
            if status == "processing":
                return PollResult("processing", new_state=state)
            if status == "error":
                return PollResult("failed", error="Klap reported an error processing the video")
            if status != "ready":
                return PollResult("processing", new_state=state)
            projects = self._call("GET", f"/projects/{folder}")
            if not isinstance(projects, list) or not projects:
                return PollResult("failed", error="Klap finished but returned no shorts")
            projects = sorted(projects, key=lambda p: p.get("virality_score") or 0, reverse=True)
            for p in projects[: int(state.get("max_exports", 3))]:
                exp = self._call("POST", f"/projects/{folder}/{p['id']}/exports", json={})
                exports[str(p["id"])] = {"export_id": str(exp["id"]), "name": p.get("name") or "Short",
                                         "score": p.get("virality_score")}
            new = {**state, "exports": exports}
            return PollResult("processing", new_state=new)   # persist export ids before polling them

        # stage 2: poll exports
        clips: list[ClipRef] = []
        pending = False
        for pid, meta in exports.items():
            exp = self._call("GET", f"/projects/{folder}/{pid}/exports/{meta['export_id']}")
            st, src = exp.get("status"), exp.get("src_url")
            if st == "ready" and src:
                clips.append(ClipRef(pid, meta.get("name") or "Short", src, score=meta.get("score")))
            elif st == "error":
                continue
            else:
                pending = True
        if pending:
            return PollResult("processing", new_state=state)
        if not clips:
            return PollResult("failed", error="All Klap exports failed")
        return PollResult("completed", clips=clips, new_state=state)

    def refresh_clip_url(self, job_id: str, state: dict, provider_clip_id: str) -> str | None:
        meta = (state.get("exports") or {}).get(provider_clip_id)
        if not meta:
            return None
        exp = self._call("GET", f"/projects/{state['folder_id']}/{provider_clip_id}/exports/{meta['export_id']}")
        return exp.get("src_url") if exp.get("status") == "ready" else None
