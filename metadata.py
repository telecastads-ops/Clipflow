"""Deterministic draft metadata. Only uses facts present in the inputs; everything is editable.

No invented facts, creator handles, authorship claims or unrelated hashtags: hashtags/tags
come only from niche keywords that actually appear in the clip/source text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_TITLE = 100
MAX_TAG_CHARS = 500
MAX_DESC_BYTES = 4900


@dataclass
class MetadataDraft:
    title: str
    description: str
    hashtags: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)


def _hashtag(word: str) -> str | None:
    s = re.sub(r"[^A-Za-z0-9]+", "", word)
    return "#" + s if s else None


def _truncate(text: str, n: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def generate(
    clip_title: str | None,
    source_title: str,
    source_channel: str,
    source_video_id: str,
    niche_name: str,
    niche_keywords: list[str],
    transcript: str = "",
    license_value: str | None = None,
    template: str | None = None,
    max_hashtags: int = 5,
) -> MetadataDraft:
    title = _truncate(clip_title or source_title, MAX_TITLE)

    haystack = " ".join([clip_title or "", source_title, transcript or ""]).lower()
    matched = [k for k in niche_keywords if k and k.lower() in haystack]
    topics = matched or ([niche_name] if niche_name else [])

    hashtags: list[str] = []
    for t in topics:
        h = _hashtag(t)
        if h and h.lower() not in {x.lower() for x in hashtags}:
            hashtags.append(h)
        if len(hashtags) >= max_hashtags:
            break

    tags: list[str] = []
    total = 0
    for t in topics:
        t = t.strip()
        if t and t.lower() not in {x.lower() for x in tags} and total + len(t) + 1 <= MAX_TAG_CHARS:
            tags.append(t)
            total += len(t) + 1

    source_url = f"https://www.youtube.com/watch?v={source_video_id}"
    lines = []
    if template:
        try:
            lines.append(template.format(title=title, source_title=source_title, channel=source_channel))
        except (KeyError, IndexError, ValueError):
            lines.append(template)
    else:
        lines.append(f"Clip from \"{source_title}\".")
    lines.append("")
    lines.append(f"Source: \"{source_title}\" by {source_channel} — {source_url}")
    if license_value == "creativeCommon":
        lines.append("Original video is marked Creative Commons Attribution on YouTube.")
    lines.append("Attribution does not replace permission; reuse rights are tracked separately.")
    if hashtags:
        lines.append("")
        lines.append(" ".join(hashtags))
    desc = "\n".join(lines)
    while len(desc.encode()) > MAX_DESC_BYTES:
        desc = desc[:-10]
    return MetadataDraft(title=title, description=desc, hashtags=hashtags, tags=tags)


SHORTS_MAX_SECONDS = 180   # YouTube Shorts: vertical videos up to 3 minutes (verify on YouTube Help before launch)
VIDEO_TYPES = {"short", "long"}


def effective_duration(total: float | None, trim_start: float | None, trim_end: float | None) -> float | None:
    """Length of the clip actually uploaded, after trimming."""
    if total is None and trim_end is None:
        return None
    end = trim_end if trim_end is not None else total
    start = trim_start or 0.0
    if end is None:
        return None
    return max(end - start, 0.0)


def default_video_type(duration_seconds: float | None) -> str:
    if duration_seconds is not None and duration_seconds <= SHORTS_MAX_SECONDS:
        return "short"
    return "long"


def validate_video_type(video_type: str, duration_seconds: float | None) -> list[str]:
    errs = []
    if video_type not in VIDEO_TYPES:
        errs.append("Video type must be short or long")
    elif video_type == "short":
        if duration_seconds is None:
            errs.append("Shorts need a known duration; the provider did not return one")
        elif duration_seconds > SHORTS_MAX_SECONDS:
            errs.append(f"Shorts must be {SHORTS_MAX_SECONDS} seconds or less; this clip is {int(duration_seconds)} s. Choose long video.")
    return errs


def with_shorts_marker(description: str, video_type: str) -> str:
    """Shorts are recognised from the video itself; the #Shorts tag is added only for clarity."""
    if video_type == "short" and "#Shorts" not in description:
        return (description + "\n\n#Shorts").strip()
    return description


def validate_for_upload(title: str, description: str, tags: list[str], privacy: str) -> list[str]:
    errors = []
    if not title.strip():
        errors.append("Title is required")
    if len(title) > MAX_TITLE:
        errors.append(f"Title must be at most {MAX_TITLE} characters")
    if "<" in title or ">" in title:
        errors.append("Title cannot contain < or >")
    if len(description.encode()) > 5000:
        errors.append("Description is too long (5000 bytes max)")
    if sum(len(t) + 1 for t in tags) > MAX_TAG_CHARS:
        errors.append("Tags exceed 500 characters in total")
    if privacy not in {"public", "unlisted", "private"}:
        errors.append("Privacy must be public, unlisted or private")
    return errors
