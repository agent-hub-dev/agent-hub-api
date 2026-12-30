"""Gemini on Vertex AI, behind the `LlmClient` protocol from `agent_hub.core.llm`."""

from typing import Self

import httpx2
from google import genai
from google.genai import errors, types

from agent_hub.core.config import Settings
from agent_hub.core.llm import LlmReply, LlmRequestError, LlmUnavailableError, TokenUsage

# Give up on one attempt after 30 seconds. A short answer takes a few seconds; without
# a limit the SDK waits forever. The SDK counts in milliseconds.
_TIMEOUT_MS = 30_000

# One call plus two retries. The SDK retries only temporary failures (408, 429, 5xx),
# waiting a little longer each time.
_ATTEMPTS = 3


class GeminiClient:
    """Calls Gemini on Vertex AI. Implements `agent_hub.core.llm.LlmClient`."""

    def __init__(self, client: genai.Client, model: str) -> None:
        # 1. Store both on the instance: self._client and self._model
        self._client = client
        self._model = model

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
                # The SDK defaults to v1beta1, which returned 403 for this project.
                # v1 is the stable API.
                api_version="v1",
                timeout=_TIMEOUT_MS,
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
                after the SDK's own retries.
            LlmRequestError: If Gemini refused the request or blocked the prompt.
        """
        try:
            # The SDK's own type for `contents` includes optional image types pyright can't resolve.
            response = await self._client.aio.models.generate_content(  # pyright: ignore[reportUnknownMemberType]
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(max_output_tokens=max_output_tokens),
            )
        except errors.ServerError as exc:
            # Gemini's servers failed (5xx): temporary
            raise LlmUnavailableError(f"Gemini server error ({exc.code}): {exc.message}") from exc
        except errors.ClientError as exc:
            # The request was refused (4xx). Rate limit (429) and timeout (408) are
            # temporary; anything else will fail the same way again.
            detail = f"({exc.code}): {exc.message}"
            if exc.code in (408, 429):
                raise LlmUnavailableError(f"Gemini is busy {detail}") from exc
            raise LlmRequestError(f"Gemini rejected the request {detail}") from exc
        except httpx2.TransportError as exc:
            # No connection, or the timeout ran out: temporary
            raise LlmUnavailableError(f"Gemini could not be reached: {exc}") from exc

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
