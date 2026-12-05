#!/usr/bin/env bash
# Start Redis, run migrations and maintenance, then the worker and the API.
# If either long-running process exits, exit too so the platform restarts the container.
set -eu

redis-server --bind 127.0.0.1 --save "" --appendonly no --daemonize yes

alembic upgrade head
python -m app.startup

celery -A app.worker worker --loglevel=info --concurrency=1 &
uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-7860}" &

wait -n
exit 1
