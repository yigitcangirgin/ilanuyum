"""Application settings loaded from environment variables / .env."""

from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODELS = {
    "anthropic": "claude-haiku-5-5",
    "openai": "gpt-4o-mini",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    database_url: str = "sqlite:///./ilanuyum.db"
    secret_key: str = "dev-secret-change-me"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    llm_provider: Literal["anthropic", "openai"] = "anthropic"
    llm_model: str | None = None
    anthropic_api_key: str | None = None
    openai_api_key: str | None = None
    llm_base_url: str | None = None
    llm_json_mode: bool = True
    llm_timeout_seconds: float = 30.0

    embedding_provider: Literal["local", "gemini"] = "local"
    gemini_api_key: str | None = None

    broker_url: str = "amqp://guest:guest@localhost:5672//"
    redis_url: str = "redis://localhost:6379/0"
    rate_limit_store: Literal["redis", "database"] = "redis"
    match_rate_limit_per_hour: int = 10
    match_daily_limit: int = 0
    task_always_eager: bool = False
    demo_enabled: bool = False
    demo_hourly_limit: int = 30
    # Set on an old address: every page then redirects to this one.
    moved_to: str | None = None

    @field_validator("database_url")
    @classmethod
    def _use_psycopg_driver(cls, url: str) -> str:
        # Hosted Postgres (e.g. Neon) gives postgresql:// URLs; the installed driver is psycopg 3.
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def resolved_llm_model(self) -> str:
        return self.llm_model or DEFAULT_MODELS[self.llm_provider]


settings = Settings()
