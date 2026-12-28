"""PostgreSQL-only tests for the pgvector embedding column."""

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from alembic import command
from app.config import settings
from app.counters import DatabaseCounters
from app.embeddings import EMBEDDING_DIM
from app.models import Application, Chunk, User
from tests.test_migrations import ROOT

pytestmark = pytest.mark.pg


@pytest.fixture
def pg_engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    url = os.environ["TEST_DATABASE_URL"]
    monkeypatch.setattr(settings, "database_url", url)
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(config, "head")
    yield engine
    engine.dispose()


def _user_and_application(session: Session) -> tuple[User, Application]:
    user = User(email="a@b.c", hashed_password="x")
    session.add(user)
    session.flush()
    application = Application(owner_id=user.id, company="Acme", position="Dev")
    session.add(application)
    session.flush()
    return user, application


def test_embedding_round_trips_on_postgres(pg_engine: Engine) -> None:
    vector = [i / EMBEDDING_DIM for i in range(EMBEDDING_DIM)]
    with Session(pg_engine) as session:
        user, application = _user_and_application(session)
        session.add(
            Chunk(
                owner_id=user.id,
                application_id=application.id,
                position=0,
                text="hello",
                embedding=vector,
            )
        )
        session.commit()

    with Session(pg_engine) as session:
        stored = session.query(Chunk).one().embedding
        column_type = session.execute(
            text(
                "SELECT udt_name FROM information_schema.columns "
                "WHERE table_name = 'chunks' AND column_name = 'embedding'"
            )
        ).scalar_one()

    assert stored == pytest.approx(vector)
    assert column_type == "vector"


@pytest.mark.parametrize("with_cv", [True, False])
def test_chunk_needs_exactly_one_owner_document(pg_engine: Engine, with_cv: bool) -> None:
    with Session(pg_engine) as session:
        user, application = _user_and_application(session)
        cv_id = None
        if with_cv:
            cv_id = session.execute(
                text(
                    "INSERT INTO cvs (owner_id, filename, text, indexed) "
                    "VALUES (:o, 'cv.pdf', 't', false) RETURNING id"
                ),
                {"o": user.id},
            ).scalar_one()
        session.add(
            Chunk(
                owner_id=user.id,
                cv_id=cv_id,
                application_id=application.id if with_cv else None,
                position=0,
                text="x",
                embedding=[0.0] * EMBEDDING_DIM,
            )
        )
        with pytest.raises(IntegrityError):
            session.flush()


def test_parallel_requests_do_not_lose_a_count(pg_engine: Engine) -> None:
    counters = DatabaseCounters(sessionmaker(bind=pg_engine))
    with ThreadPoolExecutor(max_workers=5) as pool:
        counts = list(pool.map(counters.incr, ["rl:test"] * 20))
    assert sorted(counts) == list(range(1, 21))
