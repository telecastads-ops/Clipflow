"""Persistence for the rights gate: evidence in, auditable evaluation rows out."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DiscoveredVideo, RightsCheck
from app.services.rights import (
    CC_CONFIRMATION, CREATOR_PERMISSION, DENIED, Evidence, RightsDecision, evaluate,
)

EVIDENCE_KINDS = {CREATOR_PERMISSION, CC_CONFIRMATION, DENIED}


def load_evidence(db: Session, video_pk: int) -> list[Evidence]:
    rows = db.execute(
        select(RightsCheck).where(RightsCheck.video_id == video_pk, RightsCheck.kind.in_(EVIDENCE_KINDS))
    ).scalars()
    return [Evidence(r.kind, r.evidence_source or "", r.evidence_note or "", r.covers_clipping) for r in rows]


def evaluate_and_record(db: Session, video: DiscoveredVideo, actor: str = "system") -> RightsDecision:
    """Evaluate now and append an audit row if the outcome changed. Caller commits."""
    decision = evaluate(video.license, load_evidence(db, video.id))
    last = db.execute(
        select(RightsCheck).where(RightsCheck.video_id == video.id, RightsCheck.kind == "evaluation")
        .order_by(RightsCheck.id.desc()).limit(1)
    ).scalars().first()
    if last is None or last.status != decision.status.value or last.rule != decision.rule:
        db.add(RightsCheck(video_id=video.id, kind="evaluation", status=decision.status.value,
                           rule=decision.rule, reason=decision.reason, actor=actor))
    video.rights_status = decision.status.value
    video.rights_reason = decision.reason
    db.flush()
    return decision


def add_evidence(db: Session, video: DiscoveredVideo, kind: str, source: str, note: str = "",
                 covers_clipping: bool = True, actor: str = "owner") -> RightsDecision:
    """Record user-entered evidence (audit row) and re-evaluate. REVIEW->TRUE only happens here,
    explicitly, with a source on record."""
    if kind not in EVIDENCE_KINDS:
        raise ValueError("Unknown evidence kind")
    if not (source or "").strip():
        raise ValueError("An evidence source (URL, email reference, file name) is required")
    db.add(RightsCheck(video_id=video.id, kind=kind, evidence_source=source.strip(), evidence_note=note,
                       covers_clipping=covers_clipping, actor=actor))
    db.flush()
    return evaluate_and_record(db, video, actor=actor)
