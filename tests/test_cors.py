"""Tests for CORS."""

import pytest
from fastapi.testclient import TestClient

from agent_hub.main import create_app

WEB_ORIGIN = "https://app.example.com"


def make_client(monkeypatch: pytest.MonkeyPatch, cors_origins: str | None) -> TestClient:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    if cors_origins is not None:
        monkeypatch.setenv("AGENT_HUB_CORS_ORIGINS", cors_origins)
    return TestClient(create_app())


def test_allowed_origin_gets_cors_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.get("/health", headers={"Origin": WEB_ORIGIN})

    assert response.headers["access-control-allow-origin"] == WEB_ORIGIN
    # No cookies are used, so the browser is never told to send or accept credentials
    assert "access-control-allow-credentials" not in response.headers


def test_preflight_from_allowed_origin_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.options(
        "/health", headers={"Origin": WEB_ORIGIN, "Access-Control-Request-Method": "GET"}
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB_ORIGIN


def test_other_origin_gets_no_cors_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.get("/health", headers={"Origin": "https://evil.example.com"})

    assert "access-control-allow-origin" not in response.headers


def test_no_cors_headers_without_configured_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, None)

    response = client.get("/health", headers={"Origin": WEB_ORIGIN})

    assert "access-control-allow-origin" not in response.headers


def test_preflight_for_json_post_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.options(
        "/health",
        headers={
            "Origin": WEB_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB_ORIGIN
    assert "POST" in response.headers["access-control-allow-methods"]


def test_preflight_with_the_api_key_header_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.options(
        "/chat",
        headers={
            "Origin": WEB_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization, content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == WEB_ORIGIN
    assert "authorization" in response.headers["access-control-allow-headers"].lower()


def test_the_browser_may_read_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, f'["{WEB_ORIGIN}"]')

    response = client.get("/health", headers={"Origin": WEB_ORIGIN})

    exposed = response.headers["access-control-expose-headers"].lower()
    assert "retry-after" in exposed
