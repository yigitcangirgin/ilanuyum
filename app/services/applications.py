"""Job applications: CRUD, statistics and the background jobs a posting needs."""

from collections import Counter
from typing import Any

from kombu.exceptions import OperationalError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.cache import cached_json, get_redis, invalidate_user
from app.errors import NotFound
from app.models import CV, Application, ApplicationStatus, Chunk, User
from app.schemas import ApplicationCreate, ApplicationUpdate, SkillCount, StatsRead
from app.skills import shown_skills
from app.tasks import extract_application_skills, index_application

STATS_TTL = 600


def _to_columns(data: dict[str, Any]) -> dict[str, Any]:
    """Convert the status enum to its plain string value for storage."""
    if "status" in data:
        data["status"] = ApplicationStatus(data["status"]).value
    return data


def queue_posting_jobs(db: Session, application_id: int) -> None:
    """Extract skills and re-index the posting after its text changed."""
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


def get_owned(db: Session, user: User, application_id: int) -> Application:
    # Başkasının kaydı için de 404 dönüyoruz ki kaydın varlığı sızmasın.
    application = db.scalars(
        select(Application).where(Application.id == application_id, Application.owner_id == user.id)
    ).first()
    if application is None:
        raise NotFound("Application not found")
    return application


def list_owned(
    db: Session, user: User, status: ApplicationStatus | None, skip: int, limit: int
) -> list[Application]:
    query = select(Application).where(Application.owner_id == user.id)
    if status is not None:
        query = query.where(Application.status == status.value)
    query = (
        query.order_by(Application.applied_at.desc(), Application.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(query).all())


def status_stats(db: Session, user: User) -> StatsRead:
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


def skill_stats(db: Session, user: User) -> list[SkillCount]:
    def compute() -> list[dict[str, Any]]:
        rows = db.scalars(
            select(Application.skills).where(
                Application.owner_id == user.id, Application.skills.is_not(None)
            )
        ).all()
        counts = Counter(skill for skills in rows for skill in skills or [])
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0].casefold()))
        return [{"skill": skill, "count": count} for skill, count in ranked]

    cached = cached_json(get_redis(), f"skills:{user.id}", STATS_TTL, compute)
    # Read outside the cache, so a new CV shows at once.
    cv_text = db.scalar(select(CV.text).where(CV.owner_id == user.id))
    shown = None if cv_text is None else shown_skills(cv_text)
    return [
        SkillCount(**item, in_cv=None if shown is None else item["skill"] in shown)
        for item in cached
    ]


def create(db: Session, user: User, payload: ApplicationCreate) -> Application:
    application = Application(owner_id=user.id, **_to_columns(payload.model_dump()))
    db.add(application)
    db.commit()
    invalidate_user(get_redis(), user.id)
    if application.job_description:
        queue_posting_jobs(db, application.id)
    db.refresh(application)
    return application


def _save(db: Session, application: Application, changes: dict[str, Any]) -> Application:
    for field, value in changes.items():
        setattr(application, field, value)
    db.commit()
    invalidate_user(get_redis(), application.owner_id)
    if "job_description" in changes:
        queue_posting_jobs(db, application.id)
    db.refresh(application)
    return application


def replace(
    db: Session, user: User, application_id: int, payload: ApplicationCreate
) -> Application:
    application = get_owned(db, user, application_id)
    return _save(db, application, _to_columns(payload.model_dump()))


def patch(db: Session, user: User, application_id: int, payload: ApplicationUpdate) -> Application:
    application = get_owned(db, user, application_id)
    return _save(db, application, _to_columns(payload.model_dump(exclude_unset=True)))


def remove(db: Session, user: User, application_id: int) -> None:
    db.delete(get_owned(db, user, application_id))
    db.commit()
    invalidate_user(get_redis(), user.id)
