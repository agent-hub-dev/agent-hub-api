"""Tests for the API key check."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from agent_hub.core.auth import require_api_key

API_KEY = "test-key-" + "x" * 30


def make_client(monkeypatch: pytest.MonkeyPatch, api_key: str | None = API_KEY) -> TestClient:
    """An app with one route protected by the API key check."""
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    if api_key is not None:
        monkeypatch.setenv("AGENT_HUB_API_KEY", api_key)

    app = FastAPI()

    @app.get("/protected", dependencies=[Depends(require_api_key)])
    async def protected() -> dict[str, str]:
        return {"status": "ok"}

    return TestClient(app)


def test_right_key_is_let_in(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch)

    response = client.get("/protected", headers={"Authorization": f"Bearer {API_KEY}"})

    assert response.status_code == 200


def test_missing_header_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch)

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "header",
    [
        b"Bearer wrong-key",
        f"Bearer {API_KEY}x".encode(),
        f"Basic {API_KEY}".encode(),
        "Bearer clé-avec-accent".encode(),
    ],
    ids=["wrong-key", "almost-right", "not-bearer", "non-ascii"],
)
def test_wrong_credentials_are_rejected(monkeypatch: pytest.MonkeyPatch, header: bytes) -> None:
    client = make_client(monkeypatch)

    response = client.get("/protected", headers={b"Authorization": header})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert API_KEY not in response.text


def test_missing_and_wrong_key_look_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch)

    missing = client.get("/protected")
    wrong = client.get("/protected", headers={"Authorization": "Bearer wrong-key"})

    assert missing.status_code == wrong.status_code == 401
    assert missing.headers["www-authenticate"] == wrong.headers["www-authenticate"]
    assert missing.json() == wrong.json()


@pytest.mark.parametrize(
    "headers",
    [{"Authorization": f"Bearer {API_KEY}"}, {}],
    ids=["with-key", "without-key"],
)
def test_no_key_configured_refuses_everyone(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, headers: dict[str, str]
) -> None:
    client = make_client(monkeypatch, api_key=None)

    response = client.get("/protected", headers=headers)

    assert response.status_code == 500
    assert response.json() == {"detail": "Server configuration error"}
    assert "AGENT_HUB_API_KEY is not set" in caplog.text
