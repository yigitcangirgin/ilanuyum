"""Redis cache and rate limiting, with fakeredis and a Redis that is down."""

import json
from typing import Any

import fakeredis
import pytest
from fakes import JOB, VALID_ANSWER, FakeLLM
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

import app.cache as cache
import app.tasks as tasks
from app.config import settings


class BrokenRedis:
    def __getattr__(self, name: str) -> Any:
        def fail(*args: Any, **kwargs: Any) -> Any:
            raise RedisConnectionError("redis is down")

        return fail


@pytest.fixture
def redis() -> fakeredis.FakeRedis:
    return cache.get_redis()


# ---------- helpers ----------


def test_cached_json_computes_once(redis):
    calls = []

    def compute() -> dict[str, int]:
        calls.append(1)
        return {"total": 3}

    assert cache.cached_json(redis, "k", 60, compute) == {"total": 3}
    assert cache.cached_json(redis, "k", 60, compute) == {"total": 3}
    assert len(calls) == 1
    assert 0 < redis.ttl("k") <= 60


def test_cached_json_falls_back_when_redis_is_down():
    assert cache.cached_json(BrokenRedis(), "k", 60, lambda: [1, 2]) == [1, 2]


def test_invalidate_user_removes_both_keys(redis):
    redis.set("stats:7", "x")
    redis.set("skills:7", "x")
    redis.set("stats:8", "x")

    cache.invalidate_user(redis, 7)

    assert redis.exists("stats:7", "skills:7") == 0
    assert redis.exists("stats:8") == 1


def test_invalidate_user_ignores_redis_errors():
    cache.invalidate_user(BrokenRedis(), 7)


def test_rate_limit_allows_up_to_the_limit(redis):
    assert cache.check_rate_limit(redis, 1, limit=2) is None
    assert cache.check_rate_limit(redis, 1, limit=2) is None

    retry_after = cache.check_rate_limit(redis, 1, limit=2)

    assert retry_after is not None
    assert 0 < retry_after <= 3600


def test_rate_limit_is_per_user(redis):
    cache.check_rate_limit(redis, 1, limit=1)

    assert cache.check_rate_limit(redis, 2, limit=1) is None


def test_rate_limit_key_expires_with_the_window(redis):
    cache.check_rate_limit(redis, 1, limit=5, window=60)

    (key,) = redis.keys("rl:match:1:*")
    assert 0 < redis.ttl(key) <= 60


def test_rate_limit_fails_open_when_redis_is_down():
    assert cache.check_rate_limit(BrokenRedis(), 1, limit=0) is None


# ---------- endpoints ----------


def _user_id(client: TestClient, headers: dict[str, str]) -> int:
    return client.get("/auth/me", headers=headers).json()["id"]


def test_stats_are_cached_and_invalidated(client, auth_headers, make_application, redis):
    user_id = _user_id(client, auth_headers)

    assert client.get("/applications/stats", headers=auth_headers).json()["total"] == 0
    assert redis.exists(f"stats:{user_id}")

    make_application(auth_headers)

    assert not redis.exists(f"stats:{user_id}")
    assert client.get("/applications/stats", headers=auth_headers).json()["total"] == 1


@pytest.mark.parametrize("method", ["patch", "put", "delete"])
def test_writes_invalidate_stats(client, auth_headers, make_application, redis, method):
    user_id = _user_id(client, auth_headers)
    created = make_application(auth_headers)
    client.get("/applications/stats", headers=auth_headers)
    body = {"company": "Acme", "position": "Dev", "status": "interview"}

    if method == "delete":
        client.delete(f"/applications/{created['id']}", headers=auth_headers)
    else:
        getattr(client, method)(f"/applications/{created['id']}", json=body, headers=auth_headers)

    assert not redis.exists(f"stats:{user_id}")


def test_skill_stats_refresh_after_extraction(client, auth_headers, make_application):
    assert client.get("/applications/skills/stats", headers=auth_headers).json() == []

    make_application(auth_headers, job_description="Python and Docker")

    skills = client.get("/applications/skills/stats", headers=auth_headers).json()
    assert {item["skill"] for item in skills} == {"Docker", "Python"}


def _install_llm(monkeypatch: pytest.MonkeyPatch, answers: int) -> None:
    fake = FakeLLM(*[json.dumps(VALID_ANSWER)] * answers)
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setattr(tasks, "llm_factory", lambda: fake)


def test_match_is_rate_limited(client, auth_headers, make_application, monkeypatch):
    _install_llm(monkeypatch, answers=3)
    monkeypatch.setattr(settings, "match_rate_limit_per_hour", 2)
    application = make_application(auth_headers, job_description=JOB)
    url = f"/applications/{application['id']}/match"
    body = {"cv_text": "Python backend developer with FastAPI and PostgreSQL experience. " * 2}

    assert client.post(url, json=body, headers=auth_headers).status_code == 202
    assert client.post(url, json=body, headers=auth_headers).status_code == 202
    response = client.post(url, json=body, headers=auth_headers)

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0
    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)
    assert len(history.json()) == 2


def test_api_keeps_working_when_redis_is_down(client, auth_headers, make_application, monkeypatch):
    _install_llm(monkeypatch, answers=1)
    monkeypatch.setattr(cache, "_client", BrokenRedis())

    created = make_application(auth_headers, job_description=JOB)
    stats = client.get("/applications/stats", headers=auth_headers)
    skills = client.get("/applications/skills/stats", headers=auth_headers)
    match = client.post(
        f"/applications/{created['id']}/match",
        json={"cv_text": "Python backend developer with FastAPI and PostgreSQL experience. " * 2},
        headers=auth_headers,
    )

    assert stats.status_code == 200 and stats.json()["total"] == 1
    assert skills.status_code == 200
    assert match.status_code == 202


def test_global_limit_counts_across_callers():
    r = fakeredis.FakeRedis(decode_responses=True)
    assert cache.check_global_limit(r, "match", 2, 86400) is None
    assert cache.check_global_limit(r, "match", 2, 86400) is None
    assert cache.check_global_limit(r, "match", 2, 86400) is not None


def test_global_limit_zero_is_off():
    r = fakeredis.FakeRedis(decode_responses=True)
    assert all(cache.check_global_limit(r, "match", 0, 86400) is None for _ in range(5))


def test_global_limit_names_are_separate():
    r = fakeredis.FakeRedis(decode_responses=True)
    assert cache.check_global_limit(r, "match", 1, 86400) is None
    assert cache.check_global_limit(r, "demo", 1, 3600) is None
