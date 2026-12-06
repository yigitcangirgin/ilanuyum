"""Startup maintenance: analyses cut off by a restart are marked failed."""

from sqlalchemy.orm import Session, sessionmaker

from app.models import Application, MatchAnalysis, User
from app.startup import INTERRUPTED_MESSAGE, fail_interrupted_analyses


def test_interrupted_analyses_marked_failed(session_maker: sessionmaker[Session]) -> None:
    with session_maker() as db:
        user = User(email="alice@example.com", hashed_password="x")
        application = Application(company="Acme", position="Dev")
        user.applications.append(application)
        db.add(user)
        db.flush()
        analyses = {
            status: MatchAnalysis(
                application_id=application.id, status=status, model="m", cv_text="cv"
            )
            for status in ("pending", "running", "done")
        }
        db.add_all(analyses.values())
        db.commit()

        assert fail_interrupted_analyses(db) == 2

        for status in ("pending", "running"):
            db.refresh(analyses[status])
            assert analyses[status].status == "failed"
            assert analyses[status].error == INTERRUPTED_MESSAGE
            assert analyses[status].cv_text is None
        db.refresh(analyses["done"])
        assert analyses["done"].status == "done"
