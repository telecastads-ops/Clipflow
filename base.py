"""Clipping provider adapter interface. Add a provider by subclassing and registering it."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

NOT_CONNECTED = "Not connected"
KEY_CONFIGURED = "API key configured"
SHORTCUT_ONLY = "Website shortcut only"
NOT_VERIFIED = "API access not verified"


@dataclass
class ClipRef:
    provider_clip_id: str
    title: str
    preview_url: str | None
    duration_seconds: float | None = None
    score: float | None = None            # provider's own score, shown as-is, never re-labelled
    thumbnail_url: str | None = None
    url_expires_in_seconds: int | None = None


@dataclass
class SubmitResult:
    job_id: str
    state: dict = field(default_factory=dict)


@dataclass
class PollResult:
    state: str                            # 'processing' | 'completed' | 'failed'
    clips: list[ClipRef] = field(default_factory=list)
    error: str | None = None
    new_state: dict | None = None         # persisted by the worker so polling is resumable


class ClippingProvider(ABC):
    slug: str
    name: str
    website: str
    api_support: str                       # 'api' | 'api_unverified' | 'shortcut'
    notes: str = ""

    @abstractmethod
    def is_configured(self) -> bool: ...

    def integration_status(self) -> str:
        if self.api_support == "shortcut":
            return SHORTCUT_ONLY
        if self.api_support == "api_unverified":
            return NOT_VERIFIED
        return KEY_CONFIGURED if self.is_configured() else NOT_CONNECTED

    def can_auto_clip(self) -> bool:
        return self.api_support == "api" and self.is_configured()

    def estimate_cost(self, options: dict) -> dict | None:
        return None

    @abstractmethod
    def submit(self, video_url: str, options: dict) -> SubmitResult: ...

    @abstractmethod
    def poll(self, job_id: str, state: dict) -> PollResult: ...

    @abstractmethod
    def refresh_clip_url(self, job_id: str, state: dict, provider_clip_id: str) -> str | None:
        """Return a currently valid download URL for a clip (provider URLs can expire)."""
