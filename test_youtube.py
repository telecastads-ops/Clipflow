import os
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest
import requests

from app.services.http import PermanentError, TransientError
from app.services.youtube import api as yt
from app.services.youtube import oauth, upload

from .fakes import FakeResponse as R
from .fakes import FakeSession


def test_parse_duration():
    assert yt.parse_duration("PT45S") == 45
    assert yt.parse_duration("PT1M30S") == 90
    assert yt.parse_duration("PT1H2M3S") == 3723
    assert yt.parse_duration("P1DT1H") == 90000
    assert yt.parse_duration("P0D") == 0
    assert yt.parse_duration(None) is None
    assert yt.parse_duration("garbage") is None


def test_parse_video_hidden_stats_stay_none():
    item = {"id": "v1", "snippet": {"title": "T", "channelId": "c", "channelTitle": "Ch",
            "publishedAt": "2026-12-01T10:00:00Z", "thumbnails": {"high": {"url": "http://t"}}, "tags": ["a"]},
            "contentDetails": {"duration": "PT30S"},
            "statistics": {"viewCount": "1200", "commentCount": "5"},   # likes hidden
            "status": {"license": "creativeCommon"}}
    v = yt.parse_video(item)
    assert v.views == 1200 and v.likes is None and v.comments == 5
    assert v.license == "creativeCommon" and v.duration_seconds == 30
    assert v.published_at == datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    assert yt.parse_video({"id": "v2"}).license is None


def test_search_params_and_quota_hook():
    calls = []
    s = FakeSession().on("GET", "/search", R(200, {"items": [{"id": {"videoId": "a"}}, {"id": {"kind": "x"}}]}))
    c = yt.YouTubeData("KEY", session=s, on_call=lambda k, u: calls.append(k))
    ids = c.search("robotics", max_results=500, creative_commons_only=True,
                   published_after=datetime(2026, 12, 1, tzinfo=timezone.utc))
    assert ids == ["a"] and calls == ["search"]
    p = s.calls[0][2]["params"]
    assert p["maxResults"] == 50 and p["videoLicense"] == "creativeCommon"
    assert p["publishedAfter"] == "2026-12-01T00:00:00Z" and p["type"] == "video"


def test_budget_blocks_before_calling():
    s = FakeSession()
    c = yt.YouTubeData("KEY", session=s, allow_call=lambda kind: kind != "search")
    with pytest.raises(yt.QuotaExceeded):
        c.search("x")
    assert s.calls == []


def test_videos_batches_of_50():
    s = FakeSession()
    s.on("GET", "/videos", R(200, {"items": []})).on("GET", "/videos", R(200, {"items": []}))
    yt.YouTubeData("KEY", session=s).videos([str(i) for i in range(51)])
    assert len(s.calls) == 2


def test_missing_key_is_not_connected():
    with pytest.raises(PermanentError, match="Not connected"):
        yt.YouTubeData("")


def test_http_errors_split():
    s = FakeSession().on("GET", "/search", R(403, text="quotaExceeded"))
    with pytest.raises(PermanentError):
        yt.YouTubeData("K", session=s).search("x")
    s = FakeSession().on("GET", "/search", R(503, text=""))
    with pytest.raises(TransientError):
        yt.YouTubeData("K", session=s).search("x")


def test_auth_url_has_minimal_scopes_and_offline():
    u = urlparse(oauth.build_auth_url("cid", "https://app/cb", "STATE"))
    q = parse_qs(u.query)
    assert q["access_type"] == ["offline"] and q["state"] == ["STATE"]
    assert q["scope"][0].split() == [oauth.SCOPE_UPLOAD, oauth.SCOPE_READONLY]
    q2 = parse_qs(urlparse(oauth.build_auth_url("cid", "r", "s", with_analytics=True)).query)
    assert oauth.SCOPE_ANALYTICS in q2["scope"][0]


def test_token_exchange_and_refresh():
    s = FakeSession().on("POST", "oauth2.googleapis.com/token",
                         R(200, {"access_token": "a", "refresh_token": "r", "expires_in": 3600, "scope": "x"}))
    t = oauth.exchange_code("c", "s", "r", "code", session=s)
    assert t["refresh_token"] == "r" and t["expires_at"] > datetime.now(timezone.utc)
    s.on("POST", "oauth2.googleapis.com/token", R(400, text='{"error":"invalid_grant"}'))
    with pytest.raises(oauth.TokenRevoked):
        oauth.refresh_access_token("c", "s", "r", session=s)
    s.on("POST", "oauth2.googleapis.com/token", R(200, {"expires_in": 1}))
    with pytest.raises(PermanentError):
        oauth.exchange_code("c", "s", "r", "code", session=s)


def test_error_messages_do_not_leak_tokens():
    s = FakeSession().on("POST", "oauth2.googleapis.com/token", R(400, text="bad"))
    with pytest.raises(oauth.TokenRevoked) as e:
        oauth.refresh_access_token("c", "SECRETVALUE", "REFRESHVALUE", session=s)
    assert "SECRETVALUE" not in str(e.value) and "REFRESHVALUE" not in str(e.value)


def test_video_resource_and_scheduling():
    r = upload.build_video_resource("t", "d", ["a"], "28", "public", False)
    assert r["status"] == {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    r = upload.build_video_resource("t", "d", [], "28", "public", True, "2026-12-10T10:00:00Z")
    assert r["status"]["privacyStatus"] == "private" and r["status"]["publishAt"] == "2026-12-10T10:00:00Z"


def test_range_header():
    assert upload.parse_range_header("bytes=0-524287") == 524288
    assert upload.parse_range_header(None) == 0


def test_start_session_errors():
    s = FakeSession().on("POST", "upload/youtube", R(200, headers={"Location": "https://up/1"}))
    assert upload.start_session("tok", {}, 10, session=s) == "https://up/1"
    assert s.calls[0][2]["headers"]["X-Upload-Content-Length"] == "10"
    s.on("POST", "upload/youtube", R(403, text="quotaExceeded"))
    with pytest.raises(upload.QuotaExhausted):
        upload.start_session("tok", {}, 10, session=s)
    s.on("POST", "upload/youtube", R(503))
    with pytest.raises(TransientError):
        upload.start_session("tok", {}, 10, session=s)


def _file(tmp_path, size):
    p = tmp_path / "c.mp4"
    p.write_bytes(os.urandom(size))
    return str(p)


def test_upload_chunks_and_confirms_success(tmp_path):
    size = upload.CHUNK + 100
    path = _file(tmp_path, size)
    s = FakeSession()
    s.on("PUT", "up/1", R(308, headers={"Range": f"bytes=0-{upload.CHUNK - 1}"}))
    s.on("PUT", "up/1", R(201, {"id": "YTID"}))
    seen = []
    body = upload.upload_file("tok", "https://up/1", path, session=s, progress=lambda a, b: seen.append((a, b)))
    assert body["id"] == "YTID"
    ranges = [c[2]["headers"]["Content-Range"] for c in s.calls]
    assert ranges == [f"bytes 0-{upload.CHUNK - 1}/{size}", f"bytes {upload.CHUNK}-{size - 1}/{size}"]
    assert seen[-1] == (size, size)


def test_upload_resumes_after_5xx(tmp_path):
    path = _file(tmp_path, 1000)
    s = FakeSession()
    s.on("PUT", "up/1", R(503))
    s.on("PUT", "up/1", R(308, headers={}))        # status query: nothing received
    s.on("PUT", "up/1", R(200, {"id": "ID2"}))
    assert upload.upload_file("t", "https://up/1", path, session=s, sleep=lambda x: None)["id"] == "ID2"
    assert s.calls[1][2]["headers"]["Content-Range"] == "bytes */1000"


def test_upload_never_reuploads_if_already_complete(tmp_path):
    path = _file(tmp_path, 1000)
    s = FakeSession()
    s.on("PUT", "up/1", requests.ConnectionError("dropped"))
    s.on("PUT", "up/1", R(200, {"id": "DONE"}))     # status query reveals it finished
    out = upload.upload_file("t", "https://up/1", path, session=s, sleep=lambda x: None)
    assert out["id"] == "DONE" and len(s.calls) == 2


def test_upload_gives_up_and_flags_permanent_errors(tmp_path):
    path = _file(tmp_path, 10)
    s = FakeSession()
    for _ in range(20):
        s.on("PUT", "up/1", R(503))
    with pytest.raises(TransientError):
        upload.upload_file("t", "https://up/1", path, session=s, sleep=lambda x: None, max_resume_attempts=2)
    s = FakeSession().on("PUT", "up/1", R(404))
    with pytest.raises(PermanentError, match="expired"):
        upload.upload_file("t", "https://up/1", path, session=s)
    s = FakeSession().on("PUT", "up/1", R(201, {}))
    with pytest.raises(PermanentError, match="no video id"):
        upload.upload_file("t", "https://up/1", path, session=s)


def test_download_bounded(tmp_path):
    s = FakeSession().on("GET", "cdn", R(200, chunks=[b"a" * 10, b"b" * 10]))
    n = upload.download_to_file("https://cdn/x", str(tmp_path / "o.mp4"), session=s)
    assert n == 20
    s = FakeSession().on("GET", "cdn", R(200, chunks=[b"a" * 10]))
    with pytest.raises(PermanentError):
        upload.download_to_file("https://cdn/x", str(tmp_path / "o2.mp4"), session=s, max_bytes=5)
