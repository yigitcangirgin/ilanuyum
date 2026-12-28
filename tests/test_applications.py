"""Tests for /applications: CRUD, PATCH vs PUT, filters, pagination, stats, ownership."""

from collections.abc import Callable
from typing import Any

import pytest
from fakes import make_pdf
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.tasks as tasks
from app.models import Application, Chunk

Headers = dict[str, str]
Factory = Callable[..., dict[str, Any]]

STATUS_KEYS = {"applied", "interview", "offer", "rejected"}


# ---------- auth ----------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/applications"),
        ("GET", "/applications/stats"),
        ("POST", "/applications"),
        ("GET", "/applications/1"),
        ("PUT", "/applications/1"),
        ("PATCH", "/applications/1"),
        ("DELETE", "/applications/1"),
    ],
)
def test_endpoints_require_authentication(client: TestClient, method: str, path: str) -> None:
    assert client.request(method, path).status_code == 401


# ---------- create / read ----------


def test_create_with_defaults(client: TestClient, auth_headers: Headers) -> None:
    payload = {"company": "Acme", "position": "Dev"}
    response = client.post("/applications", json=payload, headers=auth_headers)
    assert response.status_code == 201
    body = response.json()
    assert body["company"] == "Acme"
    assert body["status"] == "applied"
    assert body["job_url"] is None
    assert body["notes"] is None
    assert body["applied_at"]
    assert body["id"] and body["created_at"] and body["updated_at"]


def test_create_with_all_fields(client: TestClient, auth_headers: Headers) -> None:
    payload = {
        "company": "Acme",
        "position": "Dev",
        "job_url": "https://acme.example.com/jobs/1",
        "status": "interview",
        "applied_at": "2025-03-01",
        "notes": "Referred by a friend",
    }
    response = client.post("/applications", json=payload, headers=auth_headers)
    assert response.status_code == 201
    assert response.json().items() >= payload.items()


def test_create_strips_whitespace(client: TestClient, auth_headers: Headers) -> None:
    payload = {"company": "  Acme  ", "position": " Dev "}
    body = client.post("/applications", json=payload, headers=auth_headers).json()
    assert (body["company"], body["position"]) == ("Acme", "Dev")


def test_get_returns_created_application(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers)
    response = client.get(f"/applications/{created['id']}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == created


def test_get_missing_returns_404(client: TestClient, auth_headers: Headers) -> None:
    response = client.get("/applications/9999", headers=auth_headers)
    assert response.status_code == 404
    assert response.json() == {"detail": "Application not found"}


# ---------- validation ----------


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"company": ""},
        {"company": "   "},
        {"company": "x" * 201},
        {"position": ""},
        {"position": "x" * 201},
        {"status": "hired"},
        {"applied_at": "not-a-date"},
        {"notes": "x" * 5001},
        {"job_url": "ftp://example.com/job"},
        {"job_url": "example.com/job"},
        {"job_url": "https://example.com/" + "a" * 500},
    ],
)
def test_create_invalid_input_returns_422(
    client: TestClient, auth_headers: Headers, bad_fields: dict[str, Any]
) -> None:
    payload = {"company": "Acme", "position": "Dev", **bad_fields}
    assert client.post("/applications", json=payload, headers=auth_headers).status_code == 422


@pytest.mark.parametrize("missing", ["company", "position"])
def test_create_missing_required_field_returns_422(
    client: TestClient, auth_headers: Headers, missing: str
) -> None:
    payload = {"company": "Acme", "position": "Dev"}
    del payload[missing]
    assert client.post("/applications", json=payload, headers=auth_headers).status_code == 422


@pytest.mark.parametrize("empty", ["", "   "])
def test_empty_job_url_is_stored_as_null(
    client: TestClient, auth_headers: Headers, empty: str
) -> None:
    payload = {"company": "Acme", "position": "Dev", "job_url": empty}
    response = client.post("/applications", json=payload, headers=auth_headers)
    assert response.status_code == 201
    assert response.json()["job_url"] is None


def test_http_job_url_is_accepted(client: TestClient, auth_headers: Headers) -> None:
    payload = {"company": "Acme", "position": "Dev", "job_url": "http://example.com/j"}
    assert client.post("/applications", json=payload, headers=auth_headers).status_code == 201


# ---------- PUT vs PATCH ----------


def test_put_replaces_all_fields(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(
        auth_headers, job_url="https://example.com/j", status="offer", notes="old"
    )
    new_data = {"company": "NewCo", "position": "Lead"}
    response = client.put(f"/applications/{created['id']}", json=new_data, headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert (body["company"], body["position"]) == ("NewCo", "Lead")
    # PUT'ta gönderilmeyen alanlar varsayılana döner.
    assert body["status"] == "applied"
    assert body["job_url"] is None
    assert body["notes"] is None


def test_put_requires_full_body(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers)
    response = client.put(
        f"/applications/{created['id']}", json={"company": "OnlyCompany"}, headers=auth_headers
    )
    assert response.status_code == 422


def test_patch_changes_only_sent_fields(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(
        auth_headers, job_url="https://example.com/j", notes="keep me", applied_at="2025-01-15"
    )
    response = client.patch(
        f"/applications/{created['id']}", json={"status": "interview"}, headers=auth_headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "interview"
    for field in ("company", "position", "job_url", "notes", "applied_at"):
        assert body[field] == created[field]


def test_patch_can_clear_nullable_fields(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, notes="remove me", job_url="https://example.com/j")
    response = client.patch(
        f"/applications/{created['id']}",
        json={"notes": None, "job_url": None},
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["notes"] is None
    assert response.json()["job_url"] is None


def test_patch_persists(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers)
    client.patch(f"/applications/{created['id']}", json={"company": "Zed"}, headers=auth_headers)
    fetched = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert fetched["company"] == "Zed"


@pytest.mark.parametrize("field", ["company", "position", "status", "applied_at"])
def test_patch_explicit_null_on_required_field_returns_422(
    client: TestClient, auth_headers: Headers, make_application: Factory, field: str
) -> None:
    created = make_application(auth_headers)
    response = client.patch(
        f"/applications/{created['id']}", json={field: None}, headers=auth_headers
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "bad_fields",
    [{"status": "hired"}, {"company": ""}, {"job_url": "ftp://example.com"}],
)
def test_patch_invalid_input_returns_422(
    client: TestClient,
    auth_headers: Headers,
    make_application: Factory,
    bad_fields: dict[str, Any],
) -> None:
    created = make_application(auth_headers)
    response = client.patch(f"/applications/{created['id']}", json=bad_fields, headers=auth_headers)
    assert response.status_code == 422


# ---------- delete ----------


def test_delete_removes_application(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers)
    response = client.delete(f"/applications/{created['id']}", headers=auth_headers)
    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/applications/{created['id']}", headers=auth_headers).status_code == 404


def test_delete_missing_returns_404(client: TestClient, auth_headers: Headers) -> None:
    assert client.delete("/applications/9999", headers=auth_headers).status_code == 404


# ---------- list: order, filter, pagination ----------


def test_list_is_empty_for_new_user(client: TestClient, auth_headers: Headers) -> None:
    response = client.get("/applications", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []


def test_list_orders_newest_applied_at_first_then_id_desc(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    old = make_application(auth_headers, applied_at="2025-01-01")
    new_first = make_application(auth_headers, applied_at="2025-06-01")
    new_second = make_application(auth_headers, applied_at="2025-06-01")
    ids = [a["id"] for a in client.get("/applications", headers=auth_headers).json()]
    assert ids == [new_second["id"], new_first["id"], old["id"]]


def test_list_filters_by_status(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    make_application(auth_headers, status="applied")
    interview = make_application(auth_headers, status="interview")
    make_application(auth_headers, status="offer")
    response = client.get("/applications", params={"status": "interview"}, headers=auth_headers)
    assert [a["id"] for a in response.json()] == [interview["id"]]


def test_list_invalid_status_filter_returns_422(client: TestClient, auth_headers: Headers) -> None:
    response = client.get("/applications", params={"status": "hired"}, headers=auth_headers)
    assert response.status_code == 422


def test_list_pagination_skip_and_limit(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    for day in range(1, 6):
        make_application(auth_headers, applied_at=f"2025-01-0{day}")
    everything = client.get("/applications", headers=auth_headers).json()
    page = client.get("/applications", params={"skip": 1, "limit": 2}, headers=auth_headers).json()
    assert len(everything) == 5
    assert page == everything[1:3]


def test_list_skip_beyond_total_returns_empty(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    make_application(auth_headers)
    response = client.get("/applications", params={"skip": 10}, headers=auth_headers)
    assert response.json() == []


@pytest.mark.parametrize(
    "params",
    [{"limit": 101}, {"limit": 0}, {"limit": -1}, {"skip": -1}],
)
def test_list_invalid_pagination_returns_422(
    client: TestClient, auth_headers: Headers, params: dict[str, int]
) -> None:
    assert client.get("/applications", params=params, headers=auth_headers).status_code == 422


def test_list_limit_100_is_allowed(client: TestClient, auth_headers: Headers) -> None:
    assert (
        client.get("/applications", params={"limit": 100}, headers=auth_headers).status_code == 200
    )


# ---------- stats ----------


def test_stats_empty_has_all_four_keys(client: TestClient, auth_headers: Headers) -> None:
    response = client.get("/applications/stats", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == {
        "total": 0,
        "by_status": {"applied": 0, "interview": 0, "offer": 0, "rejected": 0},
    }


def test_stats_counts_by_status(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    for status in ("applied", "applied", "offer", "rejected"):
        make_application(auth_headers, status=status)
    body = client.get("/applications/stats", headers=auth_headers).json()
    assert body["total"] == 4
    assert set(body["by_status"]) == STATUS_KEYS
    assert body["by_status"] == {"applied": 2, "interview": 0, "offer": 1, "rejected": 1}


def test_stats_follow_status_changes(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers)
    client.patch(f"/applications/{created['id']}", json={"status": "offer"}, headers=auth_headers)
    by_status = client.get("/applications/stats", headers=auth_headers).json()["by_status"]
    assert by_status["applied"] == 0
    assert by_status["offer"] == 1


def test_stats_route_is_not_treated_as_an_id(client: TestClient, auth_headers: Headers) -> None:
    # /stats, /{id} rotasından önce tanımlı olmalı; yoksa 422 döner.
    assert client.get("/applications/stats", headers=auth_headers).status_code == 200


# ---------- ownership isolation ----------


def test_other_user_sees_empty_list(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: Factory,
) -> None:
    make_application(auth_headers)
    assert client.get("/applications", headers=other_auth_headers).json() == []


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("GET", None),
        ("PUT", {"company": "Hacked", "position": "Hacker"}),
        ("PATCH", {"company": "Hacked"}),
        ("DELETE", None),
    ],
)
def test_other_user_gets_404_and_cannot_modify(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: Factory,
    method: str,
    body: dict[str, str] | None,
) -> None:
    created = make_application(auth_headers)
    url = f"/applications/{created['id']}"
    response = client.request(method, url, json=body, headers=other_auth_headers)
    assert response.status_code == 404
    assert response.json() == {"detail": "Application not found"}
    # Sahibin kaydı hiç değişmemiş olmalı.
    assert client.get(url, headers=auth_headers).json() == created


def test_stats_never_count_other_users_rows(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: Factory,
) -> None:
    make_application(auth_headers, status="offer")
    make_application(auth_headers, status="offer")
    make_application(other_auth_headers, status="rejected")
    mine = client.get("/applications/stats", headers=auth_headers).json()
    theirs = client.get("/applications/stats", headers=other_auth_headers).json()
    assert mine["total"] == 2
    assert mine["by_status"]["rejected"] == 0
    assert theirs["total"] == 1
    assert theirs["by_status"]["offer"] == 0


def test_status_filter_only_returns_own_rows(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: Factory,
) -> None:
    mine = make_application(auth_headers, status="offer")
    make_application(other_auth_headers, status="offer")
    response = client.get("/applications", params={"status": "offer"}, headers=auth_headers)
    assert [a["id"] for a in response.json()] == [mine["id"]]


def test_new_application_has_no_extracted_skills_yet(client, auth_headers, make_application):
    application = make_application(auth_headers)
    assert application["skills"] is None
    assert application["experience_years"] is None
    assert application["seniority"] is None


# ---------- extracted skills ----------

PYTHON_JOB = "Junior Python developer with FastAPI and PostgreSQL. 0-1 yıl deneyim."
JAVA_JOB = "Senior Java engineer, Spring Boot and PostgreSQL, 5+ years."


def test_create_with_description_extracts_skills(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["FastAPI", "PostgreSQL", "Python"]
    assert saved["seniority"] == "junior"


def test_patch_description_recomputes_skills(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)

    client.patch(
        f"/applications/{created['id']}", json={"job_description": JAVA_JOB}, headers=auth_headers
    )

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["Java", "PostgreSQL", "Spring"]
    assert saved["experience_years"] == 5
    assert saved["seniority"] == "senior"


def test_clearing_description_clears_skills(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)

    client.patch(
        f"/applications/{created['id']}", json={"job_description": None}, headers=auth_headers
    )

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] is None
    assert saved["seniority"] is None


def test_put_without_description_clears_skills(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)

    client.put(
        f"/applications/{created['id']}",
        json={"company": "Acme", "position": "Backend Developer"},
        headers=auth_headers,
    )

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] is None


def test_patch_other_fields_keeps_skills(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)

    client.patch(
        f"/applications/{created['id']}", json={"status": "interview"}, headers=auth_headers
    )

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["FastAPI", "PostgreSQL", "Python"]


def test_skills_are_extracted_even_when_queue_is_down(
    client: TestClient,
    auth_headers: Headers,
    make_application: Factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.extract_application_skills, "delay", broker_down)

    created = make_application(auth_headers, job_description=PYTHON_JOB)

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["FastAPI", "PostgreSQL", "Python"]


def test_queue_down_leaves_application_unindexed_but_extracts_skills(
    client: TestClient,
    auth_headers: Headers,
    make_application: Factory,
    monkeypatch: pytest.MonkeyPatch,
    session_maker: sessionmaker[Session],
) -> None:
    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.extract_application_skills, "delay", broker_down)
    monkeypatch.setattr(tasks.index_application, "delay", broker_down)

    created = make_application(auth_headers, job_description=PYTHON_JOB)

    saved = client.get(f"/applications/{created['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["FastAPI", "PostgreSQL", "Python"]
    with session_maker() as db:
        assert db.get(Application, created["id"]).indexed is False
        assert db.scalars(select(Chunk)).first() is None


def _queue_down(monkeypatch: pytest.MonkeyPatch) -> None:
    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.extract_application_skills, "delay", broker_down)
    monkeypatch.setattr(tasks.index_application, "delay", broker_down)


@pytest.mark.parametrize("new_description", [JAVA_JOB, None])
def test_queue_down_edit_drops_stale_chunks(
    client: TestClient,
    auth_headers: Headers,
    make_application: Factory,
    monkeypatch: pytest.MonkeyPatch,
    session_maker: sessionmaker[Session],
    new_description: str | None,
) -> None:
    created = make_application(auth_headers, job_description=PYTHON_JOB)
    with session_maker() as db:
        assert db.get(Application, created["id"]).indexed is True
        assert db.scalars(select(Chunk)).first() is not None

    _queue_down(monkeypatch)
    client.patch(
        f"/applications/{created['id']}",
        json={"job_description": new_description},
        headers=auth_headers,
    )

    with session_maker() as db:
        assert db.get(Application, created["id"]).indexed is False
        assert db.scalars(select(Chunk)).first() is None


def test_skill_stats_counts_and_order(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    make_application(auth_headers, job_description=PYTHON_JOB)
    make_application(auth_headers, job_description=JAVA_JOB)
    make_application(auth_headers, job_description="Python and Docker")
    make_application(auth_headers)

    response = client.get("/applications/skills/stats", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == [
        {"skill": "PostgreSQL", "count": 2, "in_cv": None},
        {"skill": "Python", "count": 2, "in_cv": None},
        {"skill": "Docker", "count": 1, "in_cv": None},
        {"skill": "FastAPI", "count": 1, "in_cv": None},
        {"skill": "Java", "count": 1, "in_cv": None},
        {"skill": "Spring", "count": 1, "in_cv": None},
    ]


def test_skill_stats_tell_what_the_cv_shows(
    client: TestClient, auth_headers: Headers, make_application: Factory
) -> None:
    make_application(auth_headers, job_description="Java, Python and SQL")
    cv = make_pdf("Django developer who designs PostgreSQL schemas")
    client.post("/me/cv", files={"file": ("cv.pdf", cv, "application/pdf")}, headers=auth_headers)

    def in_cv() -> dict[str, bool | None]:
        rows = client.get("/applications/skills/stats", headers=auth_headers).json()
        return {row["skill"]: row["in_cv"] for row in rows}

    # Django and PostgreSQL imply Python and SQL.
    assert in_cv() == {"Java": False, "Python": True, "SQL": True}
    client.delete("/me/cv", headers=auth_headers)
    assert in_cv() == {"Java": None, "Python": None, "SQL": None}


def test_skill_stats_are_per_user(
    client: TestClient,
    auth_headers: Headers,
    other_auth_headers: Headers,
    make_application: Factory,
) -> None:
    make_application(auth_headers, job_description=PYTHON_JOB)

    response = client.get("/applications/skills/stats", headers=other_auth_headers)

    assert response.json() == []


def test_skill_stats_require_authentication(client: TestClient) -> None:
    assert client.get("/applications/skills/stats").status_code == 401


def test_removing_a_description_keeps_the_skill_stats_working(
    client, auth_headers, make_application
):
    application = make_application(auth_headers, job_description="Python and Docker in production")
    url = f"/applications/{application['id']}"
    client.patch(url, headers=auth_headers, json={"job_description": None})
    response = client.get("/applications/skills/stats", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []
