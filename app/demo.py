"""Per-visitor demo sandbox: a throwaway user with sample postings and a sample CV.

Every "Try the demo" click gets its own user, so a visitor who uploads a real CV
never shows it to the next visitor. Demo users are deleted after DEMO_TTL.
"""

import logging
import secrets
from datetime import UTC, datetime, timedelta

from kombu.exceptions import OperationalError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import CV, Application, Chunk, User
from app.security import hash_password
from app.tasks import extract_application_skills, index_application, index_cv

log = logging.getLogger(__name__)

DEMO_EMAIL_DOMAIN = "demo.ilanuyum.invalid"
DEMO_TTL = timedelta(hours=24)

# Fictional companies and a fictional candidate; no real organisation or person.
DEMO_POSTINGS: list[dict[str, str]] = [
    {
        "company": "Northwind Logistics",
        "position": "Junior Python Backend Developer",
        "status": "applied",
        "job_description": (
            "We build the APIs behind our shipment tracking platform.\n"
            "- Develop REST APIs with Python and FastAPI\n"
            "- Model data in PostgreSQL with SQLAlchemy\n"
            "- Write tests with pytest\n"
            "- Run background jobs on Celery\n"
            "- Nice to have: Docker and Docker Compose\n"
            "- 0-2 years of experience"
        ),
    },
    {
        "company": "Brightleaf Health",
        "position": "Backend Engineer (Django)",
        "status": "interview",
        "job_description": (
            "Join the team behind our patient scheduling product.\n"
            "- Build features in Django and Django REST Framework\n"
            "- Design PostgreSQL schemas\n"
            "- Review pull requests and write clean, tested code\n"
            "- 1+ years of Python experience"
        ),
    },
    {
        "company": "Ferro Systems",
        "position": "Java Developer",
        "status": "applied",
        "job_description": (
            "We are looking for a Java developer for our Spring Boot microservices.\n"
            "- 3+ years of Java\n"
            "- Spring Boot and Hibernate\n"
            "- Kafka event streaming\n"
            "- Kubernetes deployments\n"
            "- Oracle databases"
        ),
    },
    {
        "company": "Quanta Analytics",
        "position": "Junior Data Engineer",
        "status": "applied",
        "job_description": (
            "Build and maintain data pipelines for our analysts.\n"
            "- Write data pipelines in Python\n"
            "- Write SQL against PostgreSQL\n"
            "- Schedule jobs and clean messy datasets\n"
            "- Familiarity with Docker and Linux\n"
            "- No minimum years of experience"
        ),
    },
    {
        "company": "Pixelmint Studio",
        "position": "Frontend Developer (React)",
        "status": "rejected",
        "job_description": (
            "Build user interfaces for our design tools.\n"
            "- React and TypeScript\n"
            "- Strong CSS skills\n"
            "- State management and component testing\n"
            "- 2+ years of frontend experience"
        ),
    },
]

DEMO_CV_TEXT = """Alex Morgan
Junior Python Backend Developer

Summary
Backend developer who builds tested REST APIs with FastAPI, PostgreSQL and Docker.

Skills
Python, SQL, FastAPI, Django, SQLAlchemy, Alembic, PostgreSQL, pytest, Docker,
Docker Compose, GitHub Actions, Celery, RabbitMQ, Git, Linux

Projects
Parcel Tracker API: FastAPI and PostgreSQL service with JWT auth, a shipment state
machine and an event history table; tested with pytest and run in Docker Compose.
Task Board: Django REST Framework app with per-user permissions and pagination.

Experience
Software Intern, Example Labs (3 months): built a Python web app with a SQL database.

Education
B.Sc. Software Engineering
"""


def _queue(task, item_id: int) -> None:
    try:
        task.delay(item_id)
    except OperationalError:
        log.warning("queue unavailable, demo item %s not indexed by %s", item_id, task.name)


def create_demo_user(db: Session) -> User:
    user = User(
        email=f"demo-{secrets.token_hex(6)}@{DEMO_EMAIL_DOMAIN}",
        hashed_password=hash_password(secrets.token_urlsafe(32)),
    )
    for posting in DEMO_POSTINGS:
        user.applications.append(Application(**posting))
    db.add(user)
    db.flush()
    cv = CV(owner_id=user.id, filename="sample_cv.pdf", text=DEMO_CV_TEXT, indexed=False)
    db.add(cv)
    db.commit()
    for application in user.applications:
        _queue(extract_application_skills, application.id)
        _queue(index_application, application.id)
    _queue(index_cv, cv.id)
    db.refresh(user)
    return user


def purge_expired_demo_users(db: Session, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(UTC)) - DEMO_TTL
    ids = list(
        db.scalars(
            select(User.id).where(
                User.email.like(f"%@{DEMO_EMAIL_DOMAIN}"), User.created_at < cutoff
            )
        )
    )
    if not ids:
        return 0
    db.execute(delete(Chunk).where(Chunk.owner_id.in_(ids)))
    db.execute(delete(CV).where(CV.owner_id.in_(ids)))
    for user in db.scalars(select(User).where(User.id.in_(ids))):
        db.delete(user)
    db.commit()
    return len(ids)
