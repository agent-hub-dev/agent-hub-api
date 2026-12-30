"""Tests for the Gemini client, without network calls."""

from typing import Any

import pytest
from google import genai
from google.auth.credentials import AnonymousCredentials
from google.genai import types

from agent_hub.core.llm import LlmError, LlmReply, TokenUsage
from agent_hub.llm.gemini import GeminiClient


def make_response(
    *,
    text: str = "Hello",
    finish_reason: types.FinishReason = types.FinishReason.STOP,
    thoughts: int | None = 20,
    candidates: bool = True,
) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text=text)]),
                finish_reason=finish_reason,
            )
        ]
        if candidates
        else [],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=11, candidates_token_count=5, thoughts_token_count=thoughts
        ),
        model_version="gemini-test-001",
    )


def make_client(
    monkeypatch: pytest.MonkeyPatch, response: types.GenerateContentResponse
) -> tuple[GeminiClient, dict[str, Any]]:
    """A GeminiClient whose SDK call returns `response` and records its arguments."""
    sdk = genai.Client(
        vertexai=True, project="test", location="eu", credentials=AnonymousCredentials()
    )
    calls: dict[str, Any] = {}

    async def fake_generate_content(**kwargs: Any) -> types.GenerateContentResponse:
        calls.update(kwargs)
        return response

    monkeypatch.setattr(sdk.aio.models, "generate_content", fake_generate_content)
    return GeminiClient(sdk, model="gemini-test"), calls


@pytest.mark.anyio
async def test_reply_has_text_finish_reason_usage_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = make_client(monkeypatch, make_response())

    reply = await client.generate("Hi", max_output_tokens=100)

    assert reply == LlmReply(
        text="Hello",
        finish_reason="STOP",
        usage=TokenUsage(input_tokens=11, output_tokens=5, thinking_tokens=20),
        model="gemini-test-001",
    )


@pytest.mark.anyio
async def test_sends_model_prompt_and_token_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    client, calls = make_client(monkeypatch, make_response())

    await client.generate("What is an agent?", max_output_tokens=256)

    assert calls["model"] == "gemini-test"
    assert calls["contents"] == "What is an agent?"
    assert calls["config"].max_output_tokens == 256


@pytest.mark.anyio
async def test_missing_token_counts_become_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(thoughts=None))

    reply = await client.generate("Hi", max_output_tokens=100)

    assert reply.usage.thinking_tokens == 0


@pytest.mark.anyio
async def test_cut_off_answer_reports_max_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(finish_reason=types.FinishReason.MAX_TOKENS))

    reply = await client.generate("Hi", max_output_tokens=1)

    assert reply.finish_reason == "MAX_TOKENS"


@pytest.mark.anyio
async def test_no_candidates_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(candidates=False))

    with pytest.raises(LlmError):
        await client.generate("Hi", max_output_tokens=100)
