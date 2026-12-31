"""Tests for the rate limiter."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from agent_hub.core.rate_limit import RateLimiter, require_within_rate_limit
from agent_hub.main import create_app

API_KEY = "test-key-" + "x" * 30


class FakeClock:
    """A clock that only moves when a test moves it."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_the_limit() -> None:
    limiter = RateLimiter(limit=3, window_seconds=60, clock=FakeClock())

    assert [limiter.try_acquire("k") for _ in range(3)] == [None, None, None]


def test_refuses_over_the_limit_and_says_when_to_retry() -> None:
    clock = FakeClock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.try_acquire("k")
    clock.now += 10
    limiter.try_acquire("k")
    clock.now += 10

    assert limiter.try_acquire("k") == pytest.approx(40)


def test_allows_again_once_the_oldest_request_leaves_the_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter(limit=2, window_seconds=60, clock=clock)
    limiter.try_acquire("k")
    clock.now += 30
    limiter.try_acquire("k")
    clock.now += 31  # the first request is now 61 seconds old

    assert limiter.try_acquire("k") is None
    assert limiter.try_acquire("k") is not None


def test_window_boundary_is_exactly_the_window() -> None:
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    limiter.try_acquire("k")

    clock.now += 59.9
    assert limiter.try_acquire("k") is not None
    clock.now += 0.1  # exactly 60 seconds after the first request
    assert limiter.try_acquire("k") is None


def test_refused_requests_are_not_counted() -> None:
    clock = FakeClock()
    limiter = RateLimiter(limit=1, window_seconds=60, clock=clock)
    limiter.try_acquire("k")
    for _ in range(5):
        limiter.try_acquire("k")
    clock.now += 61

    assert limiter.try_acquire("k") is None


def test_keys_have_separate_limits() -> None:
    limiter = RateLimiter(limit=1, window_seconds=60, clock=FakeClock())

    assert limiter.try_acquire("a") is None
    assert limiter.try_acquire("b") is None
    assert limiter.try_acquire("a") is not None


def make_client(monkeypatch: pytest.MonkeyPatch, limit: int) -> TestClient:
    """An app with one route behind the rate limit only: the API key check comes with it."""
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", API_KEY)

    app = FastAPI()
    app.state.rate_limiter = RateLimiter(limit=limit)

    @app.get("/limited", dependencies=[Depends(require_within_rate_limit)])
    async def limited() -> dict[str, str]:
        return {"status": "ok"}

    return TestClient(app)


def test_over_the_limit_returns_429_with_retry_after(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, limit=2)
    headers = {"Authorization": f"Bearer {API_KEY}"}

    statuses = [client.get("/limited", headers=headers).status_code for _ in range(2)]
    refused = client.get("/limited", headers=headers)

    assert statuses == [200, 200]
    assert refused.status_code == 429
    assert 1 <= int(refused.headers["retry-after"]) <= 60


def test_rate_limit_checks_the_key_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    client = make_client(monkeypatch, limit=1)

    strangers = [client.get("/limited").status_code for _ in range(5)]
    owner = client.get("/limited", headers={"Authorization": f"Bearer {API_KEY}"})

    assert strangers == [401] * 5
    assert owner.status_code == 200


def test_create_app_creates_one_limiter_from_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_RATE_LIMIT_PER_MINUTE", "3")

    limiter = create_app().state.rate_limiter

    assert isinstance(limiter, RateLimiter)
    assert [limiter.try_acquire("k") for _ in range(4)][-1] is not None


def test_app_without_a_limiter_fails_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_HUB_APP_ENV", "local")
    monkeypatch.setenv("AGENT_HUB_API_KEY", API_KEY)
    app = FastAPI()

    @app.get("/limited", dependencies=[Depends(require_within_rate_limit)])
    async def limited() -> dict[str, str]:
        return {"status": "ok"}

    with pytest.raises(RuntimeError, match="rate_limiter"):
        TestClient(app).get("/limited", headers={"Authorization": f"Bearer {API_KEY}"})
