# Single-container image for Hugging Face Spaces (free CPU tier).
# Runs Redis (Celery broker), the Celery worker and the API side by side.
# Local development keeps using the root Dockerfile and docker-compose.yml (RabbitMQ).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends redis-server \
    && rm -rf /var/lib/apt/lists/*

ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FASTEMBED_CACHE_PATH=/models \
    PORT=7860 \
    BROKER_URL=redis://localhost:6379/0 \
    REDIS_URL=redis://localhost:6379/1 \
    LLM_PROVIDER=openai \
    LLM_JSON_MODE=true \
    DEMO_ENABLED=true \
    MATCH_DAILY_LIMIT=50

WORKDIR /app

COPY pyproject.toml uv.lock* ./
RUN uv sync --no-dev --no-install-project

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini start.sh ./

# Hugging Face runs the container as uid 1000.
RUN useradd --create-home --uid 1000 appuser \
    && mkdir /models && chown -R appuser:appuser /app /models
USER appuser

# Download the embedding model at build time so a woken-up Space answers at once.
RUN python -c "from app.embeddings import LocalEmbedder; LocalEmbedder().embed(['warm up'])"

EXPOSE 7860

CMD ["bash", "/app/start.sh"]
