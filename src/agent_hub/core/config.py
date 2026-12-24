"""Application settings, loaded from environment variables and a `.env` file."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

type AppEnv = Literal["local", "dev", "prod"]


class Settings(BaseSettings):
    """Typed, validated application settings.

    Values come from `AGENT_HUB_`-prefixed environment variables first, then the `.env` file,
    then the defaults below. `app_env` is required; every other field falls back to its default.

    Attributes:
        app_name: Name of the application, used in logs and responses.
        app_env: Environment the application runs in.
        log_level: Minimum level of log messages to output.
    """

    model_config = SettingsConfigDict(
        env_prefix="AGENT_HUB_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "agent-hub"
    app_env: AppEnv
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


@lru_cache
def get_settings() -> Settings:
    """Return the application settings, created once and then cached.

    Returns:
        The shared `Settings` instance.

    Raises:
        pydantic.ValidationError: If a required setting is missing or a setting has an
            invalid value.
    """
    return Settings()  # pyright: ignore[reportCallIssue]  # app_env comes from the environment
