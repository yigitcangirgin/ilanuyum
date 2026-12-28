"""Ranks the user's postings against their CV with stored embeddings."""

from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import Conflict
from app.models import Application, Chunk, User
from app.ranking import Coverage, cover_threshold, coverage, skill_min_similarity
from app.schemas import EvidenceRead, RankedApplication, RankingRead
from app.services.cvs import current_cv

EVIDENCE_LIMIT = 5

Embedded = list[tuple[str, list[float]]]


def _load_chunks(db: Session, user: User, cv_id: int) -> tuple[Embedded, dict[int, Embedded]]:
    """CV chunks, and posting chunks grouped by application."""
    rows = db.execute(
        select(Chunk.cv_id, Chunk.application_id, Chunk.text, Chunk.embedding)
        .where(Chunk.owner_id == user.id)
        .order_by(Chunk.position)
    ).all()
    cv_chunks: Embedded = []
    by_application: dict[int, Embedded] = defaultdict(list)
    for chunk_cv_id, application_id, text, embedding in rows:
        if chunk_cv_id == cv_id:
            cv_chunks.append((text, embedding))
        elif application_id is not None:
            by_application[application_id].append((text, embedding))
    return cv_chunks, by_application


def _to_read(application: Application, result: Coverage) -> RankedApplication:
    return RankedApplication(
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


def rank(db: Session, user: User, limit: int) -> RankingRead:
    cv = current_cv(db, user)
    if cv is None:
        raise Conflict("Upload a CV first")
    if not cv.indexed:
        raise Conflict("Your CV is still being indexed, try again shortly")

    applications = db.scalars(
        select(Application).where(
            Application.owner_id == user.id,
            func.length(func.trim(func.coalesce(Application.job_description, ""))) > 0,
        )
    ).all()
    cv_chunks, by_application = _load_chunks(db, user, cv.id)
    ranked = [
        _to_read(
            a, coverage(by_application[a.id], cv_chunks, cover_threshold(), skill_min_similarity())
        )
        for a in applications
        if a.indexed
    ]
    ranked.sort(key=lambda item: (item.score, item.application_id), reverse=True)
    not_indexed = sorted(a.id for a in applications if not a.indexed)
    return RankingRead(items=ranked[:limit], not_indexed=not_indexed)
