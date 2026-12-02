"""Application settings, loaded from environment variables and backend/.env."""

import logging
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PaisaPilot API"
    environment: Literal["development", "test", "production"] = "development"

    database_url: str | None = None
    database_url_direct: str | None = None

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1, le=60 * 24 * 7)

    ai_provider_mode: Literal["mock", "openai", "disabled"] | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str = "gpt-4.1-mini"
    openai_timeout_seconds: float = Field(default=15.0, ge=1, le=60)

    cors_origins: str = "http://localhost:3000,http://localhost:5173"

    @field_validator("database_url", "database_url_direct", mode="before")
    @classmethod
    def _blank_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _check_secret(self) -> "Settings":
        if not self.jwt_secret_key:
            if self.environment == "production":
                raise ValueError("JWT_SECRET_KEY must be set in production")
            logger.warning("JWT_SECRET_KEY not set; using an ephemeral key (resets on restart)")
            self.jwt_secret_key = secrets.token_urlsafe(64)
        elif len(self.jwt_secret_key) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return self

    @property
    def effective_ai_provider_mode(self) -> Literal["mock", "openai", "disabled"]:
        if self.ai_provider_mode is not None:
            return self.ai_provider_mode
        return "disabled" if self.environment == "production" else "mock"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def migration_database_url(self) -> str | None:
        return self.database_url_direct or self.database_url


@lru_cache
def get_settings() -> Settings:
    return Settings()
