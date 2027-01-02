"""Tests for the streaming chat endpoint, with fake LLM clients."""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

import pytest
from fastapi.sse import ServerSentEvent
from fastapi.testclient import TestClient

from agent_hub.core.chat import ErrorResponse, chat_stream
from agent_hub.core.config import Settings
from agent_hub.core.llm import (
    LlmClient,
    LlmConfigurationError,
    LlmReply,
    LlmRequestError,
    LlmStreamEnd,
    LlmStreamEvent,
    LlmTextDelta,
    LlmUnavailableError,
    TokenUsage,
)
from agent_hub.main import create_app

API_KEY = "test-key-" + "x" * 30
AUTH = {"Authorization": f"Bearer {API_KEY}"}

END = LlmStreamEnd(
    finish_reason="STOP",
    usage=TokenUsage(input_tokens=7, output_tokens=6, thinking_tokens=12),
    model="fake-model-001",
)


class ScriptedLlmClient:
    """Streams `items` in order (an Exception in the list is raised there).

    Records every call and whether the stream was closed.
    """

    def __init__(self, items: list[LlmStreamEvent | Exception]) -> None:
        self.items = items
        self.calls: list[tuple[str, int]] = []
        self.closed = False

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        raise AssertionError("the streaming route must not call generate")

    async def stream(
        self, prompt: str, *, max_output_tokens: int
    ) -> AsyncGenerator[LlmStreamEvent]:
        self.calls.append((prompt, max_output_tokens))
        try:
            for item in self.items:
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            self.closed = True


class HangingLlmClient:
    """Sends one piece, then waits forever for the next, like a model that's thinking."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()
        self.closed = False

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        raise AssertionError("the streaming route must not call generate")

    async def stream(
        self, prompt: str, *, max_output_tokens: int
    ) -> AsyncGenerator[LlmStreamEvent]:
        try:
            yield LlmTextDelta("An ")
            self.waiting.set()
            await asyncio.Event().wait()  # Never set
            yield LlmTextDelta("never sent")
        finally:
            self.closed = True


def make_client(monkeypatch: pytest.MonkeyPatch, llm: LlmClient) -> TestClient:
    """Build the app with test settings and the given LLM client instead of Gemini."""
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", API_KEY)
    monkeypatch.setenv("AGENT_HUB_MAX_PROMPT_CHARS", "50")
    monkeypatch.setenv("AGENT_HUB_MAX_OUTPUT_TOKENS", "256")
    app = create_app()
    app.state.llm_client = llm
    return TestClient(app)


def parse_sse(body: str) -> list[tuple[str, Any]]:
    """Return the (event name, JSON data) pairs of an SSE body. Ping comments are skipped."""
    events: list[tuple[str, Any]] = []
    for block in body.split("\n\n"):
        lines = [line for line in block.splitlines() if line and not line.startswith(":")]
        if not lines:
            continue
        name = next((line[7:] for line in lines if line.startswith("event: ")), "message")
        data = "\n".join(line[6:] for line in lines if line.startswith("data: "))
        events.append((name, json.loads(data)))
    return events


def test_streams_pieces_then_done(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlmClient([LlmTextDelta("An "), LlmTextDelta("agent."), END])
    client = make_client(monkeypatch, llm)

    response = client.post("/chat/stream", json={"prompt": "What is an agent?"}, headers=AUTH)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert parse_sse(response.text) == [
        ("delta", {"text": "An "}),
        ("delta", {"text": "agent."}),
        (
            "done",
            {
                "finish_reason": "STOP",
                "usage": {"input_tokens": 7, "output_tokens": 6, "thinking_tokens": 12},
                "model": "fake-model-001",
            },
        ),
    ]
    assert llm.closed


def test_sends_the_trimmed_prompt_and_the_token_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlmClient([END])
    client = make_client(monkeypatch, llm)

    client.post("/chat/stream", json={"prompt": "  What is an agent?  "}, headers=AUTH)

    assert llm.calls == [("What is an agent?", 256)]


def test_needs_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlmClient([END])
    client = make_client(monkeypatch, llm)

    response = client.post("/chat/stream", json={"prompt": "Hi"})

    assert response.status_code == 401
    assert llm.calls == []


def test_rejects_a_too_long_prompt_before_the_stream_starts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    llm = ScriptedLlmClient([END])
    client = make_client(monkeypatch, llm)

    response = client.post("/chat/stream", json={"prompt": "x" * 51}, headers=AUTH)

    # A real status, not an event: the length check runs before the response starts
    assert response.status_code == 413
    assert response.json() == {"detail": "The prompt is longer than 50 characters"}
    assert llm.calls == []


def test_rejects_an_empty_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    llm = ScriptedLlmClient([END])
    client = make_client(monkeypatch, llm)

    response = client.post("/chat/stream", json={"prompt": "   "}, headers=AUTH)

    assert response.status_code == 422
    assert llm.calls == []


@pytest.mark.parametrize(
    ("error", "detail"),
    [
        (LlmUnavailableError("busy"), "The model is busy, try again later"),
        (LlmRequestError("blocked: SAFETY"), "The model couldn't process this prompt"),
        (LlmConfigurationError("403 billing"), "Server configuration error"),
    ],
    ids=["unavailable", "rejected", "misconfigured"],
)
def test_model_error_after_some_text_becomes_an_error_event(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    detail: str,
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    llm = ScriptedLlmClient([LlmTextDelta("An "), error])
    client = make_client(monkeypatch, llm)

    response = client.post("/chat/stream", json={"prompt": "Secret plans"}, headers=AUTH)

    # The stream had already started, so the status stays 200
    assert response.status_code == 200
    assert parse_sse(response.text) == [("delta", {"text": "An "}), ("error", {"detail": detail})]
    assert str(error) in caplog.text  # the real reason is only in the log
    assert "outcome=error" in caplog.text
    assert "Secret plans" not in caplog.text
    assert llm.closed


def test_logs_usage_of_a_complete_answer_but_never_the_prompt(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    client = make_client(monkeypatch, ScriptedLlmClient([LlmTextDelta("Hi"), END]))

    client.post("/chat/stream", json={"prompt": "My bank password is"}, headers=AUTH)

    assert "outcome=complete" in caplog.text
    assert "fake-model-001" in caplog.text
    assert "input_tokens=7" in caplog.text
    assert "output_tokens=6" in caplog.text
    assert "thinking_tokens=12" in caplog.text
    assert "My bank password is" not in caplog.text


@pytest.mark.anyio
async def test_a_disconnect_stops_the_model_call_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    llm = HangingLlmClient()
    settings = Settings(app_env="local", max_output_tokens=256)

    # Called directly: FastAPI cancels the route's generator the same way when the
    # browser closes the connection while the model is still working.
    async def read_the_stream() -> None:
        async for _ in chat_stream(prompt="Secret plans", llm=llm, settings=settings):
            pass

    task = asyncio.create_task(read_the_stream())
    # The route has sent "An " and now waits for the next piece. The timeout keeps a broken
    # route from hanging the test run: if the route fails early, this fails after 5 seconds.
    async with asyncio.timeout(5):
        await llm.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert llm.closed  # the model call was closed at once, not left to the garbage collector
    assert "outcome=cancelled" in caplog.text
    assert "usage=unknown" in caplog.text
    assert "Secret plans" not in caplog.text


def test_a_model_error_before_any_text_is_an_error_event(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    client = make_client(monkeypatch, ScriptedLlmClient([LlmUnavailableError("busy")]))

    response = client.post("/chat/stream", json={"prompt": "Hi"}, headers=AUTH)

    assert response.status_code == 200
    assert parse_sse(response.text) == [("error", {"detail": "The model is busy, try again later"})]
    assert "outcome=error" in caplog.text


def test_a_stream_without_an_end_is_an_error_not_complete(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    client = make_client(monkeypatch, ScriptedLlmClient([LlmTextDelta("Hi")]))

    response = client.post("/chat/stream", json={"prompt": "Hi"}, headers=AUTH)

    # No LlmStreamEnd: the client gets `error`, never a silent end
    assert parse_sse(response.text) == [
        ("delta", {"text": "Hi"}),
        ("error", {"detail": "The model is busy, try again later"}),
    ]
    assert "outcome=error" in caplog.text
    assert "outcome=complete" not in caplog.text


@pytest.mark.anyio
async def test_an_unexpected_error_sends_a_generic_event_and_is_logged_as_failed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="agent_hub.core.chat")
    llm = ScriptedLlmClient([LlmTextDelta("An "), ValueError("bug in our code")])
    settings = Settings(app_env="local", max_output_tokens=256)
    events: list[ServerSentEvent] = []

    with pytest.raises(ValueError, match="bug in our code"):
        async for event in chat_stream(prompt="Secret plans", llm=llm, settings=settings):
            events.append(event)

    assert [event.event for event in events] == ["delta", "error"]
    assert events[-1].data == ErrorResponse(detail="Something went wrong, try again later")
    assert "outcome=failed" in caplog.text  # our bug, not a user who left
    assert "outcome=cancelled" not in caplog.text
    assert "Secret plans" not in caplog.text
    assert llm.closed


def test_openapi_lists_the_stream_error_responses(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, ScriptedLlmClient([END]))

    operation = client.get("/openapi.json").json()["paths"]["/chat/stream"]["post"]

    # Only errors that can happen before the stream starts; later ones are events
    assert set(operation["responses"]) == {"200", "401", "413", "422", "429", "500"}
