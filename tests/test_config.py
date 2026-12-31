"""Tests for application settings."""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_hub.core.config import get_settings


def test_app_env_is_required() -> None:
    with pytest.raises(ValidationError, match="app_env"):
        get_settings()


def test_defaults_are_used_for_optional_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")

    settings = get_settings()

    assert settings.app_name == "agent-hub"
    assert settings.log_level == "INFO"


def test_environment_variable_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "prod")

    assert get_settings().app_env == "prod"


def test_env_file_is_read(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "AGENT_HUB_APP_ENV=dev\nAGENT_HUB_LOG_LEVEL=DEBUG\n", encoding="utf-8"
    )

    settings = get_settings()

    assert settings.app_env == "dev"
    assert settings.log_level == "DEBUG"


def test_environment_variable_beats_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / ".env").write_text("AGENT_HUB_APP_ENV=dev\n", encoding="utf-8")
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "prod")

    assert get_settings().app_env == "prod"


def test_invalid_value_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "wrong")

    with pytest.raises(ValidationError):
        get_settings()


def test_cors_origins_default_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")

    assert get_settings().cors_origins == []


def test_cors_origins_are_read_as_json_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv(
        "AGENT_HUB_CORS_ORIGINS", '["https://a.example.com", "http://localhost:4173"]'
    )

    assert get_settings().cors_origins == ["https://a.example.com", "http://localhost:4173"]


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://a.example.com/",
        "https://a.example.com/path",
        "a.example.com",
        "https://*.example.com",
        "https://a.example.com:443",
        "https://A.example.com",
        "https://u:p@a.example.com",
        "https://",
        "https://a.example.com:99999",
    ],
)
def test_invalid_cors_origin_is_rejected(monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_CORS_ORIGINS", f'["{origin}"]')

    with pytest.raises(ValidationError, match="not an origin"):
        get_settings()


def test_rejected_cors_origin_suggests_the_browser_form(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_CORS_ORIGINS", '["https://A.example.com:443/"]')

    with pytest.raises(ValidationError, match=re.escape("use 'https://a.example.com'")):
        get_settings()


def test_cors_origin_with_non_default_port_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_CORS_ORIGINS", '["http://localhost:4173"]')

    assert get_settings().cors_origins == ["http://localhost:4173"]


def test_llm_settings_have_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")

    settings = get_settings()

    assert settings.gcp_project == "agent-hub-prod-518417"
    assert settings.llm_location == "eu"
    assert settings.llm_model.startswith("gemini-")


def test_global_llm_location_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_LLM_LOCATION", "global")

    with pytest.raises(ValidationError, match="llm_location"):
        get_settings()


def test_api_key_is_optional_and_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    key = "super-secret-value-" + "x" * 20
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", key)

    settings = get_settings()

    assert settings.api_key is not None
    assert settings.api_key.get_secret_value() == key
    assert key not in repr(settings)


def test_api_key_defaults_to_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")

    assert get_settings().api_key is None


@pytest.mark.parametrize(
    "key",
    ["", "too-short", "a" * 40 + "\n", "a" * 20 + " " + "a" * 20],
    ids=["empty", "short", "line-break", "space"],
)
def test_malformed_api_key_is_rejected_without_showing_it(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", key)

    with pytest.raises(ValidationError, match="api_key") as raised:
        get_settings()

    if key:
        assert key not in str(raised.value)


def test_generated_api_key_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", "Ab3_-" * 9)

    assert get_settings().api_key is not None


def test_guardrail_limits_have_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")

    settings = get_settings()

    assert settings.max_prompt_chars == 4000
    assert settings.max_output_tokens == 1024
    assert settings.rate_limit_per_minute == 20


@pytest.mark.parametrize(
    "name",
    [
        "AGENT_HUB_MAX_PROMPT_CHARS",
        "AGENT_HUB_MAX_OUTPUT_TOKENS",
        "AGENT_HUB_RATE_LIMIT_PER_MINUTE",
    ],
)
@pytest.mark.parametrize("value", ["0", "-1"])
def test_guardrail_limits_must_be_positive(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv(name, value)

    field = name.removeprefix("AGENT_HUB_").lower()
    with pytest.raises(ValidationError, match=field):
        get_settings()
