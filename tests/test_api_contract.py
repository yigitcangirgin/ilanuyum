"""Schemathesis generates requests from the OpenAPI schema and checks every answer against it."""

import pytest
import schemathesis
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, settings

from app.main import app

schema = schemathesis.openapi.from_asgi("/openapi.json", app)


@schema.parametrize()
@settings(
    max_examples=40,
    deadline=None,
    derandomize=True,
    database=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
def test_api_matches_its_schema(
    case: schemathesis.Case, client: TestClient, auth_headers: dict[str, str]
) -> None:
    case.call_and_validate(
        headers=auth_headers,
        # Some rules cannot be written in the schema, e.g. "the file must be a real PDF".
        excluded_checks=[schemathesis.checks.positive_data_acceptance],
    )


@pytest.mark.parametrize("path", ["/applications/{}", "/applications/{}/matches"])
def test_ids_beyond_the_column_range_are_rejected(
    client: TestClient, auth_headers: dict[str, str], path: str
) -> None:
    response = client.get(path.format(2**31), headers=auth_headers)
    assert response.status_code == 422


def test_broken_unicode_is_a_bad_request_and_input_is_not_echoed(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        content=rb'{"email": "a@example.com", "password": "hunter2-\ud800"}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert "hunter2" not in response.text


def test_nul_characters_never_reach_the_database(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    body = {"company": "Ac\x00me", "position": "Dev", "notes": "a\x00b"}
    created = client.post("/applications", json=body, headers=auth_headers).json()
    assert (created["company"], created["notes"]) == ("Acme", "ab")
    login = client.post("/auth/login", data={"username": "a\x00@x.com", "password": "password1"})
    assert login.status_code == 401
