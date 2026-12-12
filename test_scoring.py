from datetime import datetime, timedelta, timezone

import pytest

from app.services import scoring as s

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def vm(id_, title, hours_old, views, likes=None, comments=None, desc=""):
    return s.VideoMetrics(id_, title, desc, [], NOW - timedelta(hours=hours_old), views, likes, comments)


def test_views_per_hour_accounts_for_age():
    fresh = s.views_per_hour(1000, NOW - timedelta(hours=2), NOW)
    old = s.views_per_hour(1_000_000, NOW - timedelta(hours=24 * 365), NOW)
    assert fresh == 500
    assert old < fresh  # lifetime views of an old video are not compared raw


def test_views_per_hour_unavailable():
    assert s.views_per_hour(None, NOW, NOW) is None
    assert s.views_per_hour(10, None, NOW) is None


def test_age_floor_one_hour():
    assert s.views_per_hour(100, NOW - timedelta(minutes=1), NOW) == 100


def test_engagement_requires_data_and_volume():
    assert s.engagement_rate(50, 5, 1) is None
    assert s.engagement_rate(1000, None, None) is None
    assert s.engagement_rate(1000, 50, 10) == pytest.approx(0.06)
    assert s.engagement_rate(1000, None, 10) == pytest.approx(0.01)


def test_recency_halves_every_72h():
    assert s.recency_score(NOW, NOW) == pytest.approx(100)
    assert s.recency_score(NOW - timedelta(hours=72), NOW) == pytest.approx(50)
    assert s.recency_score(None, NOW) is None


def test_keyword_relevance_levels():
    kws = ["black hole", "space"]
    exact, _ = s.keyword_relevance("Black hole explained", "", [], kws)
    assert exact >= 100 - 1e-9 or exact == 100
    token, _ = s.keyword_relevance("Hole in a black sky", "", [], ["black hole"])
    assert token == 90
    desc_only, _ = s.keyword_relevance("Cool video", "all about black hole physics", [], ["black hole"])
    assert desc_only == 75
    none, _ = s.keyword_relevance("Cooking pasta", "", [], ["black hole"])
    assert none < 70


def test_relevance_bonus_and_cap():
    score, detail = s.keyword_relevance("Space robotics and physics", "", [], ["space", "robotics", "physics"])
    assert score == 100
    assert set(detail["matched"]) == {"space", "robotics", "physics"}


def test_percentile_rank():
    assert s.percentile_rank(3, [1, 2, 3]) == 100
    assert s.percentile_rank(1, [1, 2, 3]) == 0
    assert s.percentile_rank(5, [5]) == 50
    assert s.percentile_rank(5, [5, 5]) == 50


def test_band_edges():
    assert s.band(None) == "unavailable"
    assert s.band(66) == "green"
    assert s.band(65.9) == "yellow"
    assert s.band(33) == "yellow"
    assert s.band(32.9) == "red"


def test_score_cohort_ranks_fast_recent_above_old_slow():
    vids = [
        vm("fast", "Robotics breakthrough", 5, 50_000, 2000, 300),
        vm("slow", "Robotics history", 24 * 400, 2_000_000, 1000, 100),
        vm("mid", "Robotics news", 30, 3000, 100, 10),
    ]
    res = {r.video_id: r for r in s.score_cohort(vids, ["robotics"], "Science", NOW)}
    assert res["fast"].trend_score > res["slow"].trend_score
    assert res["fast"].meets_relevance
    assert res["fast"].explanation["note"].startswith("Comparative score")


def test_missing_metrics_are_reported_not_invented():
    v = [s.VideoMetrics("a", "Robotics", "", [], None, None, None, None)]
    r = s.score_cohort(v, ["robotics"], "Science", NOW)[0]
    assert r.views_per_hour is None and r.engagement_rate is None and r.recency is None
    assert "velocity" in r.explanation["missing"]
    assert r.trend_score == pytest.approx(r.relevance)  # only keyword component available


def test_weights_validation():
    with pytest.raises(ValueError):
        s.Weights.from_dict({"keyword": -1})
    with pytest.raises(ValueError):
        s.Weights.from_dict({"keyword": 0, "recency": 0, "velocity": 0, "engagement": 0})
    assert s.Weights.from_dict(None) == s.Weights()


def test_weights_change_result():
    vids = [vm("a", "Robotics", 10, 1000, 10, 1), vm("b", "Cooking", 10, 5000, 400, 50)]
    kw_heavy = s.Weights(keyword=1, recency=0, velocity=0, engagement=0)
    res = {r.video_id: r for r in s.score_cohort(vids, ["robotics"], "", NOW, kw_heavy)}
    assert res["a"].trend_score > res["b"].trend_score


def test_threshold_default_is_70():
    assert s.DEFAULT_RELEVANCE_THRESHOLD == 70.0


def test_delta_pct():
    assert s.delta_pct(100, 150) == 50
    assert s.delta_pct(0, 5) is None
    assert s.delta_pct(None, 5) is None
