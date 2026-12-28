"""Rate limiting (O5): per-identity token bucket as pure ASGI middleware.

Design notes
------------
* Identity is the client IP (or the first ``X-Forwarded-For`` entry when
  ``MEDIAFORGE_RATE_LIMIT_TRUST_PROXY`` is true). Auth-level identity would be
  better but the middleware runs before authentication; IP throttling still
  stops credential stuffing and request floods.
* Pure ASGI (not ``BaseHTTPMiddleware``) so streaming responses and SSE are
  passed through untouched; only the response headers are annotated.
* The bucket store is in-process memory. That is correct for one API process.
  Running several API workers requires a shared store (Redis); the limitation
  is stated in the docs rather than hidden.
"""

from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass

from .config import get_settings
from .errors import error_body


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: float
    retry_after_seconds: int


class TokenBucketStore:
    """Thread-safe in-process token bucket store (one bucket per identity)."""

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, capacity: int, refill_per_second: float,
            now: float | None = None) -> RateDecision:
        now = time.monotonic() if now is None else now
        with self._lock:
            tokens, last = self._buckets.get(key, (float(capacity), now))
            elapsed = max(0.0, now - last)
            tokens = min(float(capacity), tokens + elapsed * refill_per_second)
            allowed = tokens >= 1.0
            if allowed:
                tokens -= 1.0
            self._buckets[key] = (tokens, now)
            self._prune(now)
            # Time until one token is available again.
            reset = 0.0 if tokens >= 1.0 else (1.0 - tokens) / refill_per_second
            return RateDecision(
                allowed=allowed,
                limit=int(capacity),
                remaining=int(math.floor(tokens)),
                reset_seconds=round(reset, 3),
                retry_after_seconds=max(1, math.ceil(reset)),
            )

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

    def _prune(self, now: float) -> None:
        if len(self._buckets) < 10_000:
            return
        # Drop buckets idle for more than an hour; they cannot hold budget.
        stale = [k for k, (_, last) in self._buckets.items() if now - last > 3600]
        for key in stale:
            self._buckets.pop(key, None)


class RateLimitMiddleware:
    """Reject requests that exceed the configured rate with HTTP 429.

    Every response (allowed or not) carries RateLimit-* headers so a client
    can back off; the 429 also carries Retry-After.
    """

    def __init__(self, app, store: TokenBucketStore | None = None):
        self.app = app
        self.store = store or TokenBucketStore()

    @staticmethod
    def _client_identity(scope, trust_proxy: bool) -> str:
        if trust_proxy:
            for name, value in scope.get("headers") or []:
                if name == b"x-forwarded-for":
                    first = value.decode("latin-1").split(",")[0].strip()
                    if first:
                        return f"fwd:{first}"
        client = scope.get("client")
        if client and client[0]:
            return f"ip:{client[0]}"
        return "ip:unknown"

    async def __call__(self, scope, receive, send):  # noqa: D102
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        path = scope.get("path", "")
        if not settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return

        exempt = settings.rate_limit_exempt_path_list
        if path in exempt or path.startswith("/docs") or path.startswith("/redoc"):
            await self.app(scope, receive, send)
            return

        capacity = max(1, int(settings.rate_limit_burst))
        window = max(1, int(settings.rate_limit_window_seconds))
        refill = max(1e-9, settings.rate_limit_requests / window)
        key = self._client_identity(scope, settings.rate_limit_trust_proxy)
        decision = self.store.hit(key, capacity, refill)

        if not decision.allowed:
            body = json.dumps(error_body(
                "rate_limited",
                "Rate limit exceeded",
                {
                    "limit": decision.limit,
                    "window_seconds": window,
                    "retry_after_seconds": decision.retry_after_seconds,
                },
            )).encode("utf-8")
            await send({
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"retry-after", str(decision.retry_after_seconds).encode("ascii")),
                    (b"ratelimit-limit", str(decision.limit).encode("ascii")),
                    (b"ratelimit-remaining", str(decision.remaining).encode("ascii")),
                    (b"ratelimit-reset", str(math.ceil(decision.reset_seconds)).encode("ascii")),
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.extend([
                    (b"ratelimit-limit", str(decision.limit).encode("ascii")),
                    (b"ratelimit-remaining", str(decision.remaining).encode("ascii")),
                    (b"ratelimit-reset", str(math.ceil(decision.reset_seconds)).encode("ascii")),
                ])
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)


__all__ = ["RateDecision", "RateLimitMiddleware", "TokenBucketStore"]
