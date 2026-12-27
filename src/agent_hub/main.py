"""FastAPI application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from agent_hub.core.config import get_settings
from agent_hub.core.health import router as health_router
from agent_hub.core.version import APP_VERSION


def create_app() -> FastAPI:
    """Build and configure the FastAPI application.

    Returns:
        The configured application.
    """
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=APP_VERSION)

    # The web app runs on its own domain. Only the listed origins may call the API from a
    # browser, with cookies; no origins configured means no CORS headers at all.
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
