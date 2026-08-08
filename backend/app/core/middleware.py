"""Lightweight production-hardening middleware: request logging, a global
error boundary, and a simple in-memory rate limiter. Deliberately
hand-rolled with no new dependencies, to keep the "free / open-source,
minimal deps" posture -- not a substitute for a real API gateway at scale.
"""
from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger("oorigoo.request")


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Logs every request with a correlation ID and converts any unhandled
    exception into a clean 500 instead of leaking a raw traceback to the client."""

    async def dispatch(self, request: Request, call_next):
        start = time.monotonic()
        request_id = uuid.uuid4().hex[:8]
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.monotonic() - start) * 1000
            logger.exception(
                "request_id=%s %s %s failed after %.1fms",
                request_id, request.method, request.url.path, duration_ms,
            )
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error", "request_id": request_id},
            )
        duration_ms = (time.monotonic() - start) * 1000
        logger.info(
            "request_id=%s %s %s -> %s (%.1fms)",
            request_id, request.method, request.url.path, response.status_code, duration_ms,
        )
        response.headers["X-Request-ID"] = request_id
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limiter per client IP. In-memory, single-process -- fine
    for an MVP behind one server; swap for a real gateway/Redis before running
    multiple workers or sitting behind a load balancer."""

    def __init__(self, app, max_requests: int = 120, window_seconds: int = 60):
        super().__init__(app)
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        hits = self._hits[client_ip]
        while hits and now - hits[0] > self.window_seconds:
            hits.popleft()

        if len(hits) >= self.max_requests:
            return JSONResponse(
                status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."}
            )

        hits.append(now)
        return await call_next(request)
