from app.services.rights import (
    CC_CONFIRMATION, CREATOR_PERMISSION, DENIED, Evidence, Rights, evaluate, pick_eligible,
)


def test_standard_license_is_false():
    d = evaluate("youtube")
    assert d.status is Rights.FALSE and d.rule == "standard_license_no_permission"


def test_missing_license_is_review_not_true():
    for v in (None, "", "weird"):
        assert evaluate(v).status is Rights.REVIEW


def test_cc_needs_confirmation_then_true():
    assert evaluate("creativeCommon").status is Rights.REVIEW
    d = evaluate("creativeCommon", [Evidence(CC_CONFIRMATION, "https://example.com/proof")])
    assert d.status is Rights.TRUE and "Attribution" in d.reason


def test_permission_evidence_turns_standard_true():
    d = evaluate("youtube", [Evidence(CREATOR_PERMISSION, "email 2026-12-01 from creator")])
    assert d.status is Rights.TRUE


def test_evidence_without_source_is_ignored():
    assert evaluate("youtube", [Evidence(CREATOR_PERMISSION, "  ")]).status is Rights.FALSE
    assert evaluate("creativeCommon", [Evidence(CC_CONFIRMATION, "")]).status is Rights.REVIEW


def test_permission_not_covering_clipping_ignored():
    ev = Evidence(CREATOR_PERMISSION, "proof", covers_clipping=False)
    assert evaluate("youtube", [ev]).status is Rights.FALSE


def test_denial_beats_everything():
    ev = [Evidence(CREATOR_PERMISSION, "proof"), Evidence(DENIED, "creator refused")]
    assert evaluate("creativeCommon", ev).status is Rights.FALSE


def test_unknown_evidence_kind_ignored():
    assert evaluate("youtube", [Evidence("trust_me", "x")]).status is Rights.FALSE


def test_pick_eligible_skips_false_and_review():
    cands = ["a", "b", "c", "d"]
    table = {"a": "youtube", "b": None, "c": "creativeCommon", "d": "creativeCommon"}
    ev = {"d": [Evidence(CC_CONFIRMATION, "proof")]}
    res = pick_eligible(cands, lambda c: evaluate(table[c], ev.get(c, ())), max_candidates=10)
    assert res.chosen == "d"
    assert [o.candidate for o in res.rejected] == ["a", "b", "c"]
    assert res.checked == 4


def test_pick_eligible_respects_max_and_reports_none():
    res = pick_eligible(["a", "b", "c"], lambda c: evaluate("youtube"), max_candidates=2)
    assert res.chosen is None and res.checked == 2
    assert res.message == "No eligible video found"
