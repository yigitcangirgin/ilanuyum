"""Registration, login and current-user endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.cache import check_global_limit, get_redis
from app.config import settings
from app.demo import create_demo_user, purge_expired_demo_users
from app.deps import CurrentUser, DbSession
from app.models import User
from app.schemas import Token, UserCreate, UserRead
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, db: DbSession) -> User:
    email = payload.email.strip().lower()
    if db.scalars(select(User).where(User.email == email)).first() is not None:
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(email=email, hashed_password=hash_password(payload.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # Aynı anda gelen iki istek yarışırsa unique kısıtı yakalar.
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    email = form.username.strip().lower()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None or not verify_password(form.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return Token(access_token=create_access_token(str(user.id)))


@router.post("/demo", response_model=Token)
def demo(db: DbSession) -> Token:
    if not settings.demo_enabled:
        raise HTTPException(status_code=404, detail="Not Found")
    retry_after = check_global_limit(get_redis(), "demo", settings.demo_hourly_limit, 3600)
    if retry_after is not None:
        raise HTTPException(
            status_code=429,
            detail="Too many demo sessions right now, try again later",
            headers={"Retry-After": str(retry_after)},
        )
    purge_expired_demo_users(db)
    user = create_demo_user(db)
    return Token(access_token=create_access_token(str(user.id)))


@router.get("/me", response_model=UserRead)
def me(current_user: CurrentUser) -> User:
    return current_user
