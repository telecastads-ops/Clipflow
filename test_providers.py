import pytest
import requests

from app.config import Settings
from app.services.http import PermanentError, TransientError
from app.services.providers import registry
from app.services.providers.base import KEY_CONFIGURED, NOT_CONNECTED, NOT_VERIFIED
from app.services.providers.klap import KlapProvider
from app.services.providers.opusclip import OpusClipProvider
from app.services.providers.vizard import VizardProvider

from .fakes import FakeResponse as R
from .fakes import FakeSession


def settings(**kw):
    base = dict(app_env="development", database_url="x", secret_key="", token_encryption_key="",
                owner_email="", owner_password="", frontend_origin="", cookie_secure=False, cookie_samesite="lax",
                youtube_api_key="", google_client_id="", google_client_secret="", google_redirect_uri="",
                google_login_redirect_uri="",
                klap_api_key="", vizard_api_key="", opusclip_api_key="", max_job_attempts=5,
                poll_interval_seconds=30, sync_interval_minutes=20, clip_processing_timeout_hours=6, data_dir="/tmp")
    base.update(kw)
    return Settings(**base)


def test_registry_reports_honest_status():
    reg = registry.build_registry(settings())
    assert reg["klap"].integration_status() == NOT_CONNECTED
    assert reg["vizard"].integration_status() == NOT_CONNECTED
    assert reg["opusclip"].integration_status() == NOT_VERIFIED
    reg2 = registry.build_registry(settings(klap_api_key="k", opusclip_api_key="o"))
    assert reg2["klap"].integration_status() == KEY_CONFIGURED
    assert reg2["klap"].can_auto_clip()
    assert not reg2["opusclip"].can_auto_clip()    # never auto-clips while unverified


def test_opus_refuses_to_submit():
    with pytest.raises(PermanentError):
        OpusClipProvider("k").submit("https://youtube.com/watch?v=x", {})


def test_unconfigured_provider_raises_clear_error():
    with pytest.raises(PermanentError, match="not configured"):
        KlapProvider("").submit("u", {})


# ---------- Vizard ----------
def test_vizard_submit_and_poll_flow():
    s = FakeSession()
    s.on("POST", "/project/create", R(200, {"code": 2000, "projectId": 17861706}))
    p = VizardProvider("key", session=s)
    res = p.submit("https://www.youtube.com/watch?v=abc", {})
    assert res.job_id == "17861706"
    body = s.calls[0][2]["json"]
    assert body["videoType"] == 2 and body["preferLength"] == [0] and body["lang"] == "auto"
    assert s.calls[0][2]["headers"]["VIZARDAI_API_KEY"] == "key"

    s.on("GET", "/project/query/17861706", R(200, {"code": 1000}))
    assert p.poll("17861706", {}).state == "processing"

    s.on("GET", "/project/query/17861706", R(200, {"code": 2000, "videos": []}))
    assert p.poll("17861706", {}).state == "processing"   # empty list is not "ready"

    s.on("GET", "/project/query/17861706", R(200, {"code": 2000, "videos": [
        {"videoId": 5, "videoUrl": "https://cdn/x.mp4", "videoMsDuration": 45000, "title": "T", "viralScore": "8"}]}))
    done = p.poll("17861706", {})
    assert done.state == "completed"
    c = done.clips[0]
    assert (c.provider_clip_id, c.preview_url, c.duration_seconds, c.score) == ("5", "https://cdn/x.mp4", 45.0, 8.0)


def test_vizard_error_codes():
    s = FakeSession()
    p = VizardProvider("key", session=s)
    s.on("POST", "/project/create", R(200, {"code": 4003}))
    with pytest.raises(TransientError):
        p.submit("u", {})
    s.on("POST", "/project/create", R(200, {"code": 4007, "errMsg": "no minutes"}))
    with pytest.raises(PermanentError, match="Insufficient"):
        p.submit("u", {})
    s.on("GET", "/project/query/1", R(200, {"code": 4008}))
    assert p.poll("1", {}).state == "failed"
    s.on("GET", "/project/query/1", R(502, text="bad gateway"))
    with pytest.raises(TransientError):
        p.poll("1", {})


def test_vizard_network_error_is_transient():
    s = FakeSession().on("GET", "/project/query/1", requests.ConnectionError("boom"))
    with pytest.raises(TransientError):
        VizardProvider("k", session=s).poll("1", {})


# ---------- Klap ----------
def klap_submit(s, n=2):
    s.on("POST", "/tasks/video-to-shorts", R(200, {"id": "t1", "status": "processing", "output_id": "f1"}))
    return KlapProvider("kk", session=s).submit("https://youtube.com/watch?v=a", {"max_clip_count": n})


def test_klap_full_flow_exports_only_top_n_by_virality():
    s = FakeSession()
    res = klap_submit(s, n=2)
    assert res.job_id == "t1" and res.state["folder_id"] == "f1"
    assert s.calls[0][2]["json"] == {"source_video_url": "https://youtube.com/watch?v=a", "max_clip_count": 2}
    assert s.calls[0][2]["headers"]["Authorization"] == "Bearer kk"
    p = KlapProvider("kk", session=s)

    s.on("GET", "/tasks/t1", R(200, {"status": "processing"}))
    r = p.poll("t1", res.state)
    assert r.state == "processing" and not r.new_state["exports"]

    s.on("GET", "/tasks/t1", R(200, {"status": "ready"}))
    s.on("GET", "/projects/f1", R(200, [
        {"id": "p1", "name": "A", "virality_score": 0.2},
        {"id": "p2", "name": "B", "virality_score": 0.9},
        {"id": "p3", "name": "C", "virality_score": 0.5}]))
    s.on("POST", "/projects/f1/p2/exports", R(200, {"id": "e2", "status": "processing", "src_url": None}))
    s.on("POST", "/projects/f1/p3/exports", R(200, {"id": "e3", "status": "processing", "src_url": None}))
    r = p.poll("t1", res.state)
    assert r.state == "processing" and set(r.new_state["exports"]) == {"p2", "p3"}   # p1 (lowest) not exported

    st = r.new_state
    s.on("GET", "/exports/e2", R(200, {"status": "ready", "src_url": "https://x/e2.mp4"}))
    s.on("GET", "/exports/e3", R(200, {"status": "processing", "src_url": None}))
    assert p.poll("t1", st).state == "processing"

    s.on("GET", "/exports/e2", R(200, {"status": "ready", "src_url": "https://x/e2.mp4"}))
    s.on("GET", "/exports/e3", R(200, {"status": "ready", "src_url": "https://x/e3.mp4"}))
    done = p.poll("t1", st)
    assert done.state == "completed"
    assert {c.provider_clip_id: c.preview_url for c in done.clips} == {"p2": "https://x/e2.mp4", "p3": "https://x/e3.mp4"}


def test_klap_failure_paths():
    s = FakeSession()
    p = KlapProvider("kk", session=s)
    state = {"folder_id": "f", "max_exports": 1, "exports": {}}
    s.on("GET", "/tasks/t", R(200, {"status": "error"}))
    assert p.poll("t", state).state == "failed"
    s.on("GET", "/tasks/t", R(200, {"status": "ready"}))
    s.on("GET", "/projects/f", R(200, []))
    assert p.poll("t", state).state == "failed"
    st2 = {"folder_id": "f", "exports": {"p": {"export_id": "e", "name": "x"}}}
    s.on("GET", "/exports/e", R(200, {"status": "error"}))
    assert p.poll("t", st2).state == "failed"


def test_klap_missing_fields_and_cost_estimate():
    s = FakeSession().on("POST", "/tasks/video-to-shorts", R(200, {"id": "t"}))
    with pytest.raises(PermanentError):
        KlapProvider("kk", session=s).submit("u", {})
    est = KlapProvider("kk").estimate_cost({"max_clip_count": 10})
    assert est["max_amount"] == 8.44
    assert KlapProvider("kk").estimate_cost({"max_clip_count": 1})["max_amount"] == 1.24


def test_klap_clamps_clip_count():
    s = FakeSession().on("POST", "/tasks/video-to-shorts", R(200, {"id": "t", "output_id": "f"}))
    KlapProvider("kk", session=s).submit("u", {"max_clip_count": 999})
    assert s.calls[0][2]["json"]["max_clip_count"] == 10


def test_klap_refresh_url():
    s = FakeSession().on("GET", "/exports/e1", R(200, {"status": "ready", "src_url": "https://new"}))
    st = {"folder_id": "f", "exports": {"p1": {"export_id": "e1"}}}
    assert KlapProvider("kk", session=s).refresh_clip_url("t", st, "p1") == "https://new"
