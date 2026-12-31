"""Tests for the app factory."""

import logging

import pytest

from agent_hub.main import create_app


def test_our_loggers_follow_the_log_level(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_LOG_LEVEL", "DEBUG")
    logger = logging.getLogger("agent_hub")
    original = logger.level

    try:
        create_app()

        # DEBUG, not the INFO default, proves the setting reached the logger
        assert logger.level == logging.DEBUG
    finally:
        # Logger levels are global: restore it so other tests aren't affected.
        # setLevel (not monkeypatch) also clears the logging module's level cache.
        logger.setLevel(original)
