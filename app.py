"""Starter FastAPI service protected by the token-bucket rate limiter."""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Request, Response

from limiter import TokenBucketRateLimiter


def create_app(limiter: TokenBucketRateLimiter | None = None) -> FastAPI:
    active_limiter = limiter or TokenBucketRateLimiter(refill_rate=2.0, burst_capacity=5)
    application = FastAPI(title="Rate-Limited Data API", version="0.1.0")

    async def rate_limit_dependency(request: Request, response: Response) -> None:
        client_id = request.headers.get("X-Client-ID") or (
            request.client.host if request.client else "anonymous"
        )
        decision = await active_limiter.allow(client_id)
        response.headers["X-RateLimit-Remaining"] = str(decision.remaining)
        if not decision.allowed:
            headers = {}
            if decision.retry_after is not None:
                headers["Retry-After"] = str(decision.retry_after)
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded",
                headers=headers,
            )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.get("/data", dependencies=[Depends(rate_limit_dependency)])
    async def get_data() -> dict[str, object]:
        return {"items": ["alpha", "beta", "gamma"]}

    return application


app = create_app()
