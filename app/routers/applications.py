"""CRUD, stats and match analysis endpoints for job applications."""

from typing import Annotated

from fastapi import APIRouter, Path, Query, Response, status

from app.deps import CurrentUser, DbSession
from app.models import Application, ApplicationStatus, MatchAnalysis
from app.schemas import (
    DB_INT_MAX,
    ApplicationCreate,
    ApplicationRead,
    ApplicationUpdate,
    MatchRead,
    MatchRequest,
    SkillCount,
    StatsRead,
)
from app.services import analyses, applications

router = APIRouter(
    prefix="/applications",
    tags=["applications"],
    responses={401: {"description": "Missing, invalid or expired token"}},
)

RecordId = Annotated[int, Path(ge=1, le=DB_INT_MAX)]
NOT_FOUND = {404: {"description": "No such record, or it belongs to another user"}}


@router.get("", response_model=list[ApplicationRead])
def list_applications(
    db: DbSession,
    user: CurrentUser,
    status_filter: Annotated[ApplicationStatus | None, Query(alias="status")] = None,
    skip: Annotated[int, Query(ge=0, le=DB_INT_MAX)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Application]:
    return applications.list_owned(db, user, status_filter, skip, limit)


# /stats, /{application_id} yolundan ÖNCE tanımlanmalı, yoksa "stats" id sanılır.
@router.get("/stats", response_model=StatsRead)
def application_stats(db: DbSession, user: CurrentUser) -> StatsRead:
    return applications.status_stats(db, user)


@router.get("/skills/stats", response_model=list[SkillCount])
def skill_stats(db: DbSession, user: CurrentUser) -> list[SkillCount]:
    return applications.skill_stats(db, user)


@router.post("", response_model=ApplicationRead, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, db: DbSession, user: CurrentUser) -> Application:
    return applications.create(db, user, payload)


@router.get("/{application_id}", response_model=ApplicationRead, responses=NOT_FOUND)
def get_application(application_id: RecordId, db: DbSession, user: CurrentUser) -> Application:
    return applications.get_owned(db, user, application_id)


@router.put("/{application_id}", response_model=ApplicationRead, responses=NOT_FOUND)
def replace_application(
    application_id: RecordId, payload: ApplicationCreate, db: DbSession, user: CurrentUser
) -> Application:
    return applications.replace(db, user, application_id, payload)


@router.patch("/{application_id}", response_model=ApplicationRead, responses=NOT_FOUND)
def update_application(
    application_id: RecordId, payload: ApplicationUpdate, db: DbSession, user: CurrentUser
) -> Application:
    return applications.patch(db, user, application_id, payload)


@router.delete("/{application_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_application(application_id: RecordId, db: DbSession, user: CurrentUser) -> Response:
    applications.remove(db, user, application_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{application_id}/match",
    response_model=MatchRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        **NOT_FOUND,
        422: {"description": "No job description, or neither an uploaded CV nor cv_text"},
        429: {"description": "Hourly match analysis limit reached"},
        503: {"description": "No LLM API key configured, or the job queue is unavailable"},
    },
)
def create_match_analysis(
    application_id: RecordId, payload: MatchRequest, db: DbSession, user: CurrentUser
) -> MatchAnalysis:
    return analyses.start(db, user, application_id, payload)


@router.get("/{application_id}/matches/{match_id}", response_model=MatchRead, responses=NOT_FOUND)
def get_match_analysis(
    application_id: RecordId, match_id: RecordId, db: DbSession, user: CurrentUser
) -> MatchAnalysis:
    return analyses.get(db, user, application_id, match_id)


@router.get("/{application_id}/matches", response_model=list[MatchRead], responses=NOT_FOUND)
def list_match_analyses(
    application_id: RecordId, db: DbSession, user: CurrentUser
) -> list[MatchAnalysis]:
    """Previous analyses for one application, newest first."""
    return analyses.list_for(db, user, application_id)
