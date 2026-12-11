"""In-memory and Redis-backed rate limiting with FastAPI integration."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any, Callable

from fastapi import HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from backend.core.config import get_settings
from backend.observability.metrics import metrics

logger = logging.getLogger(__name__)
settings = get_settings()


# ── In-memory sliding-window store ───────────────────────────────────────────


class InMemoryRateLimiter:
    """Per-key sliding window counter.  Good enough for single-process dev."""

    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, key: str) -> bool:
        now = time.time()
        cutoff = now - self.window
        hits = [t for t in self._hits.get(key, []) if t > cutoff]
        if len(hits) >= self.max_requests:
            if hits:
                self._hits[key] = hits
            else:
                self._hits.pop(key, None)  # evict empty keys
            return False
        hits.append(now)
        self._hits[key] = hits
        return True

    def remaining(self, key: str) -> int:
        now = time.time()
        cutoff = now - self.window
        hits = [t for t in self._hits.get(key, []) if t > cutoff]
        return max(0, self.max_requests - len(hits))

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)


# ── Redis-backed limiter ─────────────────────────────────────────────────────


class RedisRateLimiter:
    """Sliding window via Redis sorted sets with automatic fallback."""

    def __init__(self, redis_url: str, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window = window_seconds
        self._client: Any = None
        self._available = False
        try:
            import redis as _redis

            self._client = _redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            self._client.ping()
            self._available = True
        except Exception:
            logger.warning("Redis unavailable – falling back to in-memory rate limiter")

    def is_allowed(self, key: str) -> bool:
        if not self._available:
            return False  # caller should fall back
        now = time.time()
        pipe = self._client.pipeline()  # type: ignore[union-attr]
        pipe.zremrangebyscore(key, 0, now - self.window)
        pipe.zcard(key)
        results = pipe.execute()
        if results[1] >= self.max_requests:
            return False  # rejected requests are not added to the window
        pipe = self._client.pipeline()  # type: ignore[union-attr]
        pipe.zadd(key, {str(now): now})
        pipe.expire(key, self.window)
        pipe.execute()
        return True

    def remaining(self, key: str) -> int:
        if not self._available:
            return self.max_requests
        now = time.time()
        count = self._client.zcount(key, now - self.window, now)  # type: ignore[union-attr]
        return max(0, self.max_requests - count)

    def reset(self, key: str) -> None:
        if self._available:
            self._client.delete(key)  # type: ignore[union-attr]


# ── Unified limiter ──────────────────────────────────────────────────────────


class RateLimiter:
    """Tries Redis first; falls back to in-memory when Redis is unavailable."""

    def __init__(
        self,
        max_requests: int | None = None,
        window_seconds: int | None = None,
        redis_url: str = "",
    ) -> None:
        self.max_requests = max_requests or settings.rate_limit_requests
        self.window = window_seconds or settings.rate_limit_window_seconds

        self._mem = InMemoryRateLimiter(self.max_requests, self.window)
        self._redis = RedisRateLimiter(redis_url, self.max_requests, self.window) if redis_url else None

    def _make_key(self, request: Request, user_id: str | None = None) -> str:
        fwd = request.headers.get("x-forwarded-for", "")
        ip = fwd.split(",")[0].strip() if fwd.strip() else (request.client.host if request.client else "unknown")
        if user_id:
            return f"rl:{user_id}:{request.url.path}"
        return f"rl:{ip}:{request.url.path}"

    def is_allowed(self, request: Request, user_id: str | None = None) -> bool:
        key = self._make_key(request, user_id)
        if self._redis and self._redis._available:
            return self._redis.is_allowed(key)
        return self._mem.is_allowed(key)

    def rejection_headers(self) -> dict[str, str]:
        return {
            "Retry-After": str(self.window),
            "X-RateLimit-Limit": str(self.max_requests),
            "X-RateLimit-Remaining": "0",
        }

    def check(self, request: Request, user_id: str | None = None) -> None:
        if not self.is_allowed(request, user_id):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many requests",
                headers=self.rejection_headers(),
            )

    def reset(self, request: Request, user_id: str | None = None) -> None:
        key = self._make_key(request, user_id)
        self._mem.reset(key)
        if self._redis:
            self._redis.reset(key)


# ── Global instance ──────────────────────────────────────────────────────────

rate_limiter = RateLimiter(redis_url=settings.redis_url)


# ── FastAPI middleware ────────────────────────────────────────────────────────


async def rate_limit_middleware(request: Request, call_next: Any) -> Response:
    """ASGI middleware that applies rate limiting to every request."""
    if request.url.path in ("/api/health", "/docs", "/openapi.json", "/redoc"):
        return await call_next(request)

    if not rate_limiter.is_allowed(request):
        return JSONResponse(
            status_code=429, content={"detail": "Too many requests"}, headers=rate_limiter.rejection_headers()
        )
    response = await call_next(request)
    key = rate_limiter._make_key(request)
    remaining = rate_limiter._mem.remaining(key)
    response.headers["X-RateLimit-Limit"] = str(rate_limiter.max_requests)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Class-based middleware wrapper for use with app.add_middleware()."""

    SKIP_PATHS = frozenset({"/api/health", "/docs", "/openapi.json", "/redoc"})

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        if not rate_limiter.is_allowed(request):
            metrics.inc("rate_limit_rejections")
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests"},
                headers=rate_limiter.rejection_headers(),
            )
        response = await call_next(request)
        key = rate_limiter._make_key(request)
        remaining = rate_limiter._mem.remaining(key)
        response.headers["X-RateLimit-Limit"] = str(rate_limiter.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response


# ── Per-endpoint decorator ───────────────────────────────────────────────────


def rate_limit(max_requests: int | None = None, window_seconds: int | None = None) -> Callable:
    """Decorator that applies tighter limits on specific route functions."""

    def decorator(func: Callable) -> Callable:
        limiter = RateLimiter(
            max_requests=max_requests or settings.rate_limit_requests,
            window_seconds=window_seconds or settings.rate_limit_window_seconds,
        )

        async def wrapper(request: Request, *args: Any, **kwargs: Any) -> Any:
            limiter.check(request)
            return await func(request, *args, **kwargs)

        wrapper.__wrapped__ = func  # type: ignore[attr-defined]
        return wrapper

    return decorator
