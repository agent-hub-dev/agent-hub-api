"""Shared test fixtures."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_hub.core.config import get_settings
from agent_hub.core.rate_limit import get_rate_limiter


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Give every test a clean environment, fresh settings and a fresh rate limiter."""
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("AGENT_HUB_"):
            monkeypatch.delenv(name)
    get_settings.cache_clear()
    get_rate_limiter.cache_clear()
    yield
    get_settings.cache_clear()
    get_rate_limiter.cache_clear()
