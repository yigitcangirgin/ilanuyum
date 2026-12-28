"""Tests for the HTML pages."""

import re

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize("path", ["/", "/app"])
def test_page_returns_html_with_brand(client: TestClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Linefit" in response.text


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


@pytest.mark.parametrize("path", ["/", "/app"])
def test_pages_say_where_cv_text_is_sent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "embedding_provider", "local")
    assert "Gemini" not in client.get(path).text
    monkeypatch.setattr(settings, "embedding_provider", "gemini")
    assert "Gemini API" in client.get(path).text


def test_index_admits_when_there_is_no_worker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.config import settings

    note = "no separate worker"
    monkeypatch.setattr(settings, "task_always_eager", False)
    assert note not in client.get("/").text
    monkeypatch.setattr(settings, "task_always_eager", True)
    assert note in client.get("/").text


def test_example_similarities_agree_with_the_cutoff(client: TestClient) -> None:
    from app.ranking import COVER_THRESHOLD

    html = client.get("/").text
    values = re.findall(r'<li( class="is-gap")?>.*?sim-value">([\d.]+)<', html)
    assert len(values) == 4
    assert all((float(value) < COVER_THRESHOLD) == bool(gap) for gap, value in values)
    assert f"cut-off, {COVER_THRESHOLD}" in html


def test_dashboard_nav_links_match_views(client: TestClient) -> None:
    html = client.get("/app").text
    for view in ("matches", "applications", "cv", "analysis"):
        assert f'href="#{view}"' in html
        assert f'id="view-{view}"' in html


@pytest.mark.parametrize(
    "path",
    [
        "/static/favicon.svg",
        "/static/fonts/bricolage-grotesque-latin.woff2",
        "/static/fonts/instrument-sans-latin.woff2",
    ],
)
def test_brand_assets_are_served(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 200


def test_pages_only_allow_their_own_scripts(client: TestClient) -> None:
    for path in ("/", "/app"):
        response = client.get(path)
        assert "script-src 'self'" in response.headers["content-security-policy"]
        assert "style=" not in response.text
        assert not re.search(r"<script(?![^>]*src=)", response.text)


def test_static_caching(client: TestClient) -> None:
    font = client.get("/static/fonts/instrument-sans-latin.woff2")
    assert "immutable" in font.headers["cache-control"]
    assert client.get("/static/css/style.css").headers["cache-control"] == "no-cache"


def test_unknown_address_shows_a_page_to_visitors(client: TestClient) -> None:
    page = client.get("/nothing-here", headers={"Accept": "text/html"})
    assert page.status_code == 404
    assert 'href="/"' in page.text
    assert client.get("/nothing-here").json() == {"detail": "Not Found"}
