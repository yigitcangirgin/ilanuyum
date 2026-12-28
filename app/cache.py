"""Cache for per-user stats and a fixed-window rate limit, in Redis or the database."""

import json
import time
from collections.abc import Callable
from typing import Any

from redis import Redis
from redis.exceptions import RedisError

from app.config import settings
from app.counters import DatabaseCounters

Store = Redis | DatabaseCounters

_client: Store | None = None


def get_redis() -> Store:
    global _client
    if _client is None and settings.rate_limit_store == "database":
        _client = DatabaseCounters()
    if _client is None:
        _client = Redis.from_url(
            settings.redis_url, decode_responses=True, socket_timeout=1, socket_connect_timeout=1
        )
    return _client


def cached_json(r: Store, key: str, ttl: int, compute: Callable[[], Any]) -> Any:
    try:
        hit = r.get(key)
        if hit is not None:
            return json.loads(hit)
    except RedisError:
        return compute()
    value = compute()
    try:
        r.set(key, json.dumps(value), ex=ttl)
    except RedisError:
        pass
    return value


def invalidate_user(r: Store, user_id: int) -> None:
    try:
        r.delete(f"stats:{user_id}", f"skills:{user_id}")
    except RedisError:
        pass


def _fixed_window(r: Store, prefix: str, limit: int, window: int) -> int | None:
    now = int(time.time())
    key = f"{prefix}:{now // window}"
    try:
        count = r.incr(key)
        if count == 1:
            r.expire(key, window)
    except RedisError:
        return None
    if count > limit:
        return window - now % window
    return None


def check_rate_limit(r: Store, user_id: int, limit: int, window: int = 3600) -> int | None:
    return _fixed_window(r, f"rl:match:{user_id}", limit, window)


def check_global_limit(r: Store, name: str, limit: int, window: int) -> int | None:
    """Fixed-window limit shared by every caller; a limit of 0 or less turns it off."""
    if limit <= 0:
        return None
    return _fixed_window(r, f"rl:global:{name}", limit, window)
