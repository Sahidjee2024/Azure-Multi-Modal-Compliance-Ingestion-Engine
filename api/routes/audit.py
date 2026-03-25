"""
Audit API routes for the Compliance Engine.

This module defines the FastAPI endpoints for:
- POST /audit - Submit a single audit job
- GET /audit/{job_id} - Get audit job status
- GET /audit/estimate - Get cost estimate without running audit
- POST /audit/batch - Submit batch audit jobs
- GET /audit/batch/{batch_id} - Get batch audit status

Usage:
    from fastapi import FastAPI
    from api.routes.audit import router

    app = FastAPI()
    app.include_router(router, prefix="/audit", tags=["audit"])
"""

import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import HttpUrl

from models.audit import AuditJob, AuditRequest, AuditStatus, BatchAuditRequest, CostEstimate

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "",
    response_model=dict,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit audit job",
    description="Submit a single video for compliance audit",
)
async def submit_audit(request: AuditRequest) -> dict:
    """
    Submit a single video for compliance audit.

    This endpoint validates the audit request and enqueues it for processing
    via Celery. Returns immediately with a job_id for status tracking.

    Args:
        request: Audit request with video URL and configuration

    Returns:
        Dict with job_id and initial status

    Raises:
        HTTPException: If request validation fails or queue is unavailable
    """
    job_id = f"job_{uuid.uuid4().hex[:12]}"

    logger.info(
        "api.audit.submitted",
        extra={
            "job_id": job_id,
            "video_url": str(request.video_url),
            "ruleset": request.compliance_ruleset,
        },
    )

    try:
        # Enqueue Celery task
        from workers.audit_tasks import run_audit_task

        task = run_audit_task.delay(job_id, request.to_dict())

        logger.info(
            "api.audit.queued",
            extra={
                "job_id": job_id,
                "celery_task_id": task.id,
            },
        )

        return {
            "job_id": job_id,
            "status": AuditStatus.QUEUED.value,
            "message": "Audit job queued successfully",
        }

    except Exception as e:
        logger.exception(
            "api.audit.queue_failed",
            extra={"job_id": job_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to queue audit job: {str(e)}",
        )


@router.get(
    "/{job_id}",
    response_model=AuditJob,
    summary="Get audit status",
    description="Get the current status of an audit job",
)
async def get_audit_status(job_id: str) -> AuditJob:
    """
    Get the current status of an audit job.

    This endpoint reads the job status from Redis and returns
    the current progress, status, and results (if completed).

    Args:
        job_id: Unique job identifier

    Returns:
        AuditJob with current status and results

    Raises:
        HTTPException: If job not found (404)
    """
    import asyncio
    import json

    import redis.asyncio as redis

    from config.settings import settings

    try:
        # Connect to Redis
        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )

        # Get job status
        status_json = await redis_client.get(f"job:{job_id}")

        if not status_json:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Job {job_id} not found",
            )

        status_data = json.loads(status_json)

        # Build AuditJob
        audit_job = AuditJob(
            job_id=status_data.get("job_id", job_id),
            status=AuditStatus(status_data.get("status", "unknown")),
            current_node=status_data.get("current_node"),
            progress_pct=status_data.get("progress_pct", 0.0),
            created_at=datetime.fromisoformat(status_data.get("created_at", datetime.now(timezone.utc).isoformat())),
            completed_at=(
                datetime.fromisoformat(status_data.get("completed_at"))
                if status_data.get("completed_at")
                else None
            ),
            report=status_data.get("report"),
            error_message=status_data.get("error"),
            cost_estimate=status_data.get("cost_estimate"),
        )

        await redis_client.close()

        return audit_job

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "api.audit.status_fetch_failed",
            extra={"job_id": job_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch job status: {str(e)}",
        )


@router.get(
    "/estimate",
    response_model=CostEstimate,
    summary="Get cost estimate",
    description="Get estimated cost for auditing a video without running the audit",
)
async def get_cost_estimate(video_url: HttpUrl = Query(...)) -> CostEstimate:
    """
    Get estimated cost for auditing a video without running the audit.

    This endpoint fetches video metadata via yt-dlp and calculates
    estimated processing costs based on video duration.

    Args:
        video_url: YouTube URL to estimate

    Returns:
        CostEstimate with breakdown

    Raises:
        HTTPException: If metadata fetch fails
    """
    import asyncio

    import yt_dlp
    from langchain_community.utils.user_agent import get_user_agent

    logger.info(
        "api.estimate.requested",
        extra={"video_url": str(video_url)},
    )

    def _extract_duration() -> int:
        """Extract video duration via yt-dlp."""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "user_agent": get_user_agent(),
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(str(video_url), download=False)
                return info.get("duration", 0)
        except yt_dlp.utils.DownloadError as e:
            raise Exception(f"Failed to extract video metadata: {e}")

    try:
        # Run in executor
        loop = asyncio.get_event_loop()
        duration_seconds = await loop.run_in_executor(None, _extract_duration)

        if duration_seconds <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Could not determine video duration",
            )

        # Calculate estimate
        duration_minutes = int(duration_seconds / 60) + 1  # Round up
        estimate = CostEstimate.from_video_duration(duration_minutes)

        logger.info(
            "api.estimate.calculated",
            extra={
                "duration_minutes": duration_minutes,
                "estimated_usd": estimate.estimated_usd,
            },
        )

        return estimate

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "api.estimate.failed",
            extra={"error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to calculate estimate: {str(e)}",
        )


@router.post(
    "/batch",
    response_model=dict,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit batch audit",
    description="Submit multiple videos for compliance audit in a single request",
)
async def submit_batch_audit(request: BatchAuditRequest) -> dict:
    """
    Submit multiple videos for compliance audit in a single request.

    This endpoint creates individual audit jobs for each video URL
    and returns a batch_id for tracking all jobs together.

    Args:
        request: Batch audit request with multiple video URLs

    Returns:
        Dict with batch_id and list of job_ids

    Raises:
        HTTPException: If request validation fails or queue is unavailable
    """
    batch_id = f"batch_{uuid.uuid4().hex[:12]}"
    job_ids = []
    requests_list = []

    logger.info(
        "api.batch.submitted",
        extra={
            "batch_id": batch_id,
            "video_count": len(request.video_urls),
            "ruleset": request.compliance_ruleset,
        },
    )

    try:
        # Create individual audit requests
        for video_url in request.video_urls:
            job_id = f"job_{uuid.uuid4().hex[:12]}"
            job_ids.append(job_id)

            audit_request = AuditRequest(
                video_url=video_url,
                compliance_ruleset=request.compliance_ruleset,
                webhook_url=request.webhook_url,
            )
            requests_list.append(audit_request.to_dict())

        # Enqueue batch Celery task
        from workers.audit_tasks import run_batch_audit_task

        task = run_batch_audit_task.delay(
            batch_id,
            job_ids,
            requests_list,
        )

        logger.info(
            "api.batch.queued",
            extra={
                "batch_id": batch_id,
                "celery_task_id": task.id,
                "job_count": len(job_ids),
            },
        )

        return {
            "batch_id": batch_id,
            "job_ids": job_ids,
            "status": "queued",
            "message": f"Batch audit queued with {len(job_ids)} jobs",
        }

    except Exception as e:
        logger.exception(
            "api.batch.queue_failed",
            extra={"batch_id": batch_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to queue batch audit: {str(e)}",
        )


@router.get(
    "/batch/{batch_id}",
    response_model=dict,
    summary="Get batch status",
    description="Get the aggregate status of all jobs in a batch",
)
async def get_batch_status(batch_id: str) -> dict:
    """
    Get the aggregate status of all jobs in a batch.

    This endpoint reads the batch status from Redis and returns
    the status of all individual jobs in the batch.

    Args:
        batch_id: Unique batch identifier

    Returns:
        Dict with batch status and job results

    Raises:
        HTTPException: If batch not found (404)
    """
    import asyncio
    import json

    import redis.asyncio as redis

    from config.settings import settings

    try:
        # Connect to Redis
        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )

        # Get batch status
        status_json = await redis_client.get(f"batch:{batch_id}")

        if not status_json:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Batch {batch_id} not found",
            )

        batch_data = json.loads(status_json)

        await redis_client.close()

        return batch_data

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(
            "api.batch.status_fetch_failed",
            extra={"batch_id": batch_id, "error": str(e)},
        )

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch batch status: {str(e)}",
        )
