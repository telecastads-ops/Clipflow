"""Provider registry. Add new providers here; nothing else in the app needs to change."""
from __future__ import annotations

from app.config import Settings
from app.services.providers.base import ClippingProvider
from app.services.providers.klap import KlapProvider
from app.services.providers.opusclip import OpusClipProvider
from app.services.providers.vizard import VizardProvider


def build_registry(settings: Settings, session=None) -> dict[str, ClippingProvider]:
    providers: list[ClippingProvider] = [
        OpusClipProvider(settings.opusclip_api_key),
        VizardProvider(settings.vizard_api_key, session=session),
        KlapProvider(settings.klap_api_key, session=session),
    ]
    return {p.slug: p for p in providers}


def describe(p: ClippingProvider) -> dict:
    return {
        "slug": p.slug, "name": p.name, "website": p.website, "api_support": p.api_support,
        "integration_status": p.integration_status(), "can_auto_clip": p.can_auto_clip(), "notes": p.notes,
    }
