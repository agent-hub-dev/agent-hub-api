"""Tests for the chat endpoint, with a fake LLM client."""

import logging

import pytest
from fastapi.testclient import TestClient

from agent_hub.core.llm import (
    LlmClient,
    LlmConfigurationError,
    LlmReply,
    LlmRequestError,
    LlmUnavailableError,
    TokenUsage,
)
from agent_hub.main import create_app

API_KEY = "test-key-" + "x" * 30
AUTH = {"Authorization": f"Bearer {API_KEY}"}


class FakeLlmClient:
    """Returns a fixed reply, or raises a given error, and records every call."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, int]] = []

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        self.calls.append((prompt, max_output_tokens))
        if self.error is not None:
            raise self.error
        return LlmReply(
            text="An agent acts on your behalf.",
            finish_reason="STOP",
            usage=TokenUsage(input_tokens=7, output_tokens=6, thinking_tokens=12),
            model="fake-model-001",
        )


def make_client(monkeypatch: pytest.MonkeyPatch, llm: FakeLlmClient) -> TestClient:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", API_KEY)
    monkeypatch.setenv("AGENT_HUB_MAX_PROMPT_CHARS", "50")
    monkeypatch.setenv("AGENT_HUB_MAX_OUTPUT_TOKENS", "256")
    app = create_app()
    app.state.llm_client = llm
    return TestClient(app)


def test_fake_matches_the_llm_protocol() -> None:
    client: LlmClient = FakeLlmClient()

    assert client is not None


def test_answers_with_text_usage_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, FakeLlmClient())

    response = client.post("/chat", json={"prompt": "What is an agent?"}, headers=AUTH)

    assert response.status_code == 200
    assert response.json() == {
        "text": "An agent acts on your behalf.",
        "finish_reason": "STOP",
        "usage": {"input_tokens": 7, "output_tokens": 6, "thinking_tokens": 12},
        "model": "fake-model-001",
    }


def test_sends_the_trimmed_prompt_and_the_token_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLlmClient()
    client = make_client(monkeypatch, llm)

    client.post("/chat", json={"prompt": "  What is an agent?  "}, headers=AUTH)

    assert llm.calls == [("What is an agent?", 256)]


def test_needs_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLlmClient()
    client = make_client(monkeypatch, llm)

    response = client.post("/chat", json={"prompt": "Hi"})

    assert response.status_code == 401
    assert llm.calls == []


@pytest.mark.parametrize("prompt", ["", "   ", "x" * 51], ids=["empty", "blank", "too-long"])
def test_rejects_bad_prompts_without_calling_the_model(
    monkeypatch: pytest.MonkeyPatch, prompt: str
) -> None:
    llm = FakeLlmClient()
    client = make_client(monkeypatch, llm)

    response = client.post("/chat", json={"prompt": prompt}, headers=AUTH)

    assert response.status_code == 422
    assert llm.calls == []


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (LlmUnavailableError("busy"), 503, "The model is busy, try again later"),
        (LlmRequestError("blocked: SAFETY"), 422, "The model couldn't process this prompt"),
        (LlmConfigurationError("403 billing"), 500, "Server configuration error"),
    ],
    ids=["unavailable", "rejected", "misconfigured"],
)
def test_maps_llm_errors_to_http_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    status: int,
    detail: str,
) -> None:
    client = make_client(monkeypatch, FakeLlmClient(error=error))

    response = client.post("/chat", json={"prompt": "Secret plans"}, headers=AUTH)

    assert response.status_code == status
    assert response.json() == {"detail": detail}
    assert str(error) in caplog.text
    assert "Secret plans" not in caplog.text


def test_logs_usage_but_never_the_prompt(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    client = make_client(monkeypatch, FakeLlmClient())

    client.post("/chat", json={"prompt": "My bank password is"}, headers=AUTH)

    assert "fake-model-001" in caplog.text
    assert "input_tokens=7" in caplog.text
    assert "output_tokens=6" in caplog.text
    assert "thinking_tokens=12" in caplog.text
    assert "My bank password is" not in caplog.text
