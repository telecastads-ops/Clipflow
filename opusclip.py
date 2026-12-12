"""OpusClip adapter - intentionally NOT enabled for automatic clipping.

Verified from help.opus.pro (checked 2026-12-06): API access is gated (Pro Beta/Max/Business, access
must be granted); `POST https://api.opus.pro/api/clip-projects` (Bearer, body `videoUrl`) creates a
project and `GET https://api.opus.pro/api/exportable-clips?q=findByProjectId&projectId=...` returns clips
(`uriForPreview`, `uriForExport`).

NOT verified: the field that holds the project id in the create response, and any project
status endpoint/values (the published schema pages were empty). Guessing them would break the
rule against inventing response fields, so this provider reports "API access not verified"
and refuses to submit. To enable: confirm those two facts against a live response, then set
`api_support = "api"` and implement submit/poll below.
"""
from __future__ import annotations

from app.services.http import PermanentError
from app.services.providers.base import ClippingProvider, PollResult, SubmitResult


class OpusClipProvider(ClippingProvider):
    slug = "opusclip"
    name = "OpusClip"
    website = "https://www.opus.pro"
    api_support = "api_unverified"
    notes = "Gated API; project-id field and status endpoint not verified. Use the website until verified."

    def __init__(self, api_key: str = ""):
        self._key = api_key

    def is_configured(self) -> bool:
        return bool(self._key)

    def submit(self, video_url: str, options: dict) -> SubmitResult:
        raise PermanentError("OpusClip automatic clipping is disabled: response schema not verified")

    def poll(self, job_id: str, state: dict) -> PollResult:
        raise PermanentError("OpusClip automatic clipping is disabled: response schema not verified")

    def refresh_clip_url(self, job_id: str, state: dict, provider_clip_id: str):
        return None
