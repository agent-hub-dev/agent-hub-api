import logging
import time
from typing import Annotated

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
        text: The answer. Empty when the model was cut off (`MAX_TOKENS`) or blocked.
        finish_reason: Why the model stopped, for example `STOP` or `MAX_TOKENS`.
        usage: Tokens the answer used.
        model: The model version that answered.
    """

    text: str
    finish_reason: str
    usage: ChatUsage
    model: str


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


@router.post("/chat")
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
        HTTPException: 422 if the prompt is too long or the model rejected it, 503 if
            the model is unavailable, 500 if the server is set up wrong.
    """
    if len(body.prompt) > settings.max_prompt_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"The prompt is longer than {settings.max_prompt_chars} characters",
        )

    started = time.monotonic()
    try:
        reply = await llm.generate(body.prompt, max_output_tokens=settings.max_output_tokens)
    except LlmUnavailableError as exc:
        logger.warning("Model unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The model is busy, try again later",
        ) from exc
    except LlmRequestError as exc:
        logger.warning("Model rejected the prompt: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The model couldn't process this prompt",
        ) from exc
    except LlmConfigurationError as exc:
        # Our setup is broken, not the request: the reason goes to the log only
        logger.error("LLM configuration error: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server configuration error",
        ) from exc

    # Usage for cost tracking. Never log the prompt: it's the user's private text.
    logger.info(
        "chat model=%s finish=%s input_tokens=%d output_tokens=%d thinking_tokens=%d "
        "duration_ms=%d",
        reply.model,
        reply.finish_reason,
        reply.usage.input_tokens,
        reply.usage.output_tokens,
        reply.usage.thinking_tokens,
        (time.monotonic() - started) * 1000,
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
