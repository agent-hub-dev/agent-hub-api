"""The chat endpoint: one prompt in, one answer out."""

import logging
import time
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, StringConstraints

from agent_hub.core.config import Settings, get_settings
from agent_hub.core.llm import (
    LlmClient,
    LlmConfigurationError,
    LlmRequestError,
    LlmUnavailableError,
)
from agent_hub.core.rate_limit import require_within_rate_limit

logger = logging.getLogger(__name__)

# Every route on this router needs the API key and counts against the rate limit
router = APIRouter(tags=["chat"], dependencies=[Depends(require_within_rate_limit)])


class ChatRequest(BaseModel):
    """Request body of `POST /chat`.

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
    """Body of every error this endpoint returns itself (all but 422).

    Attributes:
        detail: A message that is safe to show the user. The real reason is only logged.
    """

    detail: str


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


def _elapsed_ms(started: float) -> int:
    """Return the milliseconds since `started`, a `time.monotonic()` value."""
    return int((time.monotonic() - started) * 1000)


@router.post("/chat", responses=_ERROR_RESPONSES)
async def chat(
    body: ChatRequest,
    llm: Annotated[LlmClient, Depends(get_llm_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    """Send one prompt to the model and return its answer.

    Args:
        body: The request, with the prompt.
        llm: The LLM client.
        settings: The app settings, with the prompt and token limits.

    Returns:
        The answer, why the model stopped, token usage and the model version.

    Raises:
        HTTPException: 413 if the prompt is too long, 400 if the model rejected it,
            503 if the model is unavailable, 500 if the server is set up wrong.
    """
    if len(body.prompt) > settings.max_prompt_chars:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"The prompt is longer than {settings.max_prompt_chars} characters",
        )

    started = time.monotonic()
    try:
        reply = await llm.generate(body.prompt, max_output_tokens=settings.max_output_tokens)
    except LlmUnavailableError as exc:
        logger.warning("Model unavailable after %d ms: %s", _elapsed_ms(started), exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The model is busy, try again later",
        ) from exc
    except LlmRequestError as exc:
        logger.warning("Model rejected the prompt after %d ms: %s", _elapsed_ms(started), exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The model couldn't process this prompt",
        ) from exc
    except LlmConfigurationError as exc:
        # Our setup is broken, not the request: the reason goes to the log only
        logger.error("LLM configuration error after %d ms: %s", _elapsed_ms(started), exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server configuration error",
        ) from exc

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
