"""Application settings, loaded from environment variables and a `.env` file."""

from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

type AppEnv = Literal["local", "dev", "prod"]

_DEFAULT_PORTS = {"http": 80, "https": 443}


def _browser_origin(value: str) -> str | None:
    """Return the origin a browser would send for `value`.

    Args:
        value: A configured origin, such as `https://app.example.com`.

    Returns:
        The origin as browsers send it: scheme, lowercase host, and the port only if it
        isn't the default one; no login, path or wildcard. None if `value` has no http(s)
        scheme, no host, a wildcard host or an invalid port.
    """
    parts = urlsplit(value)
    try:
        port = parts.port
    except ValueError:  # not a number, or outside 0-65535
        return None
    host = parts.hostname  # lowercase, without login or port
    if parts.scheme not in _DEFAULT_PORTS or not host or "*" in host:
        return None
    if ":" in host:  # IPv6 addresses keep their brackets in an origin
        host = f"[{host}]"
    if port is not None and port != _DEFAULT_PORTS[parts.scheme]:
        host = f"{host}:{port}"
    return f"{parts.scheme}://{host}"


class Settings(BaseSettings):
    """Typed, validated application settings.

    Values come from `AGENT_HUB_`-prefixed environment variables first, then the `.env` file,
    then the defaults below. `app_env` is required; every other field falls back to its default.

    Attributes:
        app_name: Name of the application, used in logs and responses.
        app_env: Environment the application runs in.
        log_level: Minimum level of log messages to output.
        cors_origins: Browser origins allowed to read API responses with credentials, such as
            `https://app.example.com`. Set as a JSON list, for example
            `AGENT_HUB_CORS_ORIGINS=["https://app.example.com"]`. Empty turns CORS off.
        gcp_project: Google Cloud project that runs and pays for the Gemini calls.
        llm_location: Vertex AI location for Gemini calls. Only `eu`, the EU multi-region
            endpoint, so requests stay in the EU; `global` would let Google pick any region.
        llm_model: Gemini model to call. A lite model by default: the cheapest family,
            good enough while learning. Change it with `AGENT_HUB_LLM_MODEL`.
        api_key: Key that callers must send as `Authorization: Bearer <key>` to use the
            LLM endpoints. From Secret Manager on Cloud Run, from `.env` locally. Without
            it, those endpoints refuse every request.
        max_prompt_chars: Longest prompt the LLM endpoints accept.
        max_output_tokens: Token limit for each answer, thinking included.
        rate_limit_per_minute: LLM requests one caller may make per minute.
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
    gcp_project: str = "agent-hub-prod-518417"
    llm_location: Literal["eu"] = "eu"
    llm_model: str = "gemini-3.5-flash-lite"
    api_key: SecretStr | None = None
    max_prompt_chars: int = 4000
    max_output_tokens: int = 1024
    rate_limit_per_minute: int = 20

    @field_validator("cors_origins")
    @classmethod
    def _check_cors_origins(cls, origins: list[str]) -> list[str]:
        """Accept only origins written exactly as browsers send them.

        The CORS middleware compares origins as plain text, so any other spelling (an
        uppercase host, the default port, a path, a wildcard) would silently never match.

        Args:
            origins: The configured origins.

        Returns:
            The origins, unchanged.

        Raises:
            ValueError: If an entry differs from the origin a browser would send.
        """
        for origin in origins:
            expected = _browser_origin(origin)
            if expected != origin:
                hint = f"; use {expected!r}" if expected else ""
                raise ValueError(f"{origin!r} is not an origin like https://app.example.com{hint}")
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
