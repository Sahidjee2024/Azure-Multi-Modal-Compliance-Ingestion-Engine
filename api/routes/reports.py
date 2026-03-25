"""
Reports API routes for the Compliance Engine.

This module defines the FastAPI endpoints for:
- GET /reports/{job_id}/download - Download compliance report
- GET /reports/{channel_id}/trend - Get compliance trend over time

Usage:
    from fastapi import FastAPI
    from api.routes.reports import router

    app = FastAPI()
    app.include_router(router, prefix="/reports", tags=["reports"])
"""

import json
import logging
from datetime import datetime, timezone
from io import BytesIO

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import StreamingResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/{job_id}/download",
    summary="Download report",
    description="Download a compliance report as JSON file",
)
async def download_report(job_id: str) -> StreamingResponse:
    """
    Download a compliance report as a JSON file.

    This endpoint fetches the report from Azure Blob Storage
    and returns it as a downloadable file.

    Args:
        job_id: Unique job identifier

    Returns:
        StreamingResponse with JSON file

    Raises:
        HTTPException: If report not found (404) or download fails
    """
    from config.settings import settings
    from models.compliance import ComplianceReport
    from services.blob_storage import BlobStorageService

    try:
        # First, get job status to find report location
        import redis.asyncio as redis

        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )

        status_json = await redis_client.get(f"job:{job_id}")
        await redis_client.close()

        if not status_json:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found",
            )

        status_data = json.loads(status_json)
        report_data = status_data.get("report")

        if not report_data:
            # Try to fetch from blob storage
            blob_service = BlobStorageService(settings)

            # Construct blob path from job info
            channel_id = status_data.get("channel_id", "unknown")
            video_id = status_data.get("video_id", "unknown")

            # List reports for this channel/video
            try:
                reports = await blob_service.list_reports_for_channel(
                    f"{channel_id}/{video_id}"
                )

                if not reports:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"No report found for job {job_id}",
                    )

                # Get the most recent report
                report_path = reports[-1]
                report = await blob_service.get_report(report_path)
                report_data = report.to_dict()

            except Exception as e:
                logger.error(f"Failed to fetch report from blob: {e}")
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Report not found for job {job_id}",
                )

        # Create JSON response
        report_json = json.dumps(report_data, indent=2, default=str)

        return StreamingResponse(
            BytesIO(report_json.encode("utf-8")),
            media_type="application/json",
            headers={
                "Content-Disposition": f"attachment; filename={job_id}_report.json",
            },
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "api.report.download_failed",
            extra={"job_id": job_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to download report: {str(e)}",
        )


@router.get(
    "/{channel_id}/trend",
    response_model=dict,
    summary="Get compliance trend",
    description="Get compliance score trend over time for a channel",
)
async def get_compliance_trend(channel_id: str) -> dict:
    """
    Get compliance score trend over time for a channel.

    This endpoint lists all reports for a channel and extracts
    compliance scores to show trends over time.

    Args:
        channel_id: YouTube channel identifier

    Returns:
        Dict with trend data points and statistics

    Raises:
        HTTPException: If no reports found or fetch fails
    """
    from config.settings import settings
    from services.blob_storage import BlobStorageService

    logger.info(
        "api.trend.requested",
        extra={"channel_id": channel_id},
    )

    try:
        blob_service = BlobStorageService(settings)

        # List all reports for channel
        report_paths = await blob_service.list_reports_for_channel(channel_id)

        if not report_paths:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No reports found for channel {channel_id}",
            )

        # Fetch reports and extract scores
        trend_data = []
        scores = []

        for path in report_paths:
            try:
                report = await blob_service.get_report(path)

                trend_data.append({
                    "report_path": path,
                    "created_at": report.created_at.isoformat(),
                    "overall_score": report.overall_score,
                    "violations_count": report.violation_count,
                    "video_url": report.video_url,
                })
                scores.append(report.overall_score)

            except Exception as e:
                logger.warning(f"Failed to fetch report {path}: {e}")
                continue

        if not trend_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No valid reports found for channel {channel_id}",
            )

        # Sort by date
        trend_data.sort(key=lambda x: x["created_at"])

        # Calculate statistics
        avg_score = sum(scores) / len(scores) if scores else 0.0
        min_score = min(scores) if scores else 0.0
        max_score = max(scores) if scores else 0.0

        # Calculate trend direction
        if len(scores) >= 2:
            recent_avg = sum(scores[-3:]) / min(3, len(scores))
            older_avg = sum(scores[:-3]) / max(1, len(scores) - 3) if len(scores) > 3 else recent_avg
            trend_direction = "improving" if recent_avg > older_avg else "declining" if recent_avg < older_avg else "stable"
        else:
            trend_direction = "insufficient_data"

        response = {
            "channel_id": channel_id,
            "total_audits": len(trend_data),
            "average_score": round(avg_score, 2),
            "min_score": min_score,
            "max_score": max_score,
            "trend_direction": trend_direction,
            "data_points": trend_data,
        }

        logger.info(
            "api.trend.completed",
            extra={
                "channel_id": channel_id,
                "total_audits": len(trend_data),
                "average_score": avg_score,
            },
        )

        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "api.trend.failed",
            extra={"channel_id": channel_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch trend data: {str(e)}",
        )
