"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_hub.core.config import get_settings
from agent_hub.core.health import router as health_router
from agent_hub.core.rate_limit import RateLimiter
from agent_hub.core.version import APP_VERSION


def create_app() -> FastAPI:
    """Build and configure the FastAPI application.

    Returns:
        The configured application.
    """
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=APP_VERSION)

    # One limiter for the whole app, created before the first request arrives
    app.state.rate_limiter = RateLimiter(limit=settings.rate_limit_per_minute)

    # The web app runs on its own domain. CORS lets browsers on the listed origins read API
    # responses, with cookies. It is not access control: requests from other origins still
    # reach the endpoints. Once there is a login, state-changing endpoints need their own
    # CSRF protection (SameSite cookies plus an Origin check). No origins, no CORS headers.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type"],
            max_age=600,
        )

    app.include_router(health_router)
    return app
