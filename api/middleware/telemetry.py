"""
Telemetry middleware for the FastAPI Compliance Engine API.

This module provides request tracking middleware for Azure Application Insights,
logging every HTTP request with method, path, status code, and duration.

Usage:
    from fastapi import FastAPI
    from api.middleware.telemetry import TelemetryMiddleware

    app = FastAPI()
    app.add_middleware(TelemetryMiddleware)
"""

import logging
import time
from typing import Callable

import structlog
from fastapi import FastAPI, Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from config.settings import settings
from services.app_insights import AppInsightsService

logger = logging.getLogger(__name__)
log = structlog.get_logger(__name__)


class TelemetryMiddleware(BaseHTTPMiddleware):
    """
    Middleware for tracking HTTP requests with Application Insights.

    This middleware logs every HTTP request with:
    - HTTP method
    - Request path
    - Status code
    - Duration in milliseconds
    - Client IP (if available)

    It also tracks metrics with App Insights for production monitoring.
    """

    def __init__(self, app: FastAPI) -> None:
        """
        Initialize the telemetry middleware.

        Args:
            app: FastAPI application instance
        """
        super().__init__(app)
        self.app_insights = AppInsightsService(settings)

    async def dispatch(
        self,
        request: Request,
        call_next: Callable,
    ) -> Response:
        """
        Process an HTTP request and track telemetry.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/handler in chain

        Returns:
            HTTP response
        """
        # Extract request details
        method = request.method
        path = request.url.path
        client_ip = request.client.host if request.client else "unknown"

        # Track request start
        start_time = time.time()

        log.info(
            "http.request.started",
            method=method,
            path=path,
            client_ip=client_ip,
        )

        try:
            # Process request
            response = await call_next(request)

            # Calculate duration
            duration_ms = (time.time() - start_time) * 1000

            # Track request completion
            log.info(
                "http.request.completed",
                method=method,
                path=path,
                status_code=response.status_code,
                duration_ms=round(duration_ms, 2),
                client_ip=client_ip,
            )

            # Track with App Insights
            self.app_insights.track_event(
                "http.request",
                properties={
                    "method": method,
                    "path": path,
                    "status_code": response.status_code,
                    "duration_ms": round(duration_ms, 2),
                    "client_ip": client_ip,
                },
            )

            # Track metric for duration
            self.app_insights.track_metric(
                "http.request.duration_ms",
                duration_ms,
                properties={
                    "method": method,
                    "path": path,
                    "status_code": response.status_code,
                },
            )

            return response

        except Exception as e:
            # Track exception
            duration_ms = (time.time() - start_time) * 1000

            log.exception(
                "http.request.error",
                method=method,
                path=path,
                error=str(e),
                duration_ms=round(duration_ms, 2),
            )

            self.app_insights.track_exception(
                e,
                properties={
                    "method": method,
                    "path": path,
                    "client_ip": client_ip,
                },
            )

            raise
