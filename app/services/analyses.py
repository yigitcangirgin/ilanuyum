"""LLM match analyses: start one, read its status, list earlier ones."""

import logging

from kombu.exceptions import OperationalError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cache import check_global_limit, check_rate_limit, get_redis
from app.config import settings
from app.errors import InvalidInput, LimitReached, NotFound, Unavailable
from app.llm import llm_is_configured
from app.match_status import MatchStatus, transition
from app.models import MatchAnalysis, User
from app.schemas import CV_TEXT_MAX, MatchRequest
from app.services.applications import get_owned, queue_posting_jobs
from app.services.cvs import current_cv
from app.tasks import run_match_analysis

log = logging.getLogger(__name__)

DAY = 86400


def _check_limits(user: User) -> None:
    retry_after = check_rate_limit(get_redis(), user.id, settings.match_rate_limit_per_hour)
    if retry_after is not None:
        raise LimitReached("Too many match analyses, try again later", retry_after)
    retry_after = check_global_limit(get_redis(), "match", settings.match_daily_limit, DAY)
    if retry_after is not None:
        raise LimitReached(
            "The demo's daily analysis limit is reached, try again tomorrow", retry_after
        )


def _cv_text(db: Session, user: User, payload: MatchRequest) -> str:
    if payload.cv_text is not None:
        return payload.cv_text
    uploaded = current_cv(db, user)
    if uploaded is None:
        raise InvalidInput("Upload a CV or send cv_text")
    return uploaded.text[:CV_TEXT_MAX]


def start(db: Session, user: User, application_id: int, payload: MatchRequest) -> MatchAnalysis:
    """Validate the request, store a pending analysis and put it on the queue."""
    application = get_owned(db, user, application_id)
    if not llm_is_configured():
        log.warning("AI analysis requested, but the API key for LLM_PROVIDER is not set")
        raise Unavailable(
            "AI analysis is switched off on this server. The match scores work without it."
        )
    if not (payload.job_description or application.job_description or "").strip():
        raise InvalidInput("Add a job_description to the application or send one in the request")
    cv_text = _cv_text(db, user, payload)
    _check_limits(user)

    # Nothing is written before every check has passed.
    if payload.job_description is not None:
        application.job_description = payload.job_description
    analysis = MatchAnalysis(
        application_id=application.id,
        cv_text=cv_text,
        model=settings.resolved_llm_model,
    )
    db.add(analysis)
    db.commit()
    if payload.job_description is not None:
        queue_posting_jobs(db, application.id)

    try:
        run_match_analysis.delay(analysis.id)
    except OperationalError as exc:
        analysis.status = transition(MatchStatus.PENDING, MatchStatus.FAILED).value
        analysis.error = "Queue unavailable"
        analysis.cv_text = None
        db.commit()
        raise Unavailable("Queue unavailable") from exc

    db.refresh(analysis)
    return analysis


def get(db: Session, user: User, application_id: int, match_id: int) -> MatchAnalysis:
    application = get_owned(db, user, application_id)
    analysis = db.scalars(
        select(MatchAnalysis).where(
            MatchAnalysis.id == match_id, MatchAnalysis.application_id == application.id
        )
    ).first()
    if analysis is None:
        raise NotFound("Match analysis not found")
    return analysis


def list_for(db: Session, user: User, application_id: int) -> list[MatchAnalysis]:
    """Previous analyses for one application, newest first."""
    application = get_owned(db, user, application_id)
    query = (
        select(MatchAnalysis)
        .where(MatchAnalysis.application_id == application.id)
        .order_by(MatchAnalysis.created_at.desc(), MatchAnalysis.id.desc())
    )
    return list(db.scalars(query).all())
