#!/usr/bin/env bash
# Start Redis (cache and rate limits only), run migrations and maintenance, then the API.
# Background jobs run inside the API process (TASK_ALWAYS_EAGER), so there is no worker.
set -eu

redis-server --bind 127.0.0.1 --save "" --appendonly no --maxmemory 32mb --daemonize yes

alembic upgrade head
python -m app.startup

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}"
