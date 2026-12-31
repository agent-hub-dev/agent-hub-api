"""API key check for the LLM endpoints."""

import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent_hub.core.config import Settings, get_settings

# Reads `Authorization: Bearer <key>`. auto_error=False: return None instead of raising,
# so every failure gets the same response from require_api_key.
_bearer = HTTPBearer(auto_error=False, description="The API key, as `Bearer <key>`.")


async def require_api_key(
    settings: Annotated[Settings, Depends(get_settings)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    """Let the request through only with the right API key.

    Use as `dependencies=[Depends(require_api_key)]` on a route.

    Args:
        settings: The app settings, with the expected key.
        credentials: The `Authorization: Bearer` header, or None if it's missing or
            not Bearer.

    Raises:
        HTTPException: 500 if the server has no key configured (fail closed), 401 if the
            key is missing or wrong.
    """
    # 1. No key configured on the server: refuse everyone with 500 (the server is set up
    #    wrong). Use status.HTTP_500_INTERNAL_SERVER_ERROR and a short detail message.

    if settings.api_key is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The server has no API key configured",
        )

    # 2. No credentials (missing header, or not Bearer): raise the 401 from step 4.
    # 3. Compare credentials.credentials with the configured key, both as bytes
    #    (.encode()), with secrets.compare_digest. Not equal: raise the 401 from step 4.
    # 4. The 401: HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
    #    detail="Invalid or missing API key", headers={"WWW-Authenticate": "Bearer"})
    #    Steps 2 and 3 must raise exactly the same exception.
    if credentials is None or not secrets.compare_digest(
        credentials.credentials.encode(),
        settings.api_key.get_secret_value().encode(),
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
            headers={"WWW-Authenticate": "Bearer"},
        )
