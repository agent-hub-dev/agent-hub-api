"""API key check for the LLM endpoints."""

import logging
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent_hub.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Reads `Authorization: Bearer <key>`. auto_error=False: return None instead of raising,
# so every failure gets the same response from require_api_key.
_bearer = HTTPBearer(auto_error=False, description="The API key, as `Bearer <key>`.")


async def require_api_key(
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Let the request through only with the right API key.

    Use as `dependencies=[Depends(require_api_key)]` on a router or route.

    Args:
        settings: The app settings, with the expected key.
        credentials: The `Authorization: Bearer` header, or None if it's missing or
            not Bearer.

    Raises:
        HTTPException: 500 if the server has no key configured (fail closed), 401 if the
            key is missing or wrong.
    """
    if settings.api_key is None:
        # Fail closed: without a configured key, nobody gets in. The reason goes to the
        # log; the caller only learns that the server is misconfigured.
        logger.error("AGENT_HUB_API_KEY is not set: refusing all LLM requests")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Server configuration error",
        )

    # One response for a missing and a wrong key, so callers can't tell which check
    # failed. Bytes, because compare_digest raises TypeError for non-ASCII str, which
    # would turn a strange header into a 500.
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(),
        settings.api_key.get_secret_value().encode(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
