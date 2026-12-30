"""Gemini on Vertex AI, behind the `LlmClient` protocol from `agent_hub.core.llm`."""

from typing import Self

from google import genai
from google.genai import types

from agent_hub.core.config import Settings
from agent_hub.core.llm import LlmError, LlmReply, TokenUsage


class GeminiClient:
    """Calls Gemini on Vertex AI. Implements `agent_hub.core.llm.LlmClient`."""

    def __init__(self, client: genai.Client, model: str) -> None:
        # 1. Store both on the instance: self._client and self._model
        self._client = client
        self._model = model

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        # 2. Create genai.Client(vertexai=True, project=..., location=...) from settings,
        #    then return cls(that_client, settings.llm_model)
        client = genai.Client(
            vertexai=True,
            project=settings.gcp_project,
            location=settings.llm_location,
        )

        return cls(client, settings.llm_model)

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        # The SDK's own type for `contents` includes optional image types pyright can't resolve.
        response = await self._client.aio.models.generate_content(  # pyright: ignore[reportUnknownMemberType]
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(max_output_tokens=max_output_tokens),
        )
        if not response.candidates:
            raise LlmError("No candidates returned from Gemini")

        # (2) No text (for example a blocked answer) becomes an empty string
        text = response.text or ""

        # (3) The finish reason itself can be missing
        reason = response.candidates[0].finish_reason
        finish_reason = reason.name if reason else "UNKNOWN"

        # (4) The whole usage block can be missing, and each count inside it too
        metadata = response.usage_metadata
        usage = TokenUsage(
            input_tokens=(metadata.prompt_token_count or 0) if metadata else 0,
            output_tokens=(metadata.candidates_token_count or 0) if metadata else 0,
            thinking_tokens=(metadata.thoughts_token_count or 0) if metadata else 0,  # (5)
        )

        return LlmReply(
            text=text,
            finish_reason=finish_reason,
            usage=usage,
            model=response.model_version or self._model,  # (6) the version that answered
        )
