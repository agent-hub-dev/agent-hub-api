"""Rate limit for the LLM endpoints, kept in memory."""

import math
import time
from collections import deque
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from agent_hub.core.auth import require_api_key

# With one shared API key, every caller shares one limit
_SHARED_KEY = "api-key"


class RateLimiter:
    """Allows at most `limit` requests per key in any `window_seconds` (a sliding window).

    Counts are kept in memory, so they reset when the instance restarts (scale to zero,
    a new revision), and each instance counts on its own: the limit is only correct while
    Cloud Run runs one instance (`max_instance_count = 1` in `infra/main.tf`). Not safe
    across threads: use it only from async code, where nothing can run between the check
    and the update because there's no `await` between them.
    """

    def __init__(
        self,
        limit: int,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window_seconds
        self._clock = clock
        self._requests: dict[str, deque[float]] = {}

    def try_acquire(self, key: str) -> float | None:
        """Record a request for `key` if it's within the limit.

        Args:
            key: Who the request counts against.

        Returns:
            None if the request is allowed (and now counted), otherwise the seconds until
            the oldest request leaves the window. Refused requests aren't counted.
        """
        now = self._clock()
        timestamps = self._requests.setdefault(key, deque())

        # Forget requests that have left the window. They arrive in order, so the oldest
        # is always on the left.
        while timestamps and now - timestamps[0] >= self._window:
            timestamps.popleft()

        if len(timestamps) >= self._limit:
            # Refused, and not counted: the caller may retry once the oldest one leaves
            return timestamps[0] + self._window - now

        timestamps.append(now)
        return None


async def get_rate_limiter(request: Request) -> RateLimiter:
    """Return the limiter that `create_app` stored on the app.

    It's created once at startup instead of on the first request, so parallel first
    requests can't each create their own.

    Args:
        request: The current request, to reach the app.

    Returns:
        The app's shared limiter.

    Raises:
        RuntimeError: If the app has no limiter, because it wasn't built by `create_app`.
    """
    limiter = getattr(request.app.state, "rate_limiter", None)
    if not isinstance(limiter, RateLimiter):
        raise RuntimeError("app.state.rate_limiter is not set: build the app with create_app")
    return limiter


async def require_within_rate_limit(
    _authorized: Annotated[None, Depends(require_api_key)],
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    """Check the API key, then refuse the request with 429 when the limit is used up.

    Depends on `require_api_key`, so requests without the key are rejected before they
    can use up the shared limit, whatever order a route lists its dependencies in. Must
    be `async def`: FastAPI runs plain `def` dependencies in a thread pool, and the
    limiter isn't thread-safe.

    Raises:
        HTTPException: 401 or 500 from `require_api_key`, or 429 with `Retry-After` in
            whole seconds.
    """
    retry_after = limiter.try_acquire(_SHARED_KEY)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )
