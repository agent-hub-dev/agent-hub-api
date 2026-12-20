"""Health check endpoint."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from agent_hub.core.config import AppEnv, Settings, get_settings
from agent_hub.core.version import APP_VERSION

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Response body of the health check.

    Attributes:
        status: Always "ok" when the service can answer.
        version: Installed version of the agent-hub package.
        env: Environment the service runs in.
    """

    status: Literal["ok"]
    version: str
    env: AppEnv


@router.get("/health")
async def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Report that the service is up, with its version and environment."""
    return HealthResponse(status="ok", version=APP_VERSION, env=settings.app_env)
