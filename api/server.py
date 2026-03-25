"""
FastAPI application factory for the Compliance Engine.

This module creates and configures the FastAPI application with:
- CORS middleware
- Rate limiting (slowapi)
- Telemetry middleware (App Insights)
- Exception handlers
- Startup/shutdown events
- API routers

Usage:
    # Run with uvicorn
    uv run uvicorn api.server:app --reload

    # Or import in tests
    from api.server import app
"""

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler

from config.settings import settings
from services.ai_search import AISearchService

log = structlog.get_logger(__name__)
logger = logging.getLogger(__name__)


# =============================================================================
# Lifespan Events
# =============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """
    Manage application lifespan events.

    Handles startup and shutdown tasks:
    - Startup: Verify Redis and Azure AI Search connectivity
    - Shutdown: Clean up service connections

    Args:
        app: FastAPI application instance

    Yields:
        None
    """
    # Startup
    logger.info(
        "api.startup.beginning",
        extra={"env": settings.APP_ENV},
    )

    try:
        # Verify Redis connection
        import redis.asyncio as redis

        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
        await redis_client.ping()
        await redis_client.close()

        logger.info("api.startup.redis_connected")

        # Verify Azure AI Search index exists
        search_service = AISearchService(settings)
        count = await search_service.count_documents()
        await search_service.close()

        logger.info(
            "api.startup.azure_search_connected",
            extra={"document_count": count},
        )

    except Exception as e:
        logger.warning(
            "api.startup.dependency_check_failed",
            extra={"error": str(e)},
        )
        # Don't fail startup, but log warning

    logger.info(
        "api.startup.completed",
        extra={"env": settings.APP_ENV},
    )

    yield

    # Shutdown
    logger.info("api.shutdown.beginning")

    # Clean up services (if needed)
    # Most services are created per-request and cleaned up automatically

    logger.info("api.shutdown.completed")


# =============================================================================
# Application Factory
# =============================================================================


def create_app() -> FastAPI:
    """
    Create and configure the FastAPI application.

    Returns:
        Configured FastAPI application instance
    """
    # Create app
    app = FastAPI(
        title="Azure Multi-Modal Compliance Ingestion Engine",
        description="Production-grade AI pipeline for automated video compliance auditing",
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # Configure based on settings in production
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    logger.info("api.middleware.cors_configured")

    # Configure rate limiting
    from api.middleware.rate_limit import limiter, rate_limit_exceeded_handler

    app.state.limiter = limiter
    app.add_exception_handler(
        Exception,  # Use generic Exception to catch RateLimitExceeded
        _rate_limit_exceeded_handler,
    )

    logger.info("api.middleware.rate_limit_configured")

    # Configure telemetry middleware
    from api.middleware.telemetry import TelemetryMiddleware

    app.add_middleware(TelemetryMiddleware)

    logger.info("api.middleware.telemetry_configured")

    # Include routers
    from api.routes.audit import router as audit_router
    from api.routes.health import router as health_router
    from api.routes.reports import router as reports_router

    app.include_router(health_router, tags=["health"])
    app.include_router(audit_router, prefix="/audit", tags=["audit"])
    app.include_router(reports_router, prefix="/reports", tags=["reports"])

    logger.info("api.routers.included")

    # Add root endpoint
    @app.get(
        "/",
        summary="Root endpoint",
        tags=["root"],
    )
    async def root() -> dict:
        """Root endpoint with API information."""
        return {
            "name": "Azure Multi-Modal Compliance Ingestion Engine",
            "version": "1.0.0",
            "docs": "/docs",
            "health": "/health",
            "ready": "/ready",
        }

    return app


# Create app instance
app = create_app()


# =============================================================================
# Main Entry Point
# =============================================================================


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "api.server:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.is_development,
        log_level=settings.LOG_LEVEL.lower(),
    )
