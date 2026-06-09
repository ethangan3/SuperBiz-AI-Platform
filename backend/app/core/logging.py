import logging
import time
from logging.config import dictConfig
from uuid import uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from backend.app.core.config import Settings
from backend.app.core.metrics import normalize_route_path, record_http_request


def configure_logging(settings: Settings) -> None:
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {
                    "format": "%(asctime)s %(levelname)s [%(name)s] %(message)s",
                },
                "access": {
                    "format": (
                        "%(asctime)s %(levelname)s [%(name)s] "
                        "request_id=%(request_id)s method=%(method)s "
                        "path=%(path)s status=%(status_code)s duration_ms=%(duration_ms).2f"
                    ),
                },
            },
            "handlers": {
                "default": {
                    "class": "logging.StreamHandler",
                    "formatter": "default",
                },
                "access": {
                    "class": "logging.StreamHandler",
                    "formatter": "access",
                },
            },
            "loggers": {
                "backend": {
                    "handlers": ["default"],
                    "level": settings.log_level,
                    "propagate": False,
                },
                "backend.access": {
                    "handlers": ["access"],
                    "level": settings.log_level,
                    "propagate": False,
                },
            },
            "root": {
                "handlers": ["default"],
                "level": settings.log_level,
            },
        }
    )


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id and write one access log per request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-ID", str(uuid4()))
        request.state.request_id = request_id

        started_at = time.perf_counter()
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            duration_seconds = time.perf_counter() - started_at
            duration_ms = duration_seconds * 1000
            path = normalize_route_path(request)
            if path != "/metrics":
                record_http_request(
                    method=request.method,
                    path=path,
                    status_code=status_code,
                    duration_seconds=duration_seconds,
                )
            logging.getLogger("backend.access").info(
                "request completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                },
            )

            if "response" in locals():
                response.headers["X-Request-ID"] = request_id
