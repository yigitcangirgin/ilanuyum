"""Registration, login and current-user endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from app.deps import CurrentUser, DbSession
from app.models import User
from app.schemas import Token, UserCreate, UserRead
from app.services import accounts

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"description": "Email already registered"}},
)
def register(payload: UserCreate, db: DbSession) -> User:
    return accounts.register(db, payload.email, payload.password)


@router.post(
    "/login", response_model=Token, responses={401: {"description": "Wrong email or password"}}
)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], db: DbSession) -> Token:
    return Token(access_token=accounts.login(db, form.username, form.password))


@router.post(
    "/demo",
    response_model=Token,
    responses={
        404: {"description": "The demo is switched off on this instance"},
        429: {"description": "Too many demo sessions, see Retry-After"},
    },
)
def demo(db: DbSession) -> Token:
    return Token(access_token=accounts.start_demo(db))


@router.get(
    "/me",
    response_model=UserRead,
    responses={401: {"description": "Missing, invalid or expired token"}},
)
def me(current_user: CurrentUser) -> User:
    return current_user
