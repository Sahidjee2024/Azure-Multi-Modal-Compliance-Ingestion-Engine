"""
Health check API routes for the Compliance Engine.

This module defines the FastAPI endpoints for:
- GET /health - Basic health check
- GET /ready - Readiness check with dependency verification
- GET /health/costs - Cost tracking endpoint

Usage:
    from fastapi import FastAPI
    from api.routes.health import router

    app = FastAPI()
    app.include_router(router, tags=["health"])
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/health",
    response_model=dict,
    summary="Health check",
    description="Basic health check endpoint",
)
async def health_check() -> dict:
    """
    Basic health check endpoint.

    This endpoint returns a simple OK response to indicate
    the API is running.

    Returns:
        Dict with status and version
    """
    return {
        "status": "ok",
        "version": "1.0.0",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get(
    "/ready",
    response_model=dict,
    summary="Readiness check",
    description="Check if all dependencies are available",
)
async def readiness_check() -> dict:
    """
    Readiness check with dependency verification.

    This endpoint verifies that all required dependencies
    (Redis, Azure AI Search) are available.

    Returns:
        Dict with status and dependency health

    Raises:
        HTTPException: If any dependency is unavailable (503)
    """
    import redis.asyncio as redis

    from config.settings import settings
    from services.ai_search import AISearchService

    checks = {
        "redis": False,
        "azure_search": False,
    }

    errors = []

    # Check Redis
    try:
        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        await redis_client.ping()
        checks["redis"] = True
        await redis_client.close()
    except Exception as e:
        errors.append(f"Redis: {str(e)}")
        logger.warning(f"Redis health check failed: {e}")

    # Check Azure AI Search
    try:
        search_service = AISearchService(settings)
        count = await search_service.count_documents()
        checks["azure_search"] = True
        await search_service.close()
    except Exception as e:
        errors.append(f"Azure AI Search: {str(e)}")
        logger.warning(f"Azure AI Search health check failed: {e}")

    # Determine overall status
    all_healthy = all(checks.values())

    response = {
        "status": "ready" if all_healthy else "not_ready",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
    }

    if errors:
        response["errors"] = errors

    if not all_healthy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=response,
        )

    return response


@router.get(
    "/health/costs",
    response_model=dict,
    summary="Get cost tracking data",
    description="Get today's spend and estimated monthly projection",
)
async def get_health_costs() -> dict:
    """
    Get cost tracking data.

    This endpoint returns today's accumulated spend and
    estimated monthly projection based on current usage.

    Returns:
        Dict with today_spend, monthly_projection, and metrics
    """
    import redis.asyncio as redis

    from config.settings import settings

    try:
        # Connect to Redis
        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )

        # Get today's date
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        # Get today's spend
        today_spend = await redis_client.get(f"daily_spend:{today}")
        today_spend = float(today_spend) if today_spend else 0.0

        # Get historical spend for projection (last 7 days)
        historical_spends = []
        for i in range(7):
            date = datetime.now(timezone.utc)
            date = date.replace(day=date.day - i)
            date_str = date.strftime("%Y-%m-%d")
            spend = await redis_client.get(f"daily_spend:{date_str}")
            if spend:
                historical_spends.append(float(spend))

        await redis_client.close()

        # Calculate projection
        if historical_spends:
            avg_daily_spend = sum(historical_spends) / len(historical_spends)
            monthly_projection = avg_daily_spend * 30
        else:
            # Use today's spend as proxy
            monthly_projection = today_spend * 30

        return {
            "today_spend_usd": round(today_spend, 4),
            "monthly_projection_usd": round(monthly_projection, 4),
            "days_tracked": len(historical_spends),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    except Exception as e:
        logger.exception(
            "api.health.costs_failed",
            extra={"error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch cost data: {str(e)}",
        )
