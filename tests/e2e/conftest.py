"""Runs the real app on a local port, with a file database and fake AI services."""

import json
import re
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Page
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.tasks as tasks
from app.config import settings
from app.database import Base, get_db
from app.main import app
from tests.fakes import VALID_ANSWER, FakeLLM

HERE = Path(__file__).parent


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if HERE in item.path.parents:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(scope="session")
def live_server() -> Iterator[str]:
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        assert time.monotonic() < deadline, "the test server did not start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(autouse=True)
def fresh_app(live_server: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}", connect_args={"check_same_thread": False}
    )
    Base.metadata.create_all(engine)
    maker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_get_db():
        with maker() as db:
            yield db

    monkeypatch.setattr(tasks, "session_factory", maker)
    monkeypatch.setattr(tasks, "llm_factory", lambda: FakeLLM(json.dumps(VALID_ANSWER)))
    monkeypatch.setattr(settings, "llm_provider", "anthropic")
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(settings, "demo_enabled", True)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture(scope="session")
def base_url(live_server: str) -> str:
    return live_server


@pytest.fixture
def problems(page: Page) -> Iterator[list[str]]:
    """Fails the test on a script error or a blocked resource."""
    found: list[str] = []
    page.on("pageerror", lambda error: found.append(str(error)))
    page.on(
        "console",
        lambda message: (
            found.append(message.text)
            # Browsers log every 4xx answer; the tests check those in the page itself.
            if message.type == "error" and not re.search(r"status of 4\d\d", message.text)
            else None
        ),
    )
    yield found
    assert found == []
