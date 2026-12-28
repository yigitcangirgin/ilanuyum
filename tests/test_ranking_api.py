"""Tests for GET /me/matches, the free CV-to-posting ranking."""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from app.models import CV, Application
from tests.fakes import make_pdf

Headers = dict[str, str]

CV_TEXT = "\n".join(
    [
        "Python backend developer with five years of experience.",
        "Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL.",
        "Deployed services with Docker and wrote tests with pytest.",
    ]
)
PYTHON_POSTING = (
    "Python backend developer with five years of experience.\n"
    "Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL."
)
JAVA_POSTING = (
    "Senior Java engineer for Spring Boot microservices.\n"
    "Hands-on Kafka and Hibernate expertise required."
)

MakeApplication = Callable[..., dict[str, Any]]


def upload_cv(client: TestClient, headers: Headers, text: str = CV_TEXT) -> None:
    response = client.post(
        "/me/cv", files={"file": ("cv.pdf", make_pdf(text), "application/pdf")}, headers=headers
    )
    assert response.status_code == 202


def test_matches_rank_postings_by_cv_coverage(
    client: TestClient, auth_headers: Headers, make_application: MakeApplication
) -> None:
    upload_cv(client, auth_headers)
    java = make_application(auth_headers, position="Java", job_description=JAVA_POSTING)
    python = make_application(auth_headers, position="Python", job_description=PYTHON_POSTING)

    body = client.get("/me/matches", headers=auth_headers).json()

    assert [item["application_id"] for item in body["items"]] == [python["id"], java["id"]]
    assert body["items"][0]["score"] > body["items"][1]["score"]
    assert body["items"][0]["position"] == "Python"
    assert body["not_indexed"] == []


def test_evidence_points_to_the_closest_cv_sentence(
    client: TestClient, auth_headers: Headers, make_application: MakeApplication
) -> None:
    upload_cv(client, auth_headers)
    make_application(
        auth_headers,
        job_description="Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL.",
    )

    item = client.get("/me/matches", headers=auth_headers).json()["items"][0]

    top = item["evidence"][0]
    assert "FastAPI" in top["cv_text"]
    assert top["similarity"] == round(top["similarity"], 2)
    assert top["similarity"] > 0.9
    assert len(item["evidence"]) <= 5


def test_without_cv_returns_409(client: TestClient, auth_headers: Headers) -> None:
    response = client.get("/me/matches", headers=auth_headers)
    assert response.status_code == 409
    assert "Upload a CV" in response.json()["detail"]


def test_unindexed_cv_returns_409(
    client: TestClient, auth_headers: Headers, session_maker: sessionmaker[Session]
) -> None:
    upload_cv(client, auth_headers)
    with session_maker() as db:
        db.execute(update(CV).values(indexed=False))
        db.commit()

    response = client.get("/me/matches", headers=auth_headers)
    assert response.status_code == 409
    assert "indexed" in response.json()["detail"]


def test_unindexed_postings_are_listed_separately(
    client: TestClient,
    auth_headers: Headers,
    make_application: MakeApplication,
    session_maker: sessionmaker[Session],
) -> None:
    upload_cv(client, auth_headers)
    ready = make_application(auth_headers, job_description=PYTHON_POSTING)
    pending = make_application(auth_headers, job_description=JAVA_POSTING)
    make_application(auth_headers)
    with session_maker() as db:
        db.execute(update(Application).where(Application.id == pending["id"]).values(indexed=False))
        db.commit()

    body = client.get("/me/matches", headers=auth_headers).json()

    assert [item["application_id"] for item in body["items"]] == [ready["id"]]
    assert body["not_indexed"] == [pending["id"]]


def test_limit_is_validated_and_applied(
    client: TestClient, auth_headers: Headers, make_application: MakeApplication
) -> None:
    upload_cv(client, auth_headers)
    for _ in range(3):
        make_application(auth_headers, job_description=PYTHON_POSTING)

    assert len(client.get("/me/matches?limit=2", headers=auth_headers).json()["items"]) == 2
    assert client.get("/me/matches?limit=0", headers=auth_headers).status_code == 422
    assert client.get("/me/matches?limit=51", headers=auth_headers).status_code == 422


def test_other_users_cv_and_postings_are_never_used(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: MakeApplication,
) -> None:
    upload_cv(client, auth_headers, "Gardener who plants tulips and roses every spring.")
    mine = make_application(auth_headers, job_description=PYTHON_POSTING)
    before = client.get("/me/matches", headers=auth_headers).json()

    upload_cv(client, other_auth_headers)
    make_application(other_auth_headers, job_description=PYTHON_POSTING)

    after = client.get("/me/matches", headers=auth_headers).json()
    assert after == before
    assert [item["application_id"] for item in after["items"]] == [mine["id"]]
    assert after["items"][0]["score"] == 0


def test_matches_require_auth(client: TestClient) -> None:
    assert client.get("/me/matches").status_code == 401


def test_evidence_flags_gaps_and_is_capped_at_five(
    client: TestClient, auth_headers: Headers, make_application: MakeApplication
) -> None:
    upload_cv(client, auth_headers)
    posting = "\n".join(
        [
            "Python backend developer with five years of experience.",
            "Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL.",
            "Senior Java engineer for Spring Boot microservices.",
            "Hands-on Kafka and Hibernate expertise required.",
            "Experience with Kubernetes cluster operations and Helm charts.",
            "Strong background in machine learning and statistics.",
            "Fluent in Mandarin and Portuguese for customer calls.",
        ]
    )
    make_application(auth_headers, job_description=posting)

    item = client.get("/me/matches", headers=auth_headers).json()["items"][0]

    assert item["total"] >= 6
    assert len(item["evidence"]) == 5
    assert sum(e["covered"] for e in item["evidence"]) == min(item["covered"], 5)
    flags = [e["covered"] for e in item["evidence"]]
    assert flags == sorted(flags, reverse=True)


def test_ranking_uses_the_provider_threshold(
    client: TestClient,
    auth_headers: Headers,
    make_application: MakeApplication,
    monkeypatch,
) -> None:
    import app.services.matches as matches

    seen = []
    real_coverage = matches.coverage

    def spy(requirements, cv, threshold, skill_floor):
        seen.append((threshold, skill_floor))
        return real_coverage(requirements, cv, threshold, skill_floor)

    monkeypatch.setattr(matches, "coverage", spy)
    monkeypatch.setattr(matches, "cover_threshold", lambda: 0.9)
    monkeypatch.setattr(matches, "skill_min_similarity", lambda: 0.8)
    upload_cv(client, auth_headers)
    make_application(auth_headers, job_description=PYTHON_POSTING)
    assert client.get("/me/matches", headers=auth_headers).status_code == 200
    assert seen == [(0.9, 0.8)]
