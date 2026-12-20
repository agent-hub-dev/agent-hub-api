"""FastAPI application factory."""

from fastapi import FastAPI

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
    app.include_router(health_router)
    return app
