"""Tests for the Gemini client, without network calls."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from google import genai
from google.auth import exceptions as auth_errors
from google.auth.credentials import AnonymousCredentials
from google.genai import errors, types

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
from agent_hub.llm.gemini import GeminiClient


def make_response(
    *,
    text: str = "Hello",
    finish_reason: types.FinishReason | None = types.FinishReason.STOP,
    thoughts: int | None = 20,
    candidates: bool = True,
    usage: bool = True,
    block_reason: types.BlockedReason | None = None,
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
        )
        if usage
        else None,
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=block_reason)
        if block_reason
        else None,
        model_version="gemini-test-001",
    )


def make_sdk() -> genai.Client:
    return genai.Client(
        vertexai=True, project="test", location="eu", credentials=AnonymousCredentials()
    )


def make_client(
    monkeypatch: pytest.MonkeyPatch, response: types.GenerateContentResponse
) -> tuple[GeminiClient, dict[str, Any]]:
    """A GeminiClient whose SDK call returns `response` and records its arguments."""
    sdk = make_sdk()
    calls: dict[str, Any] = {}

    async def fake_generate_content(**kwargs: Any) -> types.GenerateContentResponse:
        calls.update(kwargs)
        return response

    monkeypatch.setattr(sdk.aio.models, "generate_content", fake_generate_content)
    return GeminiClient(sdk, model="gemini-test"), calls


def make_failing_client(monkeypatch: pytest.MonkeyPatch, error: Exception) -> GeminiClient:
    """A GeminiClient whose SDK call raises `error`."""
    sdk = make_sdk()

    async def fake_generate_content(**kwargs: Any) -> types.GenerateContentResponse:
        raise error

    monkeypatch.setattr(sdk.aio.models, "generate_content", fake_generate_content)
    return GeminiClient(sdk, model="gemini-test")


def api_error_body(code: int, status: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": "test error", "status": status}}


def test_gemini_client_matches_the_llm_protocol() -> None:
    client: LlmClient = GeminiClient(make_sdk(), model="gemini-test")

    assert client is not None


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
async def test_missing_usage_block_becomes_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(usage=False))

    reply = await client.generate("Hi", max_output_tokens=100)

    assert reply.usage == TokenUsage(input_tokens=0, output_tokens=0, thinking_tokens=0)


@pytest.mark.anyio
async def test_missing_finish_reason_is_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(finish_reason=None))

    reply = await client.generate("Hi", max_output_tokens=100)

    assert reply.finish_reason == "UNKNOWN"


@pytest.mark.anyio
async def test_cut_off_answer_reports_max_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_client(monkeypatch, make_response(finish_reason=types.FinishReason.MAX_TOKENS))

    reply = await client.generate("Hi", max_output_tokens=1)

    assert reply.finish_reason == "MAX_TOKENS"


@pytest.mark.anyio
async def test_blocked_prompt_raises_request_error_with_reason(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = make_client(
        monkeypatch, make_response(candidates=False, block_reason=types.BlockedReason.SAFETY)
    )

    with pytest.raises(LlmRequestError, match="SAFETY"):
        await client.generate("Hi", max_output_tokens=100)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        errors.ClientError(429, api_error_body(429, "RESOURCE_EXHAUSTED")),
        errors.ServerError(503, api_error_body(503, "UNAVAILABLE")),
        httpx2.ConnectError("no connection"),
        httpx2.ReadTimeout("too slow"),
    ],
    ids=["rate-limit", "server-error", "no-connection", "timeout"],
)
async def test_temporary_failures_raise_unavailable_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    client = make_failing_client(monkeypatch, error)

    with pytest.raises(LlmUnavailableError) as raised:
        await client.generate("Hi", max_output_tokens=100)

    assert raised.value.__cause__ is error


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [errors.ClientError(400, api_error_body(400, "INVALID_ARGUMENT"))],
    ids=["bad-request"],
)
async def test_permanent_failures_raise_request_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    client = make_failing_client(monkeypatch, error)

    with pytest.raises(LlmRequestError) as raised:
        await client.generate("Hi", max_output_tokens=100)

    assert raised.value.__cause__ is error


@pytest.mark.anyio
@pytest.mark.parametrize(
    "error",
    [
        errors.ClientError(401, api_error_body(401, "UNAUTHENTICATED")),
        errors.ClientError(403, api_error_body(403, "PERMISSION_DENIED")),
        auth_errors.RefreshError("token expired"),
        auth_errors.DefaultCredentialsError("no credentials"),
    ],
    ids=["unauthenticated", "forbidden", "expired-login", "no-credentials"],
)
async def test_setup_failures_raise_configuration_error(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    client = make_failing_client(monkeypatch, error)

    with pytest.raises(LlmConfigurationError) as raised:
        await client.generate("Hi", max_output_tokens=100)

    assert raised.value.__cause__ is error


@pytest.mark.anyio
async def test_slow_call_hits_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = make_sdk()

    async def slow_generate_content(**kwargs: Any) -> types.GenerateContentResponse:
        await asyncio.sleep(10)
        raise AssertionError("the deadline should have stopped this call")

    monkeypatch.setattr(sdk.aio.models, "generate_content", slow_generate_content)
    client = GeminiClient(sdk, model="gemini-test", deadline_seconds=0.05)

    with pytest.raises(LlmUnavailableError, match="didn't answer"):
        await client.generate("Hi", max_output_tokens=100)


@pytest.mark.anyio
async def test_transport_error_message_names_the_error(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_failing_client(monkeypatch, httpx2.ReadTimeout(""))

    with pytest.raises(LlmUnavailableError, match="ReadTimeout"):
        await client.generate("Hi", max_output_tokens=100)


# --- stream ---


def make_chunk(
    text: str = "",
    *,
    finish_reason: types.FinishReason | None = None,
    usage: bool = False,
    block_reason: types.BlockedReason | None = None,
) -> types.GenerateContentResponse:
    """One streamed chunk. Gemini sends the finish reason and usage on the last one."""
    return types.GenerateContentResponse(
        candidates=None
        if block_reason
        else [
            types.Candidate(
                content=types.Content(role="model", parts=[types.Part(text=text)]),
                finish_reason=finish_reason,
            )
        ],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=11, candidates_token_count=5, thoughts_token_count=20
        )
        if usage
        else None,
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=block_reason)
        if block_reason
        else None,
        model_version="gemini-test-001",
    )


LAST_CHUNK = make_chunk(finish_reason=types.FinishReason.STOP, usage=True)


def make_streaming_client(
    monkeypatch: pytest.MonkeyPatch, items: list[types.GenerateContentResponse | Exception]
) -> tuple[GeminiClient, dict[str, Any]]:
    """A GeminiClient whose SDK stream yields `items` in order (an Exception is raised).

    Like the real SDK, opening the stream sends nothing: errors come from reading it.
    """
    sdk = make_sdk()
    calls: dict[str, Any] = {}

    async def chunks() -> AsyncIterator[types.GenerateContentResponse]:
        for item in items:
            if isinstance(item, Exception):
                raise item
            yield item

    async def fake_generate_content_stream(
        **kwargs: Any,
    ) -> AsyncIterator[types.GenerateContentResponse]:
        calls.update(kwargs)
        return chunks()

    monkeypatch.setattr(sdk.aio.models, "generate_content_stream", fake_generate_content_stream)
    return GeminiClient(sdk, model="gemini-test"), calls


async def collect(client: GeminiClient) -> list[LlmStreamEvent]:
    return [event async for event in client.stream("Hi", max_output_tokens=100)]


@pytest.mark.anyio
async def test_stream_yields_text_pieces_then_the_end(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_streaming_client(
        monkeypatch, [make_chunk("An "), make_chunk("agent."), LAST_CHUNK]
    )

    events = await collect(client)

    assert events == [
        LlmTextDelta("An "),
        LlmTextDelta("agent."),
        LlmStreamEnd(
            finish_reason="STOP",
            usage=TokenUsage(input_tokens=11, output_tokens=5, thinking_tokens=20),
            model="gemini-test-001",
        ),
    ]


@pytest.mark.anyio
async def test_stream_sends_model_prompt_token_limit_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, calls = make_streaming_client(monkeypatch, [LAST_CHUNK])

    events = [e async for e in client.stream("What is an agent?", max_output_tokens=256)]

    assert len(events) == 1
    assert calls["model"] == "gemini-test"
    assert calls["contents"] == "What is an agent?"
    assert calls["config"].max_output_tokens == 256
    # The SDK's own timeout matches the per-chunk deadline (45 s, in milliseconds)
    assert calls["config"].http_options.timeout == 45_000


@pytest.mark.anyio
async def test_stream_without_usage_reports_zero_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_streaming_client(
        monkeypatch, [make_chunk("Hi", finish_reason=types.FinishReason.STOP)]
    )

    events = await collect(client)

    assert events == [
        LlmTextDelta("Hi"),
        LlmStreamEnd(
            finish_reason="STOP",
            usage=TokenUsage(input_tokens=0, output_tokens=0, thinking_tokens=0),
            model="gemini-test-001",
        ),
    ]


@pytest.mark.anyio
async def test_stream_without_finish_reason_is_not_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = make_streaming_client(monkeypatch, [make_chunk("Hi")])
    events: list[LlmStreamEvent] = []

    with pytest.raises(LlmUnavailableError, match="finish reason"):
        async for event in client.stream("Hi", max_output_tokens=100):
            events.append(event)

    # The text arrived, but no LlmStreamEnd: it may have been cut off
    assert events == [LlmTextDelta("Hi")]


@pytest.mark.anyio
async def test_empty_stream_is_not_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = make_streaming_client(monkeypatch, [])

    with pytest.raises(LlmUnavailableError, match="finish reason"):
        await collect(client)


@pytest.mark.anyio
async def test_stream_blocked_prompt_raises_request_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _ = make_streaming_client(
        monkeypatch, [make_chunk(block_reason=types.BlockedReason.SAFETY)]
    )

    with pytest.raises(LlmRequestError, match="SAFETY"):
        await collect(client)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (errors.ClientError(429, api_error_body(429, "RESOURCE_EXHAUSTED")), LlmUnavailableError),
        (errors.ClientError(400, api_error_body(400, "INVALID_ARGUMENT")), LlmRequestError),
        (errors.ClientError(403, api_error_body(403, "PERMISSION_DENIED")), LlmConfigurationError),
    ],
    ids=["rate-limit", "bad-request", "forbidden"],
)
async def test_stream_maps_errors_before_the_first_piece(
    monkeypatch: pytest.MonkeyPatch, error: Exception, expected: type[Exception]
) -> None:
    client, _ = make_streaming_client(monkeypatch, [error])

    with pytest.raises(expected) as raised:
        await collect(client)

    assert raised.value.__cause__ is error


@pytest.mark.anyio
async def test_stream_error_after_some_text_keeps_the_pieces(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = errors.ServerError(503, api_error_body(503, "UNAVAILABLE"))
    client, _ = make_streaming_client(monkeypatch, [make_chunk("An "), error])
    events: list[LlmStreamEvent] = []

    with pytest.raises(LlmUnavailableError) as raised:
        async for event in client.stream("Hi", max_output_tokens=100):
            events.append(event)

    # The piece before the failure arrived, but no LlmStreamEnd: the answer is incomplete
    assert events == [LlmTextDelta("An ")]
    assert raised.value.__cause__ is error


@pytest.mark.anyio
async def test_stalled_stream_hits_the_deadline(monkeypatch: pytest.MonkeyPatch) -> None:
    sdk = make_sdk()

    async def stalling_chunks() -> AsyncIterator[types.GenerateContentResponse]:
        yield make_chunk("An ")
        await asyncio.sleep(10)
        raise AssertionError("the deadline should have stopped this stream")

    async def fake_generate_content_stream(
        **kwargs: Any,
    ) -> AsyncIterator[types.GenerateContentResponse]:
        return stalling_chunks()

    monkeypatch.setattr(sdk.aio.models, "generate_content_stream", fake_generate_content_stream)
    client = GeminiClient(sdk, model="gemini-test", deadline_seconds=0.05)
    events: list[LlmStreamEvent] = []

    with pytest.raises(LlmUnavailableError, match="stopped sending"):
        async for event in client.stream("Hi", max_output_tokens=100):
            events.append(event)

    assert events == [LlmTextDelta("An ")]


@pytest.mark.anyio
async def test_stream_that_never_starts_hits_the_deadline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sdk = make_sdk()

    async def silent_chunks() -> AsyncIterator[types.GenerateContentResponse]:
        await asyncio.sleep(10)
        yield make_chunk("too late")

    async def fake_generate_content_stream(
        **kwargs: Any,
    ) -> AsyncIterator[types.GenerateContentResponse]:
        return silent_chunks()

    monkeypatch.setattr(sdk.aio.models, "generate_content_stream", fake_generate_content_stream)
    client = GeminiClient(sdk, model="gemini-test", deadline_seconds=0.05)

    with pytest.raises(LlmUnavailableError, match="didn't answer"):
        await collect(client)
