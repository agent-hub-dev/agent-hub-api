"""FastAPI application factory."""

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_hub.core.chat import router as chat_router
from agent_hub.core.config import get_settings
from agent_hub.core.health import router as health_router
from agent_hub.core.rate_limit import RateLimiter
from agent_hub.core.version import APP_VERSION
from agent_hub.llm.gemini import GeminiClient


def create_app() -> FastAPI:
    """Build and configure the FastAPI application.

    Returns:
        The configured application.
    """
    settings = get_settings()

    # Log lines go to stderr, where Cloud Run collects them. Libraries (httpx2, google_genai)
    # only log warnings; our own code follows `log_level`, so DEBUG never turns on library
    # debug logs. basicConfig does nothing if logging is already set up (for example by
    # pytest), but the agent_hub level is always applied.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("agent_hub").setLevel(settings.log_level)

    app = FastAPI(title=settings.app_name, version=APP_VERSION)

    # Shared objects, created once before the first request arrives. The LLM client is
    # wired here so that `core` only knows the LlmClient protocol, never Gemini.
    app.state.rate_limiter = RateLimiter(limit=settings.rate_limit_per_minute)
    app.state.llm_client = GeminiClient.from_settings(settings)

    # The web app runs on its own domain. CORS lets browsers on the listed origins read API
    # responses. It is not access control: requests from other origins still reach the
    # endpoints, which is why the LLM endpoints need the API key. The web app sends that
    # key in the Authorization header (see docs/decisions.md), so that header is allowed.
    # No credentials: in CORS they mean what the browser attaches by itself (cookies),
    # and there are none; a header the web app sets in fetch doesn't count. For the same
    # reason there's no CSRF risk today. If cookies ever appear, turn credentials on and
    # add CSRF protection (SameSite cookies plus an Origin check). Retry-After is exposed
    # so the chat box can say how long to wait after a 429. No origins, no CORS headers.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "Authorization"],
            expose_headers=["Retry-After"],
            max_age=600,
        )

    app.include_router(health_router)
    app.include_router(chat_router)
    return app
