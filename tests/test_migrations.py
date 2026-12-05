"""Alembic migrations on a throwaway SQLite file."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from alembic import command
from app.config import settings
from app.database import Base

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Config, Engine]]:
    url = f"sqlite:///{(tmp_path / 'migrate.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    engine = create_engine(url)
    yield config, engine
    engine.dispose()


def _columns(engine: Engine, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


def test_upgrade_downgrade_upgrade(db: tuple[Config, Engine]) -> None:
    config, engine = db
    command.upgrade(config, "head")
    command.downgrade(config, "0002")
    assert "status" not in _columns(engine, "match_analyses")
    command.upgrade(config, "head")

    assert {"status", "error", "cv_text", "updated_at"} <= _columns(engine, "match_analyses")
    assert {"skills", "experience_years", "seniority"} <= _columns(engine, "applications")
    assert "indexed" in _columns(engine, "applications")
    assert {"owner_id", "filename", "text", "indexed"} <= _columns(engine, "cvs")
    assert {"owner_id", "cv_id", "application_id", "position", "embedding"} <= _columns(
        engine, "chunks"
    )

    assert "evidence" in _columns(engine, "match_analyses")

    command.downgrade(config, "0004")
    assert "evidence" not in _columns(engine, "match_analyses")

    command.downgrade(config, "0003")
    tables = set(inspect(engine).get_table_names())
    assert not {"cvs", "chunks"} & tables
    assert "indexed" not in _columns(engine, "applications")


def test_existing_analyses_are_marked_done(db: tuple[Config, Engine]) -> None:
    config, engine = db
    command.upgrade(config, "0002")
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO users (id, email, hashed_password) VALUES (1, 'a@b.c', 'x')")
        )
        conn.execute(
            text(
                "INSERT INTO applications (id, owner_id, company, position, status, applied_at) "
                "VALUES (1, 1, 'Acme', 'Dev', 'applied', '2026-12-01')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO match_analyses (application_id, score, summary, matched_skills, "
                "missing_skills, suggestions, model) VALUES (1, 70, 'ok', '[]', '[]', '[]', 'm')"
            )
        )

    command.upgrade(config, "head")

    with engine.connect() as conn:
        status = conn.execute(text("SELECT status FROM match_analyses")).scalar_one()
    assert status == "done"


def test_models_match_the_latest_migration(db: tuple[Config, Engine]) -> None:
    config, engine = db
    command.upgrade(config, "head")
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
