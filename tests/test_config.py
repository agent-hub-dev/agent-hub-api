"""Tests for application settings."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from agent_hub.core.config import get_settings


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Give every test a clean environment and a fresh settings cache."""
    monkeypatch.chdir(tmp_path)
    for name in ("AGENT_HUB_APP_NAME", "AGENT_HUB_APP_ENV", "AGENT_HUB_LOG_LEVEL"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_defaults_are_used_when_nothing_is_set() -> None:
    settings = get_settings()

    assert settings.app_name == "agent-hub"
    assert settings.app_env == "local"
    assert settings.log_level == "INFO"


def test_environment_variable_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "prod")

    assert get_settings().app_env == "prod"


def test_env_file_is_read(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("AGENT_HUB_LOG_LEVEL=DEBUG\n", encoding="utf-8")

    assert get_settings().log_level == "DEBUG"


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
