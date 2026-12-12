"""Seed data: editable niche->keyword mappings and the provider directory.
This is configuration, not analytics: no fake metrics are ever seeded."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ClippingProviderRow, Niche, NicheKeyword, UserSettings
from app.services.niche_guide import load_pdf_niches
from app.services.providers.registry import build_registry

DEFAULT_NICHES: dict[str, list[str]] = {
    "Gaming": ["Minecraft", "GTA", "Roblox", "Free Fire", "BGMI", "horror games", "gaming updates"],
    "Science & Engineering": ["physics", "biology", "space", "robotics", "modern engineering", "electronics", "experiments"],
    "Technology & AI": ["AI tools", "artificial intelligence", "smartphones", "software", "future technology", "automation"],
    "Psychology & Facts": ["psychology", "human behavior", "interesting facts"],
    "Education": ["education", "study tips", "learning"],
    "Business": ["business", "entrepreneurship", "startups"],
    "Entertainment": ["entertainment", "movies", "celebrity news"],
    "History": ["history", "ancient history", "world war"],
    "Gadgets": ["gadgets", "tech review", "unboxing"],
    "Automobile Technology": ["electric vehicles", "car technology", "automobile"],
    "Animation": ["animation", "3D animation", "cartoon"],
    "Motivation": ["motivation", "self improvement", "discipline"],
    "General Science": ["science", "science explained", "scientific discovery"],
}


def seed_niches(db: Session) -> None:
    """Adds any missing niches (legacy set first, then the 90-niche guide). Never duplicates or
    overwrites a name the user already has, so edits in Settings are kept."""
    existing = {n for (n,) in db.execute(select(Niche.name)).all()}
    order = len(existing)
    for name, kws in DEFAULT_NICHES.items():
        if name in existing:
            continue
        n = Niche(name=name, category="Core", sort_order=order)
        n.keywords = [NicheKeyword(keyword=k) for k in kws]
        db.add(n)
        existing.add(name)
        order += 1
    for category, name, kws in load_pdf_niches():
        if name in existing:
            continue
        n = Niche(name=name, category=category, sort_order=order)
        n.keywords = [NicheKeyword(keyword=k) for k in kws]
        db.add(n)
        existing.add(name)
        order += 1
    db.commit()


def sync_providers(db: Session, settings) -> None:
    reg = build_registry(settings)
    existing = {r.slug: r for r in db.execute(select(ClippingProviderRow)).scalars()}
    for p in reg.values():
        row = existing.get(p.slug) or ClippingProviderRow(slug=p.slug)
        row.name, row.website, row.api_support, row.notes = p.name, p.website, p.api_support, p.notes
        db.add(row)
    db.commit()


def ensure_settings(db: Session, user_id: int) -> UserSettings:
    s = db.execute(select(UserSettings).where(UserSettings.user_id == user_id)).scalar_one_or_none()
    if not s:
        s = UserSettings(user_id=user_id)
        db.add(s)
        db.commit()
    return s
