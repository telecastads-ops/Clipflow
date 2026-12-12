from app.services import metadata as md


def test_default_type_by_duration():
    assert md.default_video_type(45) == "short"
    assert md.default_video_type(180) == "short"
    assert md.default_video_type(181) == "long"
    assert md.default_video_type(None) == "long"


def test_short_over_three_minutes_is_refused():
    errs = md.validate_video_type("short", 200)
    assert errs and "180" in errs[0]


def test_short_without_duration_is_refused_not_guessed():
    assert md.validate_video_type("short", None)


def test_long_has_no_length_limit_and_bad_type_refused():
    assert md.validate_video_type("long", 3600) == []
    assert md.validate_video_type("live", 30)


def test_shorts_marker_added_once():
    d = md.with_shorts_marker("Great clip", "short")
    assert d.endswith("#Shorts")
    assert md.with_shorts_marker(d, "short").count("#Shorts") == 1
    assert "#Shorts" not in md.with_shorts_marker("Long piece", "long")
