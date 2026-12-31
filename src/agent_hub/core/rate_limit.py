"""Rate limit for the LLM endpoints, kept in memory."""

import math
import time
from collections import deque
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, HTTPException, status

from agent_hub.core.config import get_settings

# With one shared API key, every caller shares one limit
_SHARED_KEY = "api-key"


class RateLimiter:
    """Allows at most `limit` requests per key in any `window_seconds` (a sliding window).

    Counts are kept in memory, so they reset when the instance restarts (scale to zero,
    a new revision). Not safe across threads: use it only from async code, where nothing
    can run between the check and the update because there's no `await` between them.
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


@lru_cache
def get_rate_limiter() -> RateLimiter:
    """Return the limiter shared by all requests, created once from the settings."""
    return RateLimiter(limit=get_settings().rate_limit_per_minute)


async def require_within_rate_limit(
    limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
) -> None:
    """Refuse the request with 429 when the shared limit is used up.

    Must be `async def`: FastAPI runs plain `def` dependencies in a thread pool, and the
    limiter isn't thread-safe. Put it after `require_api_key`, so requests without the
    key can't use up the limit.

    Raises:
        HTTPException: 429 with `Retry-After` in whole seconds.
    """
    retry_after = limiter.try_acquire(_SHARED_KEY)
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )
