"""Gemini on Vertex AI, behind the `LlmClient` protocol from `agent_hub.core.llm`."""

import asyncio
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
_DEADLINE_SECONDS = 45.0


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
            A client ready to call `generate`.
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
                # The SDK's type for `contents` includes optional image types pyright can't resolve.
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
                raise LlmConfigurationError(f"Gemini refused our credentials {detail}") from exc
            raise LlmRequestError(f"Gemini rejected the request {detail}") from exc
        except auth_errors.GoogleAuthError as exc:
            # No credentials, or they couldn't be refreshed (an expired local login)
            raise LlmConfigurationError(f"Google login failed: {exc}") from exc
        except httpx2.TransportError as exc:
            # No connection, or one attempt's timeout ran out: temporary
            raise LlmUnavailableError(
                f"Gemini could not be reached: {type(exc).__name__}: {exc}"
            ) from exc

        if not response.candidates:
            # The prompt itself was blocked, for example by a safety filter
            feedback = response.prompt_feedback
            block = feedback.block_reason if feedback else None
            reason = block.name if block else "UNKNOWN"
            raise LlmRequestError(f"Gemini returned no answer (block reason: {reason})")

        # No text (for example a blocked answer) becomes an empty string
        text = response.text or ""

        # The finish reason itself can be missing
        finish = response.candidates[0].finish_reason
        finish_reason = finish.name if finish else "UNKNOWN"

        # The whole usage block can be missing, and each count inside it too
        metadata = response.usage_metadata
        usage = TokenUsage(
            input_tokens=(metadata.prompt_token_count or 0) if metadata else 0,
            output_tokens=(metadata.candidates_token_count or 0) if metadata else 0,
            thinking_tokens=(metadata.thoughts_token_count or 0) if metadata else 0,
        )

        return LlmReply(
            text=text,
            finish_reason=finish_reason,
            usage=usage,
            model=response.model_version or self._model,
        )
