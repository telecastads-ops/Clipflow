"""Mandatory rights/reuse gate. Pure, deterministic, auditable.

TRUE   - documented permission/licence verified for the intended reuse.
FALSE  - reuse expressly not permitted, or required permission absent under policy.
REVIEW - evidence incomplete or ambiguous.

Nothing here can turn REVIEW into TRUE silently: only a recorded piece of evidence
(entered by the user, with a non-empty source) can do that, and the evidence is stored
in the audit table together with the rule that fired.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Callable, Iterable, Sequence


class Rights(str, Enum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    REVIEW = "REVIEW"


# Evidence kinds recorded by the user
CREATOR_PERMISSION = "creator_permission"   # explicit permission from the rights holder
CC_CONFIRMATION = "cc_confirmation"         # user confirmed CC licence conditions were checked
DENIED = "denied"                           # rights holder refused / user blocks this video

_VALID_KINDS = {CREATOR_PERMISSION, CC_CONFIRMATION, DENIED}


@dataclass(frozen=True)
class Evidence:
    kind: str
    source: str                 # where the proof lives (URL, email ref, file ref) - required
    note: str = ""
    covers_clipping: bool = True


@dataclass(frozen=True)
class RightsDecision:
    status: Rights
    rule: str
    reason: str


def _valid(e: Evidence) -> bool:
    return e.kind in _VALID_KINDS and bool((e.source or "").strip())


def evaluate(license_value: str | None, evidence: Sequence[Evidence] = ()) -> RightsDecision:
    """license_value is the raw YouTube `status.license` ('youtube', 'creativeCommon') or None."""
    usable = [e for e in evidence if _valid(e)]

    if any(e.kind == DENIED for e in usable):
        return RightsDecision(Rights.FALSE, "explicit_denial", "Reuse was explicitly denied/blocked.")

    if any(e.kind == CREATOR_PERMISSION and e.covers_clipping for e in usable):
        return RightsDecision(
            Rights.TRUE, "creator_permission_evidence", "Documented creator permission covering clipping."
        )

    if license_value == "creativeCommon":
        if any(e.kind == CC_CONFIRMATION for e in usable):
            return RightsDecision(
                Rights.TRUE,
                "cc_user_confirmed",
                "Creative Commons licence flagged by YouTube and conditions confirmed by the user "
                "(attribution, no third-party content). Attribution is required.",
            )
        return RightsDecision(
            Rights.REVIEW,
            "cc_needs_confirmation",
            "Flagged Creative Commons. Confirm the exact licence conditions and that the video "
            "contains no third-party material before reuse.",
        )

    if license_value == "youtube":
        return RightsDecision(
            Rights.FALSE,
            "standard_license_no_permission",
            "Standard YouTube licence is not clipping permission and no permission evidence is recorded.",
        )

    return RightsDecision(
        Rights.REVIEW,
        "license_metadata_missing",
        "Licence metadata missing or unrecognised. Missing metadata is not permission.",
    )


@dataclass
class CandidateOutcome:
    candidate: object
    decision: RightsDecision


@dataclass
class PickResult:
    chosen: object | None
    rejected: list[CandidateOutcome]
    checked: int
    message: str


def pick_eligible(
    candidates: Iterable,
    decide: Callable[[object], RightsDecision],
    max_candidates: int = 10,
) -> PickResult:
    """Walk candidates in rank order and return the first TRUE; FALSE and REVIEW are rejected
    and the search continues, up to max_candidates."""
    rejected: list[CandidateOutcome] = []
    checked = 0
    for cand in candidates:
        if checked >= max_candidates:
            break
        checked += 1
        d = decide(cand)
        if d.status is Rights.TRUE:
            return PickResult(cand, rejected, checked, "ok")
        rejected.append(CandidateOutcome(cand, d))
    return PickResult(None, rejected, checked, "No eligible video found")
