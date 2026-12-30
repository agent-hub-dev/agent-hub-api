"""Calls the real Gemini on Vertex AI. Costs a fraction of a cent.

Run with `uv run pytest -m integration`. Needs `gcloud auth application-default login`.
"""

import logging

import pytest

from agent_hub.core.config import Settings
from agent_hub.llm.gemini import GeminiClient


@pytest.mark.integration
@pytest.mark.anyio
async def test_gemini_answers_through_the_eu_endpoint(caplog: pytest.LogCaptureFixture) -> None:
    client = GeminiClient.from_settings(Settings(app_env="local"))

    # The SDK sends requests with httpx2, which logs each request URL at INFO
    with caplog.at_level(logging.INFO, logger="httpx2"):
        reply = await client.generate("Reply with one word: pong", max_output_tokens=200)

    assert reply.text.strip()
    assert reply.usage.input_tokens > 0
    assert "aiplatform.eu.rep.googleapis.com" in caplog.text
    assert "/v1/projects/" in caplog.text
