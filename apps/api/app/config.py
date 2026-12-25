"""App settings. Priority: env vars > .env file > defaults below."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../../.env", ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    APP_ENV: Literal["local", "production"] = "local"
    LOG_LEVEL: str = "INFO"

    POSTGRES_USER: str = "jobcopilot"
    POSTGRES_PASSWORD: str = "change_me_local_only"
    POSTGRES_DB: str = "jobcopilot"
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5433

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6380

    DATA_DIR: Path = Path("../../data")

    FETCH_INTERVAL_MINUTES: int = 120
    YC_SYNC_HOUR: int = 6  # daily YC company-list sync at HH:30 Asia/Kolkata
    YC_BATCH: int = 80  # YC companies fetched per 2-hour run (3 s apart, ~4 min)
    # Comma-separated origins allowed to call the API from a browser (the dashboard).
    WEB_ORIGINS: str = "http://localhost:3010"

    # Claude scoring (Step D). The key lives in .env; without it scoring is off.
    ANTHROPIC_API_KEY: str | None = None
    LLM_MODEL: str = "claude-opus-5-5"
    LLM_EFFORT: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    SCORE_AUTO: bool = False  # score new fitting jobs every 2 h (spends money: off until you turn it on)
    SCORE_DAILY_LIMIT: int = 60  # most jobs scored per day, auto + manual runs together
    SCORE_CONCURRENCY: int = 3

    @property
    def web_origins(self) -> list[str]:
        return [o.strip() for o in self.WEB_ORIGINS.split(",") if o.strip()]

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def database_url_sync(self) -> str:
        return self.database_url.replace("+asyncpg", "+psycopg2")

    @property
    def redis_url(self) -> str:
        return f"redis://{self.REDIS_HOST}:{self.REDIS_PORT}/0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
