"""
Rate limiting middleware for the FastAPI Compliance Engine API.

This module integrates slowapi for rate limiting API endpoints
based on client IP address.

Usage:
    from api.middleware.rate_limit import limiter, RateLimitExceededHandler

    @app.get("/audit")
    @limiter.limit("5/minute")
    async def audit_endpoint(request: Request):
        ...
"""

import logging

from fastapi import Request, Response
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

logger = logging.getLogger(__name__)

# Create limiter using client IP as key
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
    storage_uri="memory://",
)


async def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
) -> Response:
    """
    Handle rate limit exceeded exceptions.

    Returns a 429 Too Many Requests response with retry information.

    Args:
        request: FastAPI request
        exc: RateLimitExceeded exception

    Returns:
        429 Response with error details
    """
    logger.warning(
        "rate_limit.exceeded",
        extra={
            "client_ip": get_remote_address(request),
            "path": request.url.path,
            "limit": str(exc.detail),
        },
    )

    return Response(
        status_code=429,
        content={
            "error": "Rate limit exceeded",
            "detail": str(exc.detail),
            "retry_after": _parse_retry_after(exc.detail),
        },
        media_type="application/json",
    )


def _parse_retry_after(detail: str) -> int:
    """
    Parse retry-after seconds from rate limit detail.

    Args:
        detail: Rate limit detail string (e.g., "5 per minute")

    Returns:
        Seconds to wait before retrying
    """
    # Simple parsing - could be enhanced
    if "minute" in detail.lower():
        return 60
    elif "second" in detail.lower():
        return 10
    elif "hour" in detail.lower():
        return 3600
    else:
        return 60  # Default
