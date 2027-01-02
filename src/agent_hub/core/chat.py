"""The chat endpoints: one prompt in, one answer out, whole or streamed."""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, StringConstraints

from agent_hub.core.config import Settings, get_settings
from agent_hub.core.llm import (
    LlmClient,
    LlmConfigurationError,
    LlmError,
    LlmRequestError,
    LlmStreamEnd,
    LlmTextDelta,
    LlmUnavailableError,
)
from agent_hub.core.rate_limit import require_within_rate_limit

logger = logging.getLogger(__name__)

# Every route on this router needs the API key and counts against the rate limit
router = APIRouter(tags=["chat"], dependencies=[Depends(require_within_rate_limit)])


class ChatRequest(BaseModel):
    """Request body of `POST /chat` and `POST /chat/stream`.

    Attributes:
        prompt: The user's text, without leading or trailing whitespace. The upper limit
            is `max_prompt_chars` from the settings.
    """

    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChatUsage(BaseModel):
    """Tokens one answer used.

    Attributes:
        input_tokens: Tokens in the prompt.
        output_tokens: Tokens in the answer.
        thinking_tokens: Tokens the model spent reasoning, billed like output.
    """

    input_tokens: int
    output_tokens: int
    thinking_tokens: int


class ChatResponse(BaseModel):
    """Response body of `POST /chat`.

    Attributes:
        text: The answer. It is complete only when `finish_reason` is `STOP`; otherwise
            it can be partial (for example cut off at `MAX_TOKENS`) or empty. Check
            `finish_reason`, not whether the text is empty.
        finish_reason: Why the model stopped, for example `STOP` or `MAX_TOKENS`.
        usage: Tokens the answer used.
        model: The model version that answered.
    """

    text: str
    finish_reason: str
    usage: ChatUsage
    model: str


class ErrorResponse(BaseModel):
    """Body of every error these endpoints return themselves (all but 422).

    Also the data of the `error` event of `POST /chat/stream`.

    Attributes:
        detail: A message that is safe to show the user. The real reason is only logged.
    """

    detail: str


class StreamDelta(BaseModel):
    """Data of the `delta` event: the next piece of the answer.

    Attributes:
        text: The new text. Append it to the pieces before it.
    """

    text: str


class StreamDone(BaseModel):
    """Data of the `done` event: the stream ended normally.

    Whether the answer itself is complete is in `finish_reason`: `STOP` means the model
    finished, while `MAX_TOKENS` or `SAFETY` mean the text was cut off. A stream that
    ends with `error`, or with neither event, was interrupted.

    Attributes:
        finish_reason: Why the model stopped, for example `STOP` or `MAX_TOKENS`.
        usage: Tokens the answer used.
        model: The model version that answered.
    """

    finish_reason: str
    usage: ChatUsage
    model: str


# Errors listed in the OpenAPI schema, so generated clients know their shape. FastAPI
# adds 422 (an invalid body) on its own, with its own list-of-errors shape.
_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status.HTTP_400_BAD_REQUEST: {
        "model": ErrorResponse,
        "description": "The model couldn't process the prompt",
    },
    status.HTTP_401_UNAUTHORIZED: {
        "model": ErrorResponse,
        "description": "Missing or wrong API key",
    },
    status.HTTP_413_CONTENT_TOO_LARGE: {
        "model": ErrorResponse,
        "description": "The prompt is longer than `max_prompt_chars`",
    },
    status.HTTP_429_TOO_MANY_REQUESTS: {
        "model": ErrorResponse,
        "description": "Rate limit reached; see the `Retry-After` header",
    },
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": ErrorResponse,
        "description": "The server is set up wrong",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "The model is busy or unreachable; try again later",
    },
}

# The stream can only fail with a status before it starts. Model errors after that
# arrive as an `error` event inside the 200 response.
_STREAM_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    code: _ERROR_RESPONSES[code]
    for code in (
        status.HTTP_401_UNAUTHORIZED,
        status.HTTP_413_CONTENT_TOO_LARGE,
        status.HTTP_429_TOO_MANY_REQUESTS,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
}


@dataclass(frozen=True, slots=True)
class _PublicError:
    """What a caller may see about a model error, and how loudly to log it.

    Attributes:
        status_code: The HTTP status for `POST /chat`.
        detail: A message that is safe to show the user.
        log_level: The level for the log line with the real reason.
    """

    status_code: int
    detail: str
    log_level: int


def _public_error(exc: LlmError) -> _PublicError:
    """Return what the caller may see about `exc`. Both chat routes use it."""
    match exc:
        case LlmUnavailableError():
            return _PublicError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "The model is busy, try again later",
                logging.WARNING,
            )
        case LlmRequestError():
            return _PublicError(
                status.HTTP_400_BAD_REQUEST,
                "The model couldn't process this prompt",
                logging.WARNING,
            )
        case LlmConfigurationError():
            # Our setup is broken, not the request: the reason goes to the log only
            return _PublicError(
                status.HTTP_500_INTERNAL_SERVER_ERROR, "Server configuration error", logging.ERROR
            )
        case _:
            # A new LlmError subclass nobody mapped yet: treat it as temporary, but loudly
            return _PublicError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "The model is busy, try again later",
                logging.ERROR,
            )


async def get_llm_client(request: Request) -> LlmClient:
    """Return the LLM client that `create_app` stored on the app.

    Args:
        request: The current request, to reach the app.

    Returns:
        The app's shared LLM client.

    Raises:
        RuntimeError: If the app has no client, because it wasn't built by `create_app`.
    """
    client = getattr(request.app.state, "llm_client", None)
    if client is None:
        raise RuntimeError("app.state.llm_client is not set: build the app with create_app")
    return client


async def get_prompt(
    body: ChatRequest, settings: Annotated[Settings, Depends(get_settings)]
) -> str:
    """Return the checked prompt, or stop the request before any answer starts.

    A dependency, so it runs before the response begins. For the streaming route that
    matters: once a stream has started, its status is 200 and can't change.

    Args:
        body: The request, with the trimmed prompt.
        settings: The app settings, with the prompt limit.

    Returns:
        The prompt.

    Raises:
        HTTPException: 413 if the prompt is longer than `max_prompt_chars`.
    """
    if len(body.prompt) > settings.max_prompt_chars:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The prompt is longer than {settings.max_prompt_chars} characters",
        )
    return body.prompt


def _elapsed_ms(started: float) -> int:
    """Return the milliseconds since `started`, a `time.monotonic()` value."""
    return int((time.monotonic() - started) * 1000)


@router.post("/chat", responses=_ERROR_RESPONSES)
async def chat(
    prompt: Annotated[str, Depends(get_prompt)],
    llm: Annotated[LlmClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    """Send one prompt to the model and return its whole answer.

    Args:
        prompt: The checked prompt.
        llm: The LLM client.
        settings: The app settings, with the token limit.

    Returns:
        The answer, why the model stopped, token usage and the model version.

    Raises:
        HTTPException: 400 if the model rejected the prompt, 503 if the model is
            unavailable, 500 if the server is set up wrong.
    """
    started = time.monotonic()
    try:
        reply = await llm.generate(prompt, max_output_tokens=settings.max_output_tokens)
    except LlmError as exc:
        error = _public_error(exc)
        logger.log(error.log_level, "chat failed after %d ms: %s", _elapsed_ms(started), exc)
        raise HTTPException(status_code=error.status_code, detail=error.detail) from exc

    # Token usage, from which cost can be worked out (prices change, so it isn't logged).
    # Never log the prompt: it's the user's private text.
    logger.info(
        "chat model=%s finish=%s input_tokens=%d output_tokens=%d thinking_tokens=%d "
        "duration_ms=%d",
        reply.model,
        reply.finish_reason,
        reply.usage.input_tokens,
        reply.usage.output_tokens,
        reply.usage.thinking_tokens,
        _elapsed_ms(started),
    )

    return ChatResponse(
        text=reply.text,
        finish_reason=reply.finish_reason,
        usage=ChatUsage(
            input_tokens=reply.usage.input_tokens,
            output_tokens=reply.usage.output_tokens,
            thinking_tokens=reply.usage.thinking_tokens,
        ),
        model=reply.model,
    )


# Shown when something fails that we didn't plan for; the details go to the log only
_UNEXPECTED_ERROR_DETAIL = "Something went wrong, try again later"


@router.post("/chat/stream", response_class=EventSourceResponse, responses=_STREAM_ERROR_RESPONSES)
async def chat_stream(
    prompt: Annotated[str, Depends(get_prompt)],
    llm: Annotated[LlmClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncGenerator[ServerSentEvent]:
    """Stream the model's answer to one prompt as Server-Sent Events.

    Events: `delta` (`StreamDelta`) for each piece, then exactly one of `done`
    (`StreamDone`, the stream ended normally) or `error` (`ErrorResponse`). Whether the
    answer is complete is in `done.finish_reason`. A stream with neither was interrupted.
    A closed connection stops the model call.

    Args:
        prompt: The checked prompt.
        llm: The LLM client.
        settings: The app settings, with the token limit.

    Yields:
        The events, in order.
    """
    started = time.monotonic()
    # Every known way out sets this. "failed" only stays if something we didn't plan for
    # happened, so a bug is never counted as a user who left.
    outcome = "failed"
    sent_chars = 0
    end: LlmStreamEnd | None = None

    try:
        # aclosing: whatever happens, the model's stream is closed at once
        async with aclosing(
            llm.stream(prompt, max_output_tokens=settings.max_output_tokens)
        ) as events:
            async for event in events:
                match event:
                    case LlmTextDelta():
                        sent_chars += len(event.text)
                        yield ServerSentEvent(event="delta", data=StreamDelta(text=event.text))
                    case LlmStreamEnd():
                        end = event
                        yield ServerSentEvent(
                            event="done",
                            data=StreamDone(
                                finish_reason=event.finish_reason,
                                usage=ChatUsage(
                                    input_tokens=event.usage.input_tokens,
                                    output_tokens=event.usage.output_tokens,
                                    thinking_tokens=event.usage.thinking_tokens,
                                ),
                                model=event.model,
                            ),
                        )
        if end is None:
            # The protocol promises an LlmStreamEnd. Without one, the answer may be cut off,
            # so the client gets `error`, never silence, and the log can't say "complete".
            raise LlmUnavailableError("The model's stream ended without a final item")
        outcome = "complete"
    except LlmError as exc:
        # The status is already 200, so the failure becomes an event. The real reason
        # goes to the log only.
        outcome = "error"
        error = _public_error(exc)
        logger.log(error.log_level, "chat_stream failed after %d ms: %s", _elapsed_ms(started), exc)
        yield ServerSentEvent(event="error", data=ErrorResponse(detail=error.detail))
    except asyncio.CancelledError, GeneratorExit:
        # The client went away: CancelledError while we wait for the model, GeneratorExit
        # when the generator is closed at a `yield`. Record it, then let it continue:
        # catching a cancel is fine, swallowing it is not.
        outcome = "cancelled"
        raise
    except Exception:
        # A bug on our side. logger.exception writes the traceback to the log, and the
        # client gets a generic error event. Not re-raised: in FastAPI's SSE setup an
        # exception ends the stream at once, and the buffered error event would never
        # reach the browser.
        outcome = "failed"
        logger.exception("chat_stream crashed after %d ms", _elapsed_ms(started))
        yield ServerSentEvent(event="error", data=ErrorResponse(detail=_UNEXPECTED_ERROR_DETAIL))
    finally:
        # One line per request, however it ended. Never log the prompt. Never yield here:
        # after a disconnect, nobody is reading anymore.
        if end is not None:
            logger.info(
                "chat_stream outcome=%s model=%s finish=%s input_tokens=%d output_tokens=%d "
                "thinking_tokens=%d chars=%d duration_ms=%d",
                outcome,
                end.model,
                end.finish_reason,
                end.usage.input_tokens,
                end.usage.output_tokens,
                end.usage.thinking_tokens,
                sent_chars,
                _elapsed_ms(started),
            )
        else:
            # Gemini only reports usage at the end: the tokens were billed but are unknown
            logger.info(
                "chat_stream outcome=%s chars=%d duration_ms=%d usage=unknown",
                outcome,
                sent_chars,
                _elapsed_ms(started),
            )
