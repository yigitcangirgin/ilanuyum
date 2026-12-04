"""Shared fixtures: in-memory DB, TestClient, authenticated users, application factory."""

import os
from collections.abc import Callable, Iterator
from typing import Any

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.cache as cache
import app.models  # noqa: F401  # tabloların Base'e kayıt olması için
import app.routers.me as me_router
import app.tasks as tasks
from app.database import Base, get_db
from app.main import app
from app.worker import celery_app
from tests.fakes import FakeEmbedder

PASSWORD = "supersecret1"
USER_EMAIL = "alice@example.com"
OTHER_EMAIL = "bob@example.com"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if os.environ.get("TEST_DATABASE_URL"):
        return
    skip_pg = pytest.mark.skip(reason="TEST_DATABASE_URL is not set")
    for item in items:
        if "pg" in item.keywords:
            item.add_marker(skip_pg)


@pytest.fixture(autouse=True, scope="session")
def celery_eager() -> Iterator[None]:
    celery_app.conf.update(task_always_eager=True)
    yield
    celery_app.conf.update(task_always_eager=False)


@pytest.fixture(autouse=True)
def fake_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache, "_client", fakeredis.FakeRedis(decode_responses=True))


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch: pytest.MonkeyPatch) -> FakeEmbedder:
    embedder = FakeEmbedder()
    monkeypatch.setattr(tasks, "embedder_factory", lambda: embedder)
    return embedder


@pytest.fixture(autouse=True)
def queue_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(me_router, "ensure_queue", lambda: None)


@pytest.fixture
def session_maker() -> Iterator[sessionmaker[Session]]:
    # StaticPool: tüm bağlantılar aynı in-memory veritabanını görür.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(
    session_maker: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(tasks, "session_factory", session_maker)

    def override_get_db() -> Iterator[Any]:
        db = session_maker()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register_and_login(client: TestClient, email: str) -> dict[str, str]:
    client.post("/auth/register", json={"email": email, "password": PASSWORD})
    response = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    return register_and_login(client, USER_EMAIL)


@pytest.fixture
def other_auth_headers(client: TestClient) -> dict[str, str]:
    return register_and_login(client, OTHER_EMAIL)


@pytest.fixture
def make_application(client: TestClient) -> Callable[..., dict[str, Any]]:
    """Factory: create an application via the API and return its JSON."""

    def _make(headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
        payload = {"company": "Acme", "position": "Backend Developer", **overrides}
        response = client.post("/applications", json=payload, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    return _make
