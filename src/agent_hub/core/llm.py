"""What the app needs from a language model. Implemented in `agent_hub.llm`."""

from dataclasses import dataclass
from typing import Protocol


class LlmError(Exception):
    """The model gave no usable answer. Base class of the two errors below."""


class LlmUnavailableError(LlmError):
    """Temporary: rate limit, server error, timeout or no connection. Try again later."""


class LlmRequestError(LlmError):
    """Permanent for this request: rejected, not allowed or blocked. Retrying won't help."""


class LlmConfigurationError(LlmError):
    """The server is set up wrong: expired login, missing permission or billing problem.

    Not the user's fault and not temporary: someone has to fix the setup.
    """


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
        text: The answer. Can be empty when `finish_reason` is `MAX_TOKENS` or `SAFETY`.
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
            max_output_tokens: Upper limit for thinking and answer tokens together.
                Thinking can use most of it, so a low limit can end with an empty
                answer and `MAX_TOKENS`.

        Returns:
            The answer, its finish reason and token usage.

        Raises:
            LlmUnavailableError: If the model can't be reached right now.
            LlmRequestError: If the model rejected or blocked this request.
            LlmConfigurationError: If the server's credentials, permissions or billing
                are wrong.
        """
        ...
