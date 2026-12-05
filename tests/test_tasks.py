"""Celery tasks, run eagerly against the in-memory database."""

import json
from collections.abc import Callable, Iterator

import pytest
from fakes import CV, JOB, VALID_ANSWER, FakeLLM
from kombu.exceptions import OperationalError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.tasks as tasks
from app.llm import LLMError
from app.models import Application, Chunk, MatchAnalysis, User

ANSWER = json.dumps(VALID_ANSWER)


@pytest.fixture
def db(session_maker: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    monkeypatch.setattr(tasks, "session_factory", session_maker)
    with session_maker() as session:
        yield session


@pytest.fixture
def use_llm(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeLLM]:
    def _install(*answers: str | LLMError) -> FakeLLM:
        fake = FakeLLM(*answers)
        monkeypatch.setattr(tasks, "llm_factory", lambda: fake)
        return fake

    return _install


@pytest.fixture
def make_analysis(db: Session) -> Callable[..., int]:
    def _make(status: str = "pending") -> int:
        user = User(email=f"u{db.query(User).count()}@example.com", hashed_password="x")
        application = Application(
            owner=user, company="Acme", position="Backend Developer", job_description=JOB
        )
        analysis = MatchAnalysis(
            application=application, status=status, cv_text=CV, model="fake-model"
        )
        db.add(analysis)
        db.commit()
        return analysis.id

    return _make


def _reload(db: Session, analysis_id: int) -> MatchAnalysis:
    db.expire_all()
    analysis = db.get(MatchAnalysis, analysis_id)
    assert analysis is not None
    return analysis


def test_success_marks_done_and_clears_cv(db, use_llm, make_analysis):
    fake = use_llm(ANSWER)
    analysis_id = make_analysis()

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    analysis = _reload(db, analysis_id)
    assert analysis.status == "done"
    assert analysis.score == 72
    assert analysis.missing_skills == ["Kubernetes"]
    assert analysis.cv_text is None
    assert analysis.error is None
    assert "Kubernetes" in fake.calls[0][1]
    assert fake.closed


def test_transient_error_retries_then_succeeds(db, use_llm, make_analysis):
    fake = use_llm(LLMError("HTTP 529"), ANSWER)
    analysis_id = make_analysis()

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    analysis = _reload(db, analysis_id)
    assert analysis.status == "done"
    assert len(fake.calls) == 2


def test_fails_after_three_attempts(db, use_llm, make_analysis):
    fake = use_llm(LLMError("HTTP 500"), LLMError("HTTP 500"), LLMError("HTTP 500"))
    analysis_id = make_analysis()

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    analysis = _reload(db, analysis_id)
    assert analysis.status == "failed"
    assert analysis.error == "HTTP 500"
    assert analysis.cv_text is None
    assert analysis.score is None
    assert len(fake.calls) == 3


def test_done_analysis_is_not_rerun(db, use_llm, make_analysis):
    fake = use_llm(ANSWER)
    analysis_id = make_analysis(status="done")

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    assert fake.calls == []
    assert _reload(db, analysis_id).status == "done"


def test_failed_analysis_is_not_rerun(db, use_llm, make_analysis):
    fake = use_llm(ANSWER)
    analysis_id = make_analysis(status="failed")

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    assert fake.calls == []


def test_missing_analysis_is_ignored(db, use_llm):
    fake = use_llm(ANSWER)

    assert tasks.run_match_analysis.delay(9999).successful()

    assert fake.calls == []


def test_unconfigured_llm_fails_without_retry(db, monkeypatch, make_analysis):
    monkeypatch.setattr(tasks, "llm_factory", lambda: None)
    analysis_id = make_analysis()

    assert tasks.run_match_analysis.delay(analysis_id).successful()

    analysis = _reload(db, analysis_id)
    assert analysis.status == "failed"
    assert analysis.cv_text is None


# ---------- skill extraction ----------


@pytest.fixture
def make_application(db: Session) -> Callable[..., int]:
    def _make(job_description: str | None) -> int:
        user = User(email=f"s{db.query(User).count()}@example.com", hashed_password="x")
        application = Application(
            owner=user, company="Acme", position="Dev", job_description=job_description
        )
        db.add(application)
        db.commit()
        return application.id

    return _make


def _reload_application(db: Session, application_id: int) -> Application:
    db.expire_all()
    application = db.get(Application, application_id)
    assert application is not None
    return application


def test_extract_skills_fills_fields(db, make_application):
    application_id = make_application("Junior Python developer, FastAPI and Docker, 1 yıl")

    assert tasks.extract_application_skills.delay(application_id).successful()

    application = _reload_application(db, application_id)
    assert application.skills == ["Docker", "FastAPI", "Python"]
    assert application.experience_years == 1
    assert application.seniority == "junior"


def test_extract_skills_clears_fields_without_description(db, make_application):
    application_id = make_application(None)
    application = _reload_application(db, application_id)
    application.skills, application.experience_years, application.seniority = ["Go"], 5, "senior"
    db.commit()

    assert tasks.extract_application_skills.delay(application_id).successful()

    application = _reload_application(db, application_id)
    assert application.skills is None
    assert application.experience_years is None
    assert application.seniority is None


def test_extract_skills_ignores_missing_application(db):
    assert tasks.extract_application_skills.delay(9999).successful()


# ---------- job posting indexing ----------


def _posting_chunks(db: Session, application_id: int) -> list[str]:
    db.expire_all()
    rows = db.scalars(
        select(Chunk).where(Chunk.application_id == application_id).order_by(Chunk.position)
    ).all()
    return [row.text for row in rows]


def test_index_application_writes_chunks(db, make_application, fake_embedder):
    application_id = make_application("Python developer\n\nFastAPI and Docker experience")

    assert tasks.index_application.delay(application_id).successful()

    application = _reload_application(db, application_id)
    chunks = db.scalars(select(Chunk).where(Chunk.application_id == application_id)).all()
    assert application.indexed is True
    assert chunks
    assert all(c.cv_id is None and c.owner_id == application.owner_id for c in chunks)


def test_editing_description_replaces_chunks(db, make_application, fake_embedder):
    application_id = make_application("Old posting about COBOL mainframes")
    tasks.index_application(application_id)

    application = _reload_application(db, application_id)
    application.job_description = "New posting about Rust services"
    db.commit()
    tasks.index_application(application_id)

    texts = _posting_chunks(db, application_id)
    assert texts
    assert not any("COBOL" in text for text in texts)
    assert any("Rust" in text for text in texts)


def test_clearing_description_removes_chunks_and_unindexes(db, make_application, fake_embedder):
    application_id = make_application("Python developer with FastAPI")
    tasks.index_application(application_id)

    application = _reload_application(db, application_id)
    application.job_description = None
    db.commit()
    tasks.index_application(application_id)

    assert _posting_chunks(db, application_id) == []
    assert _reload_application(db, application_id).indexed is False


def test_index_application_ignores_missing_application(db, fake_embedder):
    assert tasks.index_application.delay(9999).successful()


# ---------- unexpected failures ----------


class ExplodingLLM:
    model = "fake-model"

    def complete(self, system: str, user: str) -> str:
        raise RuntimeError("boom")

    def close(self) -> None:
        pass


def test_unexpected_error_marks_failed_and_clears_cv(db, monkeypatch, make_analysis):
    monkeypatch.setattr(tasks, "llm_factory", ExplodingLLM)
    analysis_id = make_analysis()

    tasks.run_match_analysis.delay(analysis_id)

    analysis = _reload(db, analysis_id)
    assert analysis.status == "failed"
    assert analysis.cv_text is None
    assert analysis.error


def test_failed_retry_publish_marks_failed(db, use_llm, make_analysis, monkeypatch):
    use_llm(LLMError("HTTP 529"))

    def broker_down(*args, **kwargs):
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.run_match_analysis, "retry", broker_down)
    analysis_id = make_analysis()

    tasks.run_match_analysis.delay(analysis_id)

    analysis = _reload(db, analysis_id)
    assert analysis.status == "failed"
    assert analysis.cv_text is None


def test_match_task_has_a_time_limit():
    assert tasks.run_match_analysis.soft_time_limit == 120
