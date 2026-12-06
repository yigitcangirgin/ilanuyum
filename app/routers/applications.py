"""CRUD and stats endpoints for job applications."""

from collections import Counter
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Response, status
from kombu.exceptions import OperationalError
from sqlalchemy import delete, func, select, update

from app.cache import (
    cached_json,
    check_global_limit,
    check_rate_limit,
    get_redis,
    invalidate_user,
)
from app.config import settings
from app.deps import CurrentUser, DbSession
from app.llm import llm_is_configured
from app.match_status import MatchStatus, transition
from app.models import CV, Application, ApplicationStatus, Chunk, MatchAnalysis
from app.schemas import (
    CV_TEXT_MAX,
    ApplicationCreate,
    ApplicationRead,
    ApplicationUpdate,
    MatchRead,
    MatchRequest,
    SkillCount,
    StatsRead,
)
from app.tasks import extract_application_skills, index_application, run_match_analysis

router = APIRouter(prefix="/applications", tags=["applications"])

STATS_TTL = 600


def _to_columns(data: dict[str, Any]) -> dict[str, Any]:
    """Convert the status enum to its plain string value for storage."""
    if "status" in data:
        data["status"] = ApplicationStatus(data["status"]).value
    return data


def _queue_posting_jobs(db: DbSession, application_id: int) -> None:
    db.execute(delete(Chunk).where(Chunk.application_id == application_id))
    db.execute(update(Application).where(Application.id == application_id).values(indexed=False))
    db.commit()
    try:
        extract_application_skills.delay(application_id)
    except OperationalError:
        extract_application_skills(application_id)
    try:
        index_application.delay(application_id)
    except OperationalError:
        pass


def _get_owned(db: DbSession, user: CurrentUser, application_id: int) -> Application:
    # Başkasının kaydı için de 404 dönüyoruz ki kaydın varlığı sızmasın.
    application = db.scalars(
        select(Application).where(Application.id == application_id, Application.owner_id == user.id)
    ).first()
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return application


@router.get("", response_model=list[ApplicationRead])
def list_applications(
    db: DbSession,
    user: CurrentUser,
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Application]:
    query = select(Application).where(Application.owner_id == user.id)
    if status_filter is not None:
        query = query.where(Application.status == status_filter.value)
    query = (
        query.order_by(Application.applied_at.desc(), Application.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(query).all())


# /stats, /{application_id} yolundan ÖNCE tanımlanmalı, yoksa "stats" id sanılır.
@router.get("/stats", response_model=StatsRead)
def application_stats(db: DbSession, user: CurrentUser) -> StatsRead:
    def compute() -> dict[str, Any]:
        rows = db.execute(
            select(Application.status, func.count())
            .where(Application.owner_id == user.id)
            .group_by(Application.status)
        ).all()
        by_status = {item.value: 0 for item in ApplicationStatus}
        for status_value, count in rows:
            by_status[status_value] = count
        return {"total": sum(by_status.values()), "by_status": by_status}

    return StatsRead(**cached_json(get_redis(), f"stats:{user.id}", STATS_TTL, compute))


@router.get("/skills/stats", response_model=list[SkillCount])
def skill_stats(db: DbSession, user: CurrentUser) -> list[SkillCount]:
    def compute() -> list[dict[str, Any]]:
        rows = db.scalars(
            select(Application.skills).where(
                Application.owner_id == user.id, Application.skills.is_not(None)
            )
        ).all()
        counts = Counter(skill for skills in rows for skill in skills)
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))
        return [{"skill": skill, "count": count} for skill, count in ranked]

    cached = cached_json(get_redis(), f"skills:{user.id}", STATS_TTL, compute)
    return [SkillCount(**item) for item in cached]


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, db: DbSession, user: CurrentUser) -> Application:
    application = Application(owner_id=user.id, **_to_columns(payload.model_dump()))
    db.add(application)
    db.commit()
    invalidate_user(get_redis(), user.id)
    if application.job_description:
        _queue_posting_jobs(db, application.id)
    db.refresh(application)
    return application


@router.get("/{application_id}", response_model=ApplicationRead)
def get_application(application_id: int, db: DbSession, user: CurrentUser) -> Application:
    return _get_owned(db, user, application_id)


@router.put("/{application_id}", response_model=ApplicationRead)
def replace_application(
    application_id: int, payload: ApplicationCreate, db: DbSession, user: CurrentUser
) -> Application:
    application = _get_owned(db, user, application_id)
    for field, value in _to_columns(payload.model_dump()).items():
        setattr(application, field, value)
    db.commit()
    invalidate_user(get_redis(), user.id)
    _queue_posting_jobs(db, application.id)
    db.refresh(application)
    return application


@router.patch("/{application_id}", response_model=ApplicationRead)
def update_application(
    application_id: int, payload: ApplicationUpdate, db: DbSession, user: CurrentUser
) -> Application:
    application = _get_owned(db, user, application_id)
    changes = _to_columns(payload.model_dump(exclude_unset=True))
    for field, value in changes.items():
        setattr(application, field, value)
    db.commit()
    invalidate_user(get_redis(), user.id)
    if "job_description" in changes:
        _queue_posting_jobs(db, application.id)
    db.refresh(application)
    return application


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(application_id: int, db: DbSession, user: CurrentUser) -> Response:
    application = _get_owned(db, user, application_id)
    db.delete(application)
    db.commit()
    invalidate_user(get_redis(), user.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{application_id}/match",
    response_model=MatchRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        422: {"description": "No job description, or neither an uploaded CV nor cv_text"},
        429: {"description": "Hourly match analysis limit reached"},
        503: {"description": "No LLM API key configured, or the job queue is unavailable"},
    },
)
def create_match_analysis(
    application_id: int, payload: MatchRequest, db: DbSession, user: CurrentUser
) -> MatchAnalysis:
    application = _get_owned(db, user, application_id)
    if not llm_is_configured():
        raise HTTPException(
            status_code=503,
            detail="Match analysis is not configured: set the API key for LLM_PROVIDER",
        )
    if payload.job_description is not None:
        application.job_description = payload.job_description
    if not (application.job_description or "").strip():
        raise HTTPException(
            status_code=422,
            detail="Add a job_description to the application or send one in the request",
        )
    cv_text = payload.cv_text
    if cv_text is None:
        uploaded = db.scalars(select(CV).where(CV.owner_id == user.id)).first()
        if uploaded is None:
            db.rollback()
            raise HTTPException(status_code=422, detail="Upload a CV or send cv_text")
        cv_text = uploaded.text[:CV_TEXT_MAX]
    retry_after = check_rate_limit(get_redis(), user.id, settings.match_rate_limit_per_hour)
    if retry_after is not None:
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail="Too many match analyses, try again later",
            headers={"Retry-After": str(retry_after)},
        )
    retry_after = check_global_limit(get_redis(), "match", settings.match_daily_limit, 86400)
    if retry_after is not None:
        db.rollback()
        raise HTTPException(
            status_code=429,
            detail="The demo's daily analysis limit is reached, try again tomorrow",
            headers={"Retry-After": str(retry_after)},
        )

    analysis = MatchAnalysis(
        application_id=application.id,
        cv_text=cv_text,
        model=settings.resolved_llm_model,
    )
    db.add(analysis)
    db.commit()
    if payload.job_description is not None:
        _queue_posting_jobs(db, application.id)

    try:
        run_match_analysis.delay(analysis.id)
    except OperationalError as exc:
        analysis.status = transition(MatchStatus.PENDING, MatchStatus.FAILED).value
        analysis.error = "Queue unavailable"
        analysis.cv_text = None
        db.commit()
        raise HTTPException(status_code=503, detail="Queue unavailable") from exc

    db.refresh(analysis)
    return analysis


@router.get("/{application_id}/matches/{match_id}", response_model=MatchRead)
def get_match_analysis(
    application_id: int, match_id: int, db: DbSession, user: CurrentUser
) -> MatchAnalysis:
    application = _get_owned(db, user, application_id)
    analysis = db.scalars(
        select(MatchAnalysis).where(
            MatchAnalysis.id == match_id, MatchAnalysis.application_id == application.id
        )
    ).first()
    if analysis is None:
        raise HTTPException(status_code=404, detail="Match analysis not found")
    return analysis


@router.get("/{application_id}/matches", response_model=list[MatchRead])
def list_match_analyses(
    application_id: int, db: DbSession, user: CurrentUser
) -> list[MatchAnalysis]:
    """Previous analyses for one application, newest first."""
    application = _get_owned(db, user, application_id)
    query = (
        select(MatchAnalysis)
        .where(MatchAnalysis.application_id == application.id)
        .order_by(MatchAnalysis.created_at.desc(), MatchAnalysis.id.desc())
    )
    return list(db.scalars(query).all())
