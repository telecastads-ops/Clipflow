"""Smoke test: the app and worker modules import and the routes exist. No database needed.
Skipped automatically when web/DB dependencies are not installed (e.g. offline sandbox)."""
import importlib

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("fastapi")


def test_modules_import():
    for mod in ["app.main", "app.worker", "app.jobs.handlers", "app.jobs.sync", "app.services.discovery",
                "app.services.publishing", "app.services.clipping", "app.services.rights_db"]:
        importlib.import_module(mod)


def test_routes_present():
    from app.main import app
    paths = {r.path for r in app.routes}
    for p in ["/api/health", "/api/auth/login", "/api/discovery/search", "/api/publish/manual",
              "/api/publish/auto", "/api/oauth/youtube/callback", "/api/clipping/jobs", "/api/settings"]:
        assert p in paths, p


def test_auto_publish_default_off_in_model():
    from app.models import UserSettings
    col = UserSettings.__table__.c.auto_publish_enabled
    assert col.default.arg is False
