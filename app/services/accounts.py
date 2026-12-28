"""Registration, login and demo sessions."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cache import check_global_limit, get_redis
from app.config import settings
from app.demo import create_demo_user, purge_expired_demo_users
from app.errors import Conflict, InvalidCredentials, LimitReached, NotFound
from app.models import User
from app.security import create_access_token, hash_password, verify_password


def _by_email(db: Session, email: str) -> User | None:
    if "\x00" in email:
        return None  # PostgreSQL refuses NUL characters, so no stored email has one
    return db.scalars(select(User).where(User.email == email)).first()


def register(db: Session, email: str, password: str) -> User:
    email = email.strip().lower()
    if _by_email(db, email) is not None:
        raise Conflict("Email already registered")
    user = User(email=email, hashed_password=hash_password(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Aynı anda gelen iki istek yarışırsa unique kısıtı yakalar.
        db.rollback()
        raise Conflict("Email already registered") from None
    db.refresh(user)
    return user


def login(db: Session, email: str, password: str) -> str:
    """Return an access token."""
    user = _by_email(db, email.strip().lower())
    if user is None or not verify_password(password, user.hashed_password):
        raise InvalidCredentials("Incorrect email or password")
    return create_access_token(str(user.id))


def start_demo(db: Session) -> str:
    """Create a throwaway demo user and return its access token."""
    if not settings.demo_enabled:
        raise NotFound("Not Found")
    retry_after = check_global_limit(get_redis(), "demo", settings.demo_hourly_limit, 3600)
    if retry_after is not None:
        raise LimitReached("Too many demo sessions right now, try again later", retry_after)
    purge_expired_demo_users(db)
    user = create_demo_user(db)
    return create_access_token(str(user.id))
