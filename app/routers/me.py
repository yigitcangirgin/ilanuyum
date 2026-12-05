"""Endpoints for the current user's CV."""

from collections import defaultdict
from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Query, Response, UploadFile, status
from kombu.exceptions import OperationalError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.cv_text import CVTextError, pdf_to_text
from app.deps import CurrentUser, DbSession
from app.models import CV, Application, Chunk
from app.ranking import cover_threshold, coverage
from app.schemas import CVRead, EvidenceRead, RankedApplication, RankingRead
from app.tasks import index_cv
from app.worker import celery_app

router = APIRouter(prefix="/me", tags=["me"])

CV_MAX_BYTES = 2 * 1024 * 1024
EVIDENCE_LIMIT = 5


def _read_model(db: DbSession, cv: CV) -> CVRead:
    count = db.scalar(select(func.count()).select_from(Chunk).where(Chunk.cv_id == cv.id)) or 0
    return CVRead(
        id=cv.id,
        filename=cv.filename,
        indexed=cv.indexed,
        chunk_count=count,
        created_at=cv.created_at,
    )


def ensure_queue() -> None:
    """Raise OperationalError when the broker cannot be reached."""
    if settings.task_always_eager:
        return
    with celery_app.connection_for_write() as connection:
        connection.ensure_connection(max_retries=1, timeout=2)


def _current_cv(db: DbSession, user: CurrentUser) -> CV | None:
    return db.scalars(select(CV).where(CV.owner_id == user.id)).first()


def _get_cv(db: DbSession, user: CurrentUser) -> CV:
    cv = _current_cv(db, user)
    if cv is None:
        raise HTTPException(status_code=404, detail="CV not found")
    return cv


def _delete_cv(db: DbSession, cv: CV) -> None:
    db.execute(delete(Chunk).where(Chunk.cv_id == cv.id))
    db.delete(cv)
    db.flush()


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
    if file.content_type != "application/pdf":
        raise HTTPException(status_code=415, detail="Only PDF files are accepted")
    data = file.file.read(CV_MAX_BYTES + 1)
    if len(data) > CV_MAX_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 2 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=415, detail="Only PDF files are accepted")
    try:
        text = pdf_to_text(data)
    except CVTextError as exc:
        raise HTTPException(status_code=422, detail="Could not read the PDF") from exc
    if not text:
        raise HTTPException(status_code=422, detail="No text found in the PDF (scanned image?)")

    try:
        ensure_queue()
    except OperationalError as exc:
        raise HTTPException(status_code=503, detail="Queue unavailable") from exc

    existing = _current_cv(db, user)
    if existing is not None:
        _delete_cv(db, existing)
    filename = PurePath((file.filename or "cv.pdf").replace("\\", "/")).name[:255] or "cv.pdf"
    cv = CV(owner_id=user.id, filename=filename, text=text, indexed=False)
    db.add(cv)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409, detail="Another CV upload is in progress, try again"
        ) from exc

    try:
        index_cv.delay(cv.id)
    except OperationalError as exc:
        db.delete(cv)
        db.commit()
        raise HTTPException(status_code=503, detail="Queue unavailable") from exc

    db.refresh(cv)
    return _read_model(db, cv)


@router.get("/cv", response_model=CVRead)
def get_cv(db: DbSession, user: CurrentUser) -> CVRead:
    return _read_model(db, _get_cv(db, user))


@router.delete("/cv", status_code=status.HTTP_204_NO_CONTENT)
def delete_cv(db: DbSession, user: CurrentUser) -> Response:
    _delete_cv(db, _get_cv(db, user))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/matches", response_model=RankingRead, responses={409: {"description": "No usable CV"}}
)
def ranked_matches(
    db: DbSession, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=50)] = 20
) -> RankingRead:
    cv = _current_cv(db, user)
    if cv is None:
        raise HTTPException(status_code=409, detail="Upload a CV first")
    if not cv.indexed:
        raise HTTPException(
            status_code=409, detail="Your CV is still being indexed, try again shortly"
        )

    applications = db.scalars(
        select(Application).where(
            Application.owner_id == user.id,
            func.length(func.trim(func.coalesce(Application.job_description, ""))) > 0,
        )
    ).all()
    rows = db.execute(
        select(Chunk.cv_id, Chunk.application_id, Chunk.text, Chunk.embedding)
        .where(Chunk.owner_id == user.id)
        .order_by(Chunk.position)
    ).all()
    cv_chunks: list[tuple[str, list[float]]] = []
    by_application: dict[int, list[tuple[str, list[float]]]] = defaultdict(list)
    for cv_id, application_id, text, embedding in rows:
        if cv_id == cv.id:
            cv_chunks.append((text, embedding))
        elif application_id is not None:
            by_application[application_id].append((text, embedding))

    ranked = []
    for application in applications:
        if not application.indexed:
            continue
        result = coverage(by_application[application.id], cv_chunks, cover_threshold())
        ranked.append(
            RankedApplication(
                application_id=application.id,
                company=application.company,
                position=application.position,
                score=result.score,
                covered=result.covered,
                total=result.total,
                evidence=[
                    EvidenceRead(
                        requirement=item.requirement,
                        cv_text=item.cv_text,
                        similarity=round(item.similarity, 2),
                        covered=item.covered,
                    )
                    for item in result.evidence[:EVIDENCE_LIMIT]
                ],
            )
        )
    ranked.sort(key=lambda item: (item.score, item.application_id), reverse=True)
    not_indexed = sorted(a.id for a in applications if not a.indexed)
    return RankingRead(items=ranked[:limit], not_indexed=not_indexed)
