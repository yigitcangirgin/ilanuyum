"""Background jobs run by the Celery worker."""

import logging

from celery import Task
from celery.exceptions import Retry
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.cache import get_redis, invalidate_user
from app.chunking import split_into_chunks
from app.database import SessionLocal
from app.embeddings import build_embedder
from app.llm import LLMError, LLMQuotaError, build_llm_client
from app.match_status import MatchStatus, transition
from app.matching import analyse_match, select_relevant
from app.models import CV, Application, Chunk, MatchAnalysis
from app.schemas import CV_TEXT_MAX
from app.skills import extract
from app.worker import celery_app

session_factory = SessionLocal
llm_factory = build_llm_client
embedder_factory = build_embedder

ERROR_MAX = 500
MATCH_TIME_LIMIT = 120

logger = logging.getLogger(__name__)


def _fail(db: Session, analysis: MatchAnalysis, message: str) -> None:
    analysis.status = transition(MatchStatus(analysis.status), MatchStatus.FAILED).value
    analysis.error = message[:ERROR_MAX]
    analysis.cv_text = None
    db.commit()


def _fail_by_id(analysis_id: int, message: str) -> None:
    with session_factory() as db:
        analysis = db.get(MatchAnalysis, analysis_id)
        if analysis is None or MatchStatus(analysis.status) in (
            MatchStatus.DONE,
            MatchStatus.FAILED,
        ):
            return
        _fail(db, analysis, message)


@celery_app.task(bind=True, max_retries=2, soft_time_limit=MATCH_TIME_LIMIT)
def run_match_analysis(self: Task, analysis_id: int) -> None:
    try:
        _run_match_analysis(self, analysis_id)
    except Retry:
        raise
    except Exception as exc:
        logger.exception("match analysis %s failed", analysis_id)
        _fail_by_id(analysis_id, f"Unexpected error: {type(exc).__name__}")


def _prompt_chunks(
    db: Session, application: Application, cv_text: str
) -> tuple[list[Chunk], list[Chunk]]:
    """Relevant posting and CV chunks, only when the analysed CV is the indexed upload."""
    cv = db.scalars(select(CV).where(CV.owner_id == application.owner_id)).first()
    if cv is None or not cv.indexed or not application.indexed:
        return [], []
    if cv_text != cv.text[:CV_TEXT_MAX]:
        return [], []
    posting = db.scalars(
        select(Chunk)
        .where(Chunk.application_id == application.id, Chunk.owner_id == application.owner_id)
        .order_by(Chunk.position)
    ).all()
    own_cv = db.scalars(
        select(Chunk)
        .where(Chunk.cv_id == cv.id, Chunk.owner_id == application.owner_id)
        .order_by(Chunk.position)
    ).all()
    if not posting or not own_cv:
        return [], []
    return select_relevant(posting, own_cv)


def _run_match_analysis(self: Task, analysis_id: int) -> None:
    with session_factory() as db:
        analysis = db.get(MatchAnalysis, analysis_id)
        if analysis is None:
            return
        status = MatchStatus(analysis.status)
        if status in (MatchStatus.DONE, MatchStatus.FAILED):
            return
        if status is MatchStatus.PENDING:
            analysis.status = transition(status, MatchStatus.RUNNING).value
            db.commit()

        llm = llm_factory()
        if llm is None:
            _fail(db, analysis, "LLM is not configured")
            return

        application = analysis.application
        posting_chunks, cv_chunks = _prompt_chunks(db, application, analysis.cv_text or "")
        try:
            result = analyse_match(
                llm,
                analysis.cv_text or "",
                application.job_description or "",
                application.position,
                application.company,
                posting_chunks,
                cv_chunks,
            )
        except LLMQuotaError as exc:
            _fail(db, analysis, str(exc))
            return
        except LLMError as exc:
            if self.request.retries < self.max_retries:
                raise self.retry(exc=exc, countdown=2**self.request.retries) from exc
            _fail(db, analysis, str(exc))
            return
        finally:
            llm.close()

        for field, value in result.model_dump(mode="json").items():
            setattr(analysis, field, value)
        analysis.model = llm.model
        analysis.status = transition(MatchStatus.RUNNING, MatchStatus.DONE).value
        analysis.cv_text = None
        db.commit()


@celery_app.task
def extract_application_skills(application_id: int) -> None:
    with session_factory() as db:
        application = db.get(Application, application_id)
        if application is None:
            return
        text = (application.job_description or "").strip()
        if text:
            found = extract(text)
            application.skills = found.skills
            application.experience_years = found.experience_years
            application.seniority = found.seniority
        else:
            application.skills = None
            application.experience_years = None
            application.seniority = None
        db.commit()
        invalidate_user(get_redis(), application.owner_id)


@celery_app.task
def index_cv(cv_id: int) -> None:
    with session_factory() as db:
        cv = db.get(CV, cv_id)
        if cv is None:
            return
        owner_id, text = cv.owner_id, cv.text
        pieces = split_into_chunks(text, from_pdf=True)
        vectors = embedder_factory().embed(pieces) if pieces else []

        db.expire_all()
        current = db.get(CV, cv_id)
        if current is None:
            return
        db.execute(delete(Chunk).where(Chunk.cv_id == cv_id))
        db.add_all(
            Chunk(owner_id=owner_id, cv_id=cv_id, position=position, text=piece, embedding=vector)
            for position, (piece, vector) in enumerate(zip(pieces, vectors, strict=True))
        )
        current.indexed = True
        db.commit()


@celery_app.task
def index_application(application_id: int) -> None:
    with session_factory() as db:
        application = db.get(Application, application_id)
        if application is None:
            return
        owner_id = application.owner_id
        pieces = split_into_chunks((application.job_description or "").strip())
        vectors = embedder_factory().embed(pieces) if pieces else []

        db.expire_all()
        current = db.get(Application, application_id)
        if current is None:
            return
        db.execute(delete(Chunk).where(Chunk.application_id == application_id))
        db.add_all(
            Chunk(
                owner_id=owner_id,
                application_id=application_id,
                position=position,
                text=piece,
                embedding=vector,
            )
            for position, (piece, vector) in enumerate(zip(pieces, vectors, strict=True))
        )
        current.indexed = bool(pieces)
        db.commit()
