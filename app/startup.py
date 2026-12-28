"""Maintenance run once when the container starts (python -m app.startup).

The deployed image keeps its Celery queue in an in-container Redis, so a restart
loses queued work. Analyses that were waiting or running are marked failed so the
user sees a clear message and can start them again.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.demo import purge_expired_demo_users
from app.match_status import MatchStatus, transition
from app.models import MatchAnalysis

log = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "Interrupted by a restart, please try again"


def fail_interrupted_analyses(db: Session) -> int:
    open_states = (MatchStatus.PENDING.value, MatchStatus.RUNNING.value)
    analyses = db.scalars(select(MatchAnalysis).where(MatchAnalysis.status.in_(open_states)))
    count = 0
    for analysis in analyses:
        analysis.status = transition(MatchStatus(analysis.status), MatchStatus.FAILED).value
        analysis.error = INTERRUPTED_MESSAGE
        analysis.cv_text = None
        count += 1
    db.commit()
    return count


def run_startup_maintenance() -> None:
    with SessionLocal() as db:
        log.info("marked %d interrupted analyses as failed", fail_interrupted_analyses(db))
        if settings.demo_enabled:
            log.info("purged %d expired demo users", purge_expired_demo_users(db))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    run_startup_maintenance()
