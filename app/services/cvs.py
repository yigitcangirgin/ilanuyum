"""The current user's CV: upload, read and delete."""

from pathlib import PurePath
from typing import BinaryIO

from kombu.exceptions import OperationalError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.cv_text import CVTextError, pdf_to_text
from app.errors import Conflict, InvalidInput, NotFound, TooLarge, Unavailable, UnsupportedFile
from app.models import CV, Chunk, User
from app.schemas import CVRead
from app.tasks import index_cv
from app.worker import celery_app

CV_MAX_BYTES = 2 * 1024 * 1024


def _read_model(db: Session, cv: CV) -> CVRead:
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


def current_cv(db: Session, user: User) -> CV | None:
    return db.scalars(select(CV).where(CV.owner_id == user.id)).first()


def _get_cv(db: Session, user: User) -> CV:
    cv = current_cv(db, user)
    if cv is None:
        raise NotFound("CV not found")
    return cv


def _delete_cv(db: Session, cv: CV) -> None:
    db.execute(delete(Chunk).where(Chunk.cv_id == cv.id))
    db.delete(cv)
    db.flush()


def _extract_text(file: BinaryIO, content_type: str | None) -> str:
    if content_type != "application/pdf":
        raise UnsupportedFile("Only PDF files are accepted")
    data = file.read(CV_MAX_BYTES + 1)
    if len(data) > CV_MAX_BYTES:
        raise TooLarge("The file is larger than 2 MB")
    if not data.startswith(b"%PDF"):
        raise UnsupportedFile("Only PDF files are accepted")
    try:
        text = pdf_to_text(data)
    except CVTextError as exc:
        raise InvalidInput("Could not read the PDF") from exc
    if not text:
        raise InvalidInput("No text found in the PDF (scanned image?)")
    return text


def upload(
    db: Session, user: User, file: BinaryIO, filename: str | None, content_type: str | None
) -> CVRead:
    """Replace the user's CV and queue it for indexing."""
    text = _extract_text(file, content_type)
    try:
        ensure_queue()
    except OperationalError as exc:
        raise Unavailable("Queue unavailable") from exc

    existing = current_cv(db, user)
    if existing is not None:
        _delete_cv(db, existing)
    name = PurePath((filename or "cv.pdf").replace("\\", "/")).name[:255] or "cv.pdf"
    cv = CV(owner_id=user.id, filename=name, text=text, indexed=False)
    db.add(cv)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict("Another CV upload is in progress, try again") from exc

    try:
        index_cv.delay(cv.id)
    except OperationalError as exc:
        db.delete(cv)
        db.commit()
        raise Unavailable("Queue unavailable") from exc

    db.refresh(cv)
    return _read_model(db, cv)


def read(db: Session, user: User) -> CVRead:
    return _read_model(db, _get_cv(db, user))


def remove(db: Session, user: User) -> None:
    _delete_cv(db, _get_cv(db, user))
    db.commit()
