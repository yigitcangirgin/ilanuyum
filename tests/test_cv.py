"""Tests for CV upload, indexing and the index_cv task."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.routers.me as me_router
import app.tasks as tasks
from app.models import CV, Chunk, User
from app.routers.me import ensure_queue as original_ensure_queue
from tests.fakes import CV as CV_TEXT
from tests.fakes import FakeEmbedder, make_pdf

Headers = dict[str, str]

LONG_CV = "\n".join(
    [
        "Python backend developer with five years of experience.",
        "Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL.",
        "Deployed services with Docker and wrote tests with pytest.",
    ]
)


def upload(
    client: TestClient,
    headers: Headers,
    data: bytes | None = None,
    content_type: str = "application/pdf",
    filename: str = "cv.pdf",
) -> Any:
    payload = make_pdf(LONG_CV) if data is None else data
    return client.post("/me/cv", files={"file": (filename, payload, content_type)}, headers=headers)


def count(session_maker: sessionmaker[Session], model: type) -> int:
    with session_maker() as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def test_upload_cv_indexes_it(client: TestClient, auth_headers: Headers) -> None:
    response = upload(client, auth_headers)
    assert response.status_code == 202

    cv = client.get("/me/cv", headers=auth_headers).json()
    assert cv["indexed"] is True
    assert cv["chunk_count"] > 0
    assert cv["filename"] == "cv.pdf"


def test_new_cv_replaces_the_old_one_and_its_chunks(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    upload(client, auth_headers)

    upload(
        client,
        auth_headers,
        make_pdf("Rust systems programmer with embedded experience."),
        filename="new.pdf",
    )

    cv = client.get("/me/cv", headers=auth_headers).json()
    assert cv["filename"] == "new.pdf"
    with session_maker() as db:
        owners = set(db.scalars(select(Chunk.cv_id)).all())
        assert db.scalar(select(func.count()).select_from(CV)) == 1
    assert owners == {cv["id"]}


def test_delete_cv_removes_chunks(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    upload(client, auth_headers)

    assert client.delete("/me/cv", headers=auth_headers).status_code == 204

    assert client.get("/me/cv", headers=auth_headers).status_code == 404
    assert client.delete("/me/cv", headers=auth_headers).status_code == 404
    assert count(session_maker, Chunk) == 0


def test_scanned_pdf_without_text_is_rejected(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    response = upload(client, auth_headers, make_pdf(""))

    assert response.status_code == 422
    assert "No text found" in response.json()["detail"]
    assert count(session_maker, CV) == 0


def test_not_a_pdf_is_rejected(client: TestClient, auth_headers: Headers) -> None:
    assert upload(client, auth_headers, b"hello", "text/plain").status_code == 415
    assert upload(client, auth_headers, b"hello world", "application/pdf").status_code == 415


def test_too_large_file_is_rejected(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    big = b"%PDF-1.4\n" + b"0" * (2 * 1024 * 1024)

    assert upload(client, auth_headers, big).status_code == 413
    assert count(session_maker, CV) == 0


def test_broken_pdf_is_rejected(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    response = upload(client, auth_headers, b"%PDF-1.4\nthis is not really a pdf")

    assert response.status_code == 422
    assert response.json()["detail"] == "Could not read the PDF"
    assert count(session_maker, CV) == 0


def test_failed_upload_keeps_the_previous_cv(client: TestClient, auth_headers: Headers) -> None:
    upload(client, auth_headers)
    before = client.get("/me/cv", headers=auth_headers).json()

    assert upload(client, auth_headers, make_pdf("")).status_code == 422
    assert upload(client, auth_headers, b"nope", "text/plain").status_code == 415

    assert client.get("/me/cv", headers=auth_headers).json() == before


def test_queue_down_returns_503_and_stores_nothing(
    client: TestClient,
    auth_headers: Headers,
    session_maker: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.index_cv, "delay", broker_down)
    monkeypatch.setattr(me_router, "ensure_queue", broker_down)

    assert upload(client, auth_headers).status_code == 503
    assert count(session_maker, CV) == 0
    assert count(session_maker, Chunk) == 0


def test_queue_down_keeps_the_previous_cv(
    client: TestClient,
    auth_headers: Headers,
    session_maker: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    upload(client, auth_headers)
    before = client.get("/me/cv", headers=auth_headers).json()
    chunks_before = count(session_maker, Chunk)
    monkeypatch.setattr(tasks.index_cv, "delay", broker_down)
    monkeypatch.setattr(me_router, "ensure_queue", broker_down)

    assert upload(client, auth_headers, make_pdf("Other CV text here.")).status_code == 503

    after = client.get("/me/cv", headers=auth_headers).json()
    assert after == before
    assert after["indexed"] is True
    assert count(session_maker, Chunk) == chunks_before > 0


def test_concurrent_upload_returns_409(
    client: TestClient,
    auth_headers: Headers,
    session_maker: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = me_router._current_cv

    def lookup_then_race(db: Any, user: Any) -> Any:
        found = real(db, user)
        with session_maker() as other:
            other.add(CV(owner_id=user.id, filename="race.pdf", text="x", indexed=False))
            other.commit()
        return found

    monkeypatch.setattr(me_router, "_current_cv", lookup_then_race)

    response = upload(client, auth_headers)

    assert response.status_code == 409
    assert response.json()["detail"] == "Another CV upload is in progress, try again"
    assert count(session_maker, CV) == 1


def test_index_cv_ignores_deleted_cv(client: TestClient, fake_embedder: FakeEmbedder) -> None:
    tasks.index_cv(12345)

    assert fake_embedder.calls == []


def test_index_cv_does_not_write_chunks_for_a_cv_deleted_mid_task(
    client: TestClient,
    auth_headers: Headers,
    session_maker: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with session_maker() as db:
        user_id = db.scalar(select(User.id))
        cv = CV(owner_id=user_id, filename="cv.pdf", text=CV_TEXT, indexed=False)
        db.add(cv)
        db.commit()
        cv_id = cv.id

    class DeletingEmbedder(FakeEmbedder):
        def embed(self, texts: list[str]) -> list[list[float]]:
            with session_maker() as other:
                other.delete(other.get(CV, cv_id))
                other.commit()
            return super().embed(texts)

    monkeypatch.setattr(tasks, "embedder_factory", DeletingEmbedder)

    tasks.index_cv(cv_id)

    assert count(session_maker, Chunk) == 0


def test_cv_endpoints_require_auth(client: TestClient) -> None:
    assert client.get("/me/cv").status_code == 401
    assert client.delete("/me/cv").status_code == 401
    files = {"file": ("cv.pdf", make_pdf(LONG_CV), "application/pdf")}
    assert client.post("/me/cv", files=files).status_code == 401


def test_users_only_see_their_own_cv(
    client: TestClient, auth_headers: Headers, other_auth_headers: Headers
) -> None:
    upload(client, auth_headers)

    assert client.get("/me/cv", headers=other_auth_headers).status_code == 404
    assert client.delete("/me/cv", headers=other_auth_headers).status_code == 404
    assert client.get("/me/cv", headers=auth_headers).status_code == 200


def test_ensure_queue_skips_the_broker_when_eager(monkeypatch: pytest.MonkeyPatch) -> None:
    def broker_touched(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("broker must not be contacted")

    monkeypatch.setattr(me_router.celery_app, "connection_for_write", broker_touched)
    monkeypatch.setattr(me_router.settings, "task_always_eager", True)

    original_ensure_queue()
