import time
from typing import Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.logger import logger


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log HTTP requests and responses."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip logging for health check endpoint
        if request.url.path == "/api/health":
            return await call_next(request)

        start_time = time.perf_counter()
        request_id = request.headers.get("X-Request-ID", "-")

        # Get content length for debugging large requests
        content_length = request.headers.get("content-length")
        content_length_mb = None
        if content_length:
            content_length_mb = round(int(content_length) / (1024 * 1024), 2)

        # Log request
        logger.info(
            f"→ {request.method} {request.url.path}"
            + (
                f" [{content_length_mb}MB]" if content_length_mb and content_length_mb > 0.1 else ""
            ),
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "query": str(request.query_params) if request.query_params else None,
                "client_ip": request.client.host if request.client else None,
                "content_length": content_length,
            },
        )

        try:
            response = await call_next(request)
            duration_ms = (time.perf_counter() - start_time) * 1000

            # Log response
            log_level = "warning" if response.status_code >= 400 else "info"
            getattr(logger, log_level)(
                f"← {request.method} {request.url.path} | {response.status_code} | {duration_ms:.1f}ms",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": round(duration_ms, 1),
                },
            )

            return response

        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            logger.exception(
                f"✗ {request.method} {request.url.path} | Error | {duration_ms:.1f}ms",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "error": str(e),
                    "duration_ms": round(duration_ms, 1),
                },
            )
            raise
