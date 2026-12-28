"""Rate-limit counters in the database, for hosts that have no Redis.

It offers the few Redis commands app.cache uses. Only counters are stored: the cache
part always misses, so cached values are simply computed again.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session, sessionmaker

from app.database import SessionLocal
from app.models import RateCounter


class DatabaseCounters:
    def __init__(self, session_factory: sessionmaker[Session] = SessionLocal) -> None:
        self._session_factory = session_factory

    def incr(self, key: str) -> int:
        """Add one in a single statement, so parallel requests cannot lose a count."""
        with self._session_factory() as db:
            dialect = postgresql if db.get_bind().dialect.name == "postgresql" else sqlite
            insert = dialect.insert(RateCounter).values(key=key, count=1)
            statement = insert.on_conflict_do_update(
                index_elements=[RateCounter.key], set_={"count": RateCounter.count + 1}
            ).returning(RateCounter.count)
            count = db.execute(statement).scalar_one()
            db.commit()
            return count

    def expire(self, key: str, seconds: int) -> None:
        now = datetime.now(UTC)
        with self._session_factory() as db:
            db.execute(delete(RateCounter).where(RateCounter.expires_at < now))
            db.execute(
                update(RateCounter)
                .where(RateCounter.key == key)
                .values(expires_at=now + timedelta(seconds=seconds))
            )
            db.commit()

    def get(self, key: str) -> None:
        return None

    def set(self, key: str, value: str, ex: int) -> None:
        return None

    def delete(self, *keys: str) -> None:
        return None
