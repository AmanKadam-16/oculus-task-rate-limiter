"""Baseline tests for the Async Token-Bucket Rate Limiter starter repo."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import create_app
from limiter import TokenBucketRateLimiter


def test_health() -> None:
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_allows_request_under_burst() -> None:
    limiter = TokenBucketRateLimiter(refill_rate=1.0, burst_capacity=3)
    client = TestClient(create_app(limiter))

    response = client.get("/data", headers={"X-Client-ID": "client-a"})
    assert response.status_code == 200
    assert response.json()["items"] == ["alpha", "beta", "gamma"]


def test_returns_remaining_header() -> None:
    limiter = TokenBucketRateLimiter(refill_rate=1.0, burst_capacity=3)
    client = TestClient(create_app(limiter))

    response = client.get("/data", headers={"X-Client-ID": "client-b"})
    assert response.status_code == 200
    assert response.headers["X-RateLimit-Remaining"] == "2"
