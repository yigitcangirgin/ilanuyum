"""Endpoints for the current user's CV."""

from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile, status

from app.deps import CurrentUser, DbSession
from app.schemas import CVRead, RankingRead
from app.services import cvs, matches

router = APIRouter(
    prefix="/me",
    tags=["me"],
    responses={401: {"description": "Missing, invalid or expired token"}},
)

NO_CV = {404: {"description": "No CV uploaded"}}


@router.post(
    "/cv",
    response_model=CVRead,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        413: {"description": "File larger than 2 MB"},
        415: {"description": "Not a PDF"},
        422: {"description": "The PDF is unreadable or has no text"},
        409: {"description": "Another upload by the same user is in progress"},
        503: {"description": "The job queue is unavailable"},
    },
)
def upload_cv(db: DbSession, user: CurrentUser, file: Annotated[UploadFile, File()]) -> CVRead:
    return cvs.upload(db, user, file.file, file.filename, file.content_type)


@router.get("/cv", response_model=CVRead, responses=NO_CV)
def get_cv(db: DbSession, user: CurrentUser) -> CVRead:
    return cvs.read(db, user)


@router.delete("/cv", status_code=status.HTTP_204_NO_CONTENT, responses=NO_CV)
def delete_cv(db: DbSession, user: CurrentUser) -> Response:
    cvs.remove(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/matches", response_model=RankingRead, responses={409: {"description": "No usable CV"}}
)
def ranked_matches(
    db: DbSession, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=50)] = 20
) -> RankingRead:
    return matches.rank(db, user, limit)
