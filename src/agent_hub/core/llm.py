"""What the app needs from a language model. Implemented in `agent_hub.llm`."""

from dataclasses import dataclass
from typing import Protocol


class LlmError(Exception):
    """The model gave no usable answer."""


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Tokens one call used. Cost is calculated from these.

    Attributes:
        input_tokens: Tokens in the prompt.
        output_tokens: Tokens in the answer.
        thinking_tokens: Tokens the model spent reasoning before answering. Billed
            like output tokens.
    """

    input_tokens: int
    output_tokens: int
    thinking_tokens: int


@dataclass(frozen=True, slots=True)
class LlmReply:
    """One answer from a model.

    Attributes:
        text: The answer.
        finish_reason: Why the model stopped, for example `STOP` (normal) or
            `MAX_TOKENS` (cut off).
        usage: Tokens the call used.
        model: The model version that answered.
    """

    text: str
    finish_reason: str
    usage: TokenUsage
    model: str


class LlmClient(Protocol):
    """Sends a prompt to a language model."""

    async def generate(self, prompt: str, *, max_output_tokens: int) -> LlmReply:
        """Return the model's answer to `prompt`.

        Args:
            prompt: The user's text.
            max_output_tokens: Upper limit for the answer's length.

        Returns:
            The answer, its finish reason and token usage.

        Raises:
            LlmError: If the model returned no answer at all.
        """
        ...
