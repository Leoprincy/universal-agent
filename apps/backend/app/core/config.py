from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPOSITORY_ENV_FILE = Path(__file__).resolve().parents[4] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="UGA_",
        env_file=REPOSITORY_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Universal Autonomous Growth Agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    api_v1_prefix: str = "/api/v1"
    api_key: SecretStr | None = None
    workspace_owner: str = "default"
    credential_encryption_key: SecretStr | None = None
    approval_ttl_seconds: int = Field(default=86400, gt=0)

    @model_validator(mode="after")
    def _require_api_key_outside_development(self):
        """Production (and any future non-dev/test env) must configure an API key.

        `development` and `test` are exempt: they are local/non-serving
        environments where the dashboard and test-suite run unauthenticated.
        """
        if self.environment not in {"development", "test"} and not (
            self.api_key and self.api_key.get_secret_value()
        ):
            raise ValueError(
                "UGA_API_KEY must be configured when UGA_ENVIRONMENT is "
                f"'{self.environment}'. Refusing to start without "
                "authentication."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
