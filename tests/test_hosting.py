"""Hosting without Redis, the redirect from an old address and the Vercel build step."""

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.cache as cache
from app.config import settings
from app.counters import DatabaseCounters
from app.models import RateCounter

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def counters(session_maker: sessionmaker[Session]) -> DatabaseCounters:
    return DatabaseCounters(session_maker)


def test_database_counters_enforce_the_limit(counters: DatabaseCounters) -> None:
    allowed = [cache.check_rate_limit(counters, 1, limit=2) for _ in range(2)]
    assert allowed == [None, None]
    assert cache.check_rate_limit(counters, 1, limit=2) > 0
    assert cache.check_rate_limit(counters, 2, limit=2) is None


def test_expired_windows_are_removed(
    counters: DatabaseCounters, session_maker: sessionmaker[Session]
) -> None:
    counters.incr("old")
    counters.expire("old", -1)
    counters.incr("new")
    counters.expire("new", 60)
    with session_maker() as db:
        assert db.scalars(select(RateCounter.key)).all() == ["new"]


def test_cached_values_are_computed_again(counters: DatabaseCounters) -> None:
    calls: list[int] = []
    for _ in range(2):
        cache.cached_json(counters, "stats:1", 60, lambda: calls.append(1))
    cache.invalidate_user(counters, 1)
    assert len(calls) == 2


def test_the_store_follows_the_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache, "_client", None)
    monkeypatch.setattr(settings, "rate_limit_store", "database")
    assert isinstance(cache.get_redis(), DatabaseCounters)


def test_demo_limit_without_redis(
    client: TestClient, counters: DatabaseCounters, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cache, "_client", counters)
    monkeypatch.setattr(settings, "demo_enabled", True)
    monkeypatch.setattr(settings, "demo_hourly_limit", 1)
    codes = [client.post("/auth/demo").status_code for _ in range(2)]
    assert codes[0] < 300
    assert codes[1] == 429


def test_old_address_redirects_everything_but_health(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "moved_to", "https://new.example/")
    response = client.get("/app?tab=cv", follow_redirects=False)
    assert response.status_code == 308
    assert response.headers["location"] == "https://new.example/app?tab=cv"
    # A path that looks like a host must stay on the new site.
    response = client.get("//evil.example/x", follow_redirects=False)
    assert response.headers["location"].startswith("https://new.example/")
    assert client.get("/health", follow_redirects=False).status_code == 200


def _build_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("build", ROOT / "deploy/vercel/build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_vercel_build_migrates_only_production(monkeypatch: pytest.MonkeyPatch) -> None:
    build, commands = _build_script(), []
    monkeypatch.setattr(build.subprocess, "run", lambda args, check: commands.append(args[2:]))
    for name in build.REQUIRED:
        monkeypatch.setenv(name, "x")

    monkeypatch.setenv("VERCEL_ENV", "preview")
    build.main()
    assert commands == []

    monkeypatch.setenv("VERCEL_ENV", "production")
    build.main()
    assert commands == [["alembic", "upgrade", "head"], ["app.startup"]]

    monkeypatch.delenv("SECRET_KEY")
    with pytest.raises(SystemExit, match="SECRET_KEY"):
        build.main()
