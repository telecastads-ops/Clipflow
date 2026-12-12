from datetime import datetime, timedelta, timezone

import pytest

from app.services import editing
from app.services import metadata as md
from app.services.http import PermanentError

UTC = timezone.utc


def test_trim_range_validation():
    assert editing.validate_range(None, None, 60) == []
    assert editing.validate_range(5, 20, 60) == []
    assert editing.validate_range(-1, 20, 60)
    assert editing.validate_range(10, 10.5, 60)          # shorter than 1 s
    assert editing.validate_range(10, 90, 60)            # past the end
    assert editing.validate_range(70, None, 60)          # start past end


def test_ffmpeg_args_are_numeric_and_listed():
    args = editing.build_ffmpeg_args("/in.mp4", "/out.mp4", 2.5, 30.0)
    assert args[0] == "ffmpeg" and "/in.mp4" in args and args[-1] == "/out.mp4"
    assert args[args.index("-ss") + 1] == "2.500" and args[args.index("-to") + 1] == "30.000"
    assert "-to" not in editing.build_ffmpeg_args("/in.mp4", "/o.mp4", 0, None)


def test_trim_without_ffmpeg_is_refused_clearly(monkeypatch):
    monkeypatch.setattr(editing.shutil, "which", lambda _: None)
    with pytest.raises(PermanentError, match="ffmpeg is not installed"):
        editing.trim("/a", "/b", 0, 5)


def test_effective_duration_after_trim():
    assert md.effective_duration(120, 10, 70) == 60
    assert md.effective_duration(120, None, None) == 120
    assert md.effective_duration(None, 0, None) is None
    assert md.effective_duration(200, 0, 90) == 90    # trimmed short becomes Shorts-eligible


def test_sync_due_by_interval(monkeypatch):
    pytest.importorskip("sqlalchemy")
    from app.jobs import sync
    from app.config import Settings

    class St:
        last_run_at = None

    class Db:
        pass

    monkeypatch.setattr(sync, "get_state", lambda db: St())
    s = Settings(**{**{k: "" for k in []}, **dict(
        app_env="development", database_url="x", secret_key="", token_encryption_key="", owner_email="",
        owner_password="", frontend_origin="", cookie_secure=False, cookie_samesite="lax", youtube_api_key="",
        google_client_id="", google_client_secret="", google_redirect_uri="", klap_api_key="", vizard_api_key="",
        opusclip_api_key="", max_job_attempts=5, poll_interval_seconds=30, sync_interval_minutes=20,
        clip_processing_timeout_hours=6, data_dir="/tmp")})
    monkeypatch.setattr(sync, "get_settings", lambda: s)
    now = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    assert sync.sync_due(Db(), now)                       # never run
    St.last_run_at = now - timedelta(minutes=19)
    assert not sync.sync_due(Db(), now)
    St.last_run_at = now - timedelta(minutes=20)
    assert sync.sync_due(Db(), now)


def test_sync_slot_is_minute_floor():
    pytest.importorskip("sqlalchemy")
    from app.jobs.sync import sync_slot
    assert sync_slot(datetime(2026, 12, 12, 12, 7, 33, 9, tzinfo=UTC)) == datetime(2026, 12, 12, 12, 7, tzinfo=UTC)
