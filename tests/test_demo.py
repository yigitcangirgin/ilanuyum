"""Per-visitor demo sandbox: seeded data, isolation, limits and cleanup."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.demo import DEMO_EMAIL_DOMAIN, DEMO_POSTINGS, purge_expired_demo_users
from app.models import CV, Application, User


@pytest.fixture
def demo_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "demo_enabled", True)


def _demo_headers(client: TestClient) -> dict[str, str]:
    response = client.post("/auth/demo")
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_demo_disabled_returns_404(client: TestClient) -> None:
    assert client.post("/auth/demo").status_code == 404


def test_demo_creates_seeded_user(client: TestClient, demo_on: None) -> None:
    headers = _demo_headers(client)

    applications = client.get("/applications", headers=headers).json()
    assert len(applications) == len(DEMO_POSTINGS)
    cv = client.get("/me/cv", headers=headers).json()
    assert cv["filename"] == "sample_cv.pdf"
    me = client.get("/auth/me", headers=headers).json()
    assert me["email"].endswith(f"@{DEMO_EMAIL_DOMAIN}")


def test_demo_users_are_isolated(client: TestClient, demo_on: None) -> None:
    first = _demo_headers(client)
    second = _demo_headers(client)

    first_app = client.get("/applications", headers=first).json()[0]
    assert client.get(f"/applications/{first_app['id']}", headers=second).status_code == 404
    assert (
        client.get("/auth/me", headers=first).json()["email"]
        != client.get("/auth/me", headers=second).json()["email"]
    )


def test_demo_hourly_limit(
    client: TestClient, demo_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "demo_hourly_limit", 1)
    assert client.post("/auth/demo").status_code == 200
    response = client.post("/auth/demo")
    assert response.status_code == 429
    assert "Too many demo sessions" in response.json()["detail"]


def test_demo_user_cannot_log_in_with_password(client: TestClient, demo_on: None) -> None:
    email = client.get("/auth/me", headers=_demo_headers(client)).json()["email"]
    response = client.post("/auth/login", data={"username": email, "password": "password123"})
    assert response.status_code == 401


def test_purge_removes_only_expired_demo_users(session_maker: sessionmaker[Session]) -> None:
    now = datetime.now(UTC)
    with session_maker() as db:
        old_demo = User(
            email=f"demo-old@{DEMO_EMAIL_DOMAIN}",
            hashed_password="x",
            created_at=now - timedelta(hours=25),
        )
        old_demo.applications.append(Application(company="Acme", position="Dev"))
        new_demo = User(email=f"demo-new@{DEMO_EMAIL_DOMAIN}", hashed_password="x", created_at=now)
        old_regular = User(
            email="alice@example.com", hashed_password="x", created_at=now - timedelta(days=30)
        )
        db.add_all([old_demo, new_demo, old_regular])
        db.flush()
        db.add(CV(owner_id=old_demo.id, filename="sample_cv.pdf", text="cv"))
        db.commit()

        assert purge_expired_demo_users(db, now=now) == 1

        emails = set(db.scalars(select(User.email)))
        assert emails == {f"demo-new@{DEMO_EMAIL_DOMAIN}", "alice@example.com"}
        assert db.scalars(select(CV)).all() == []
        assert db.scalars(select(Application)).all() == []


def test_demo_postings_are_written_as_bullet_lists() -> None:
    from app.chunking import split_into_chunks

    for posting in DEMO_POSTINGS:
        assert len(split_into_chunks(posting["job_description"])) >= 3, posting["company"]
