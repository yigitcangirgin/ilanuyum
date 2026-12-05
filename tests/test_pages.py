"""Tests for the HTML pages."""

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("path", ["/", "/app"])
def test_page_returns_html_with_brand(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "İlanUyum" in response.text


@pytest.mark.parametrize("path", ["/", "/app"])
def test_pages_are_hidden_from_openapi(client: TestClient, path: str) -> None:
    assert path not in client.get("/openapi.json").json()["paths"]


def test_dashboard_has_skill_and_match_sections(client: TestClient) -> None:
    html = client.get("/app").text
    for element_id in (
        "f-description",
        "skill-stats",
        "match-form",
        "match-status",
        "match-result",
    ):
        assert f'id="{element_id}"' in html


def test_dashboard_has_cv_and_ranking_sections(client: TestClient) -> None:
    html = client.get("/app").text
    for element_id in ("cv-form", "cv-status", "ranking", "ranking-empty"):
        assert f'id="{element_id}"' in html


def test_index_shows_demo_button_when_enabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "demo_enabled", True)
    assert 'id="demo-button"' in client.get("/").text


def test_index_hides_demo_button_when_disabled(client: TestClient) -> None:
    assert 'id="demo-button"' not in client.get("/").text
