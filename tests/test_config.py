"""Settings normalise a pasted Postgres URL to the installed psycopg 3 driver."""

import pytest

from app.config import Settings


@pytest.mark.parametrize(
    "raw",
    [
        "postgresql://u:p@host/db?sslmode=require",
        "postgres://u:p@host/db?sslmode=require",
        "postgresql+psycopg://u:p@host/db?sslmode=require",
    ],
)
def test_postgres_url_uses_psycopg_driver(raw: str) -> None:
    assert Settings(database_url=raw).database_url == (
        "postgresql+psycopg://u:p@host/db?sslmode=require"
    )


def test_sqlite_url_is_unchanged() -> None:
    assert Settings(database_url="sqlite:///./x.db").database_url == "sqlite:///./x.db"
