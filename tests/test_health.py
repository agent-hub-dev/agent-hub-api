"""Tests for the health endpoint."""

import pytest
from fastapi.testclient import TestClient

from agent_hub.core.config import Settings, get_settings
from agent_hub.core.version import APP_VERSION
from agent_hub.main import create_app


def test_health_reports_ok_version_and_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(app_env="dev")
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": APP_VERSION, "env": "dev"}
