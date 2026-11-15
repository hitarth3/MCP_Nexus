import time
import uuid
from collections import defaultdict, deque

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

from app.core.config import get_settings
from app.core.logging import correlation_id_ctx
from app.observability.metrics import HTTP_REQUESTS_TOTAL, classify_path_group


class SlidingWindowRateLimiter:
    """In-process per-client sliding-window limiter guarding management & execution endpoints."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_per_minute: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - 60.0
        bucket = self._hits[key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_per_minute:
            retry_after = max(1, int(60 - (now - bucket[0])))
            return False, retry_after
        bucket.append(now)
        return True, 0

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


class SecurityAndCorrelationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        settings = get_settings()
        corr_id = request.headers.get("x-correlation-id") or f"corr-{uuid.uuid4().hex[:12]}"
        token = correlation_id_ctx.set(corr_id)

        try:
            # Skip rate-limiting health & Prometheus metrics probes
            if not request.url.path.endswith(("/health", "/ready", "/metrics")):
                client_host = request.client.host if request.client else "unknown"
                allowed, retry_after = rate_limiter.check(client_host, settings.rate_limit_requests_per_minute)
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(retry_after), "X-Correlation-ID": corr_id},
                        content={
                            "code": "RATE_LIMIT_EXCEEDED",
                            "message": "Too many requests; retry after backoff.",
                            "correlation_id": corr_id,
                        },
                    )

            content_length = request.headers.get("content-length")
            if content_length and int(content_length) > settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content={
                        "code": "PAYLOAD_TOO_LARGE",
                        "message": f"Request exceeds maximum allowed size ({settings.max_request_body_bytes} bytes)",
                        "correlation_id": corr_id,
                    },
                )

            response = await call_next(request)
            if settings.enable_prometheus_metrics and request.url.path != "/metrics":
                HTTP_REQUESTS_TOTAL.labels(
                    method=request.method,
                    path_group=classify_path_group(request.url.path),
                    status_code=str(response.status_code),
                ).inc()
            response.headers["X-Correlation-ID"] = corr_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                "script-src 'self'; object-src 'none'; frame-ancestors 'none'"
            )
            response.headers["Cache-Control"] = "no-store"
            if settings.app_env != "development":
                response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            return response
        finally:
            correlation_id_ctx.reset(token)
