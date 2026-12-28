# Single-container image for Render's free web service (512 MB RAM, no background workers).
# Embeddings come from the Gemini API, so no local model is downloaded or loaded.
# Local development keeps using the root Dockerfile and docker-compose.yml.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends redis-server \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    REDIS_URL=redis://localhost:6379/0 \
    TASK_ALWAYS_EAGER=true \
    EMBEDDING_PROVIDER=gemini \
    LLM_PROVIDER=openai \
    LLM_JSON_MODE=true \
    DEMO_ENABLED=true \
    MATCH_DAILY_LIMIT=50

WORKDIR /app

COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
COPY deploy/render/start.sh ./start.sh

RUN useradd --create-home --uid 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 10000

CMD ["bash", "/app/start.sh"]
