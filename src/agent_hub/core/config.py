"""Application settings, loaded from environment variables and a `.env` file."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import field_validator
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
        cors_origins: Browser origins allowed to call the API with credentials, such as
            `https://app.example.com`. Set as a JSON list, for example
            `AGENT_HUB_CORS_ORIGINS=["https://app.example.com"]`. Empty turns CORS off.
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
    cors_origins: list[str] = []

    @field_validator("cors_origins")
    @classmethod
    def _check_cors_origins(cls, origins: list[str]) -> list[str]:
        """Accept only exact origins: a scheme and a host, nothing else.

        Browsers send the origin without a path or trailing slash, and a wildcard can't be
        combined with credentials, so anything else would silently never match.

        Args:
            origins: The configured origins.

        Returns:
            The origins, unchanged.

        Raises:
            ValueError: If an entry is not an exact `http(s)://host[:port]` origin.
        """
        for origin in origins:
            parts = urlsplit(origin)
            if (
                parts.scheme not in ("http", "https")
                or origin != f"{parts.scheme}://{parts.netloc}"
            ):
                raise ValueError(
                    f"{origin!r} is not an origin like https://app.example.com "
                    "(no path, no trailing slash, no wildcard)"
                )
        return origins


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
