"""Gemini on Vertex AI, behind the `LlmClient` protocol from `agent_hub.core.llm`."""

import asyncio
from collections.abc import AsyncIterator, Generator
from contextlib import contextmanager
from typing import Self

import httpx2
from google import genai
from google.auth import exceptions as auth_errors
from google.genai import errors, types

from agent_hub.core.config import Settings
from agent_hub.core.llm import (
    LlmConfigurationError,
    LlmReply,
    LlmRequestError,
    LlmStreamEnd,
    LlmStreamEvent,
    LlmTextDelta,
    LlmUnavailableError,
    TokenUsage,
)

# Give up on one attempt after 20 seconds. A short answer takes a few seconds; without
# a limit the SDK waits forever. The SDK counts in milliseconds.
_ATTEMPT_TIMEOUT_MS = 20_000

# One call plus two retries. The SDK retries rate limits (429), server errors (5xx),
# request timeouts (408) and connection failures, including an attempt that timed out,
# waiting a little longer each time.
_ATTEMPTS = 3

# Upper limit for one `generate` call, retries included, so a user never waits longer.
# `stream` uses it for the first piece and again for each next piece.
_DEADLINE_SECONDS = 45.0


@contextmanager
def _llm_errors() -> Generator[None]:
    """Turn SDK, login and network errors raised inside the block into `LlmError` types.

    Timeouts from `asyncio.timeout` are not handled here, because their message depends
    on what was being waited for.

    Raises:
        LlmUnavailableError: On server errors, rate limits, request timeouts or network
            failures.
        LlmRequestError: If Gemini rejected the request.
        LlmConfigurationError: If the login, permissions or billing are wrong.
    """
    try:
        yield
    except errors.ServerError as exc:
        # Gemini's servers failed (5xx): temporary
        raise LlmUnavailableError(f"Gemini server error ({exc.code}): {exc.message}") from exc
    except errors.ClientError as exc:
        # The request was refused (4xx). Rate limit (429) and timeout (408) are
        # temporary; 401 and 403 mean our setup is wrong; anything else is the request.
        detail = f"({exc.code}): {exc.message}"
        if exc.code in (408, 429):
            raise LlmUnavailableError(f"Gemini is busy {detail}") from exc
        if exc.code in (401, 403):
            raise LlmConfigurationError(f"Gemini denied access {detail}") from exc
        raise LlmRequestError(f"Gemini rejected the request {detail}") from exc
    except auth_errors.GoogleAuthError as exc:
        # No credentials, or they couldn't be refreshed (an expired local login)
        raise LlmConfigurationError(f"Google login failed: {exc}") from exc
    except httpx2.TransportError as exc:
        # No connection, or one attempt's timeout ran out: temporary
        raise LlmUnavailableError(
            f"Gemini could not be reached: {type(exc).__name__}: {exc}"
        ) from exc


def _usage(metadata: types.GenerateContentResponseUsageMetadata | None) -> TokenUsage:
    """Return the token counts from Gemini's usage block. Anything missing becomes 0."""
    if metadata is None:
        return TokenUsage(input_tokens=0, output_tokens=0, thinking_tokens=0)
    return TokenUsage(
        input_tokens=metadata.prompt_token_count or 0,
        output_tokens=metadata.candidates_token_count or 0,
        thinking_tokens=metadata.thoughts_token_count or 0,
    )


def _finish_reason(response: types.GenerateContentResponse) -> str | None:
    """Return the first candidate's finish reason, or None if Gemini sent none."""
    if not response.candidates:
        return None
    finish = response.candidates[0].finish_reason
    return finish.name if finish else None


def _block_reason(response: types.GenerateContentResponse) -> str | None:
    """Return why Gemini blocked the prompt, or None if it didn't."""
    feedback = response.prompt_feedback
    if feedback is None or feedback.block_reason is None:
        return None
    return feedback.block_reason.name


class GeminiClient:
    """Calls Gemini on Vertex AI. Implements `agent_hub.core.llm.LlmClient`."""

    def __init__(
        self, client: genai.Client, model: str, *, deadline_seconds: float = _DEADLINE_SECONDS
    ) -> None:
        self._client = client
        self._model = model
        self._deadline_seconds = deadline_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Create a client for Vertex AI from the app settings.

        Credentials come from Application Default Credentials: `gcloud auth
        application-default login` locally, the service account on Cloud Run.

        Args:
            settings: The app settings, with project, location and model.

        Returns:
            A client ready to call `generate` and `stream`.
        """
        client = genai.Client(
            vertexai=True,
            project=settings.gcp_project,
            location=settings.llm_location,
            http_options=types.HttpOptions(
                # The stable API, not the SDK's default v1beta1.
                api_version="v1",
                timeout=_ATTEMPT_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=_ATTEMPTS),
            ),
        )
        return cls(client, settings.llm_model)

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        """Return Gemini's answer to `prompt`.

        Args:
            prompt: The user's text.
            max_output_tokens: Upper limit for thinking and answer tokens together.

        Returns:
            The answer, its finish reason, token usage and the model version.

        Raises:
            LlmUnavailableError: On rate limits, server errors, timeouts or no connection,
                after the SDK's own retries, or when the whole call takes too long.
            LlmRequestError: If Gemini rejected the request or blocked the prompt.
            LlmConfigurationError: If the login, permissions or billing are wrong.
        """
        try:
            async with asyncio.timeout(self._deadline_seconds):
                with _llm_errors():
                    # The SDK's type for `contents` includes optional image types that pyright
                    # can't resolve.
                    response = await self._client.aio.models.generate_content(  # pyright: ignore[reportUnknownMemberType]
                        model=self._model,
                        contents=prompt,
                        config=types.GenerateContentConfig(max_output_tokens=max_output_tokens),
                    )
        except TimeoutError as exc:
            # The deadline ran out, retries included: temporary
            raise LlmUnavailableError(
                f"Gemini didn't answer within {self._deadline_seconds:g} seconds"
            ) from exc

        if not response.candidates:
            # The prompt itself was blocked, for example by a safety filter
            reason = _block_reason(response) or "UNKNOWN"
            raise LlmRequestError(f"Gemini returned no answer (block reason: {reason})")

        return LlmReply(
            # No text (for example a blocked answer) becomes an empty string
            text=response.text or "",
            finish_reason=_finish_reason(response) or "UNKNOWN",
            usage=_usage(response.usage_metadata),
            model=response.model_version or self._model,
        )

    async def stream(self, prompt: str, *, max_output_tokens: int) -> AsyncIterator[LlmStreamEvent]:
        """Yield Gemini's answer to `prompt` piece by piece.

        Waits at most `deadline_seconds` for the first piece (retries included), then at
        most as long for each next one. A long answer can take longer in total, but a
        stalled stream can't hang.

        Args:
            prompt: The user's text.
            max_output_tokens: Upper limit for thinking and answer tokens together.

        Yields:
            An `LlmTextDelta` for each non-empty piece of text, in order, then one
            `LlmStreamEnd` with the finish reason, token usage and model version.

        Raises:
            LlmUnavailableError: On rate limits, server errors, timeouts or no connection,
                or when Gemini stops sending for too long.
            LlmRequestError: If Gemini rejected the request or blocked the prompt.
            LlmConfigurationError: If the login, permissions or billing are wrong.

            Any of these can come after some pieces were already yielded.
        """
        # Your code here: see the hints in the step description.
        # 1. Open the stream
        try:
            async with asyncio.timeout(self._deadline_seconds):
                with _llm_errors():
                    # Like generate: the SDK's `contents` type includes types pyright can't resolve.
                    # Awaiting the call returns the stream; the chunks come from iterating it.
                    chunks = await self._client.aio.models.generate_content_stream(  # pyright: ignore[reportUnknownMemberType]
                        model=self._model,
                        contents=prompt,
                        config=types.GenerateContentConfig(max_output_tokens=max_output_tokens),
                    )
        except TimeoutError as exc:
            raise LlmUnavailableError(
                f"Gemini didn't answer within {self._deadline_seconds:g} seconds"
            ) from exc

        # 2. Only the last chunk carries these; remember the latest value seen
        finish_reason: str | None = None
        usage_metadata: types.GenerateContentResponseUsageMetadata | None = None
        model_version: str | None = None

        # 3. Read the chunks, each with its own deadline
        while True:
            try:
                async with asyncio.timeout(self._deadline_seconds):
                    with _llm_errors():
                        chunk = await anext(chunks)
            except StopAsyncIteration:
                break  # The stream ended normally
            except TimeoutError as exc:
                raise LlmUnavailableError(
                    f"Gemini stopped sending for {self._deadline_seconds:g} seconds"
                ) from exc

            # Outside the timeout block: the consumer's time between pieces isn't counted
            block = _block_reason(chunk)
            if block:
                raise LlmRequestError(f"Gemini returned no answer (block reason: {block})")

            finish_reason = _finish_reason(chunk) or finish_reason
            usage_metadata = chunk.usage_metadata or usage_metadata
            model_version = chunk.model_version or model_version

            if chunk.text:
                yield LlmTextDelta(chunk.text)

        # 4. The last item: why it stopped and what it cost
        yield LlmStreamEnd(
            finish_reason=finish_reason or "UNKNOWN",
            usage=_usage(usage_metadata),
            model=model_version or self._model,
        )
