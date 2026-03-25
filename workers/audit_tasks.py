"""
Celery audit tasks for the Compliance Engine.

This module defines Celery tasks for running compliance audits asynchronously.
Tasks store progress updates in Redis for real-time status tracking.

Usage:
    from workers.audit_tasks import run_audit_task, run_batch_audit_task

    # Single audit
    result = run_audit_task.delay(job_id, request_dict)

    # Batch audit
    result = run_batch_audit_task.delay(batch_id, job_ids, requests_list)
"""

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis.asyncio as redis
from celery import Task

from workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# Redis client for status updates
_redis_client: redis.Redis | None = None


async def get_redis_client() -> redis.Redis:
    """Get or create Redis client."""
    global _redis_client
    if _redis_client is None:
        from config.settings import settings
        _redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


class AuditTask(Task):
    """Base class for audit tasks with common utilities."""

    _redis_client: redis.Redis | None = None

    async def _update_job_status(
        self,
        job_id: str,
        status: str,
        current_node: str | None = None,
        progress_pct: float = 0.0,
        error: str | None = None,
        report: dict | None = None,
    ) -> None:
        """
        Update job status in Redis.

        Args:
            job_id: Unique job identifier
            status: Job status (queued, processing, completed, failed, partial)
            current_node: Current LangGraph node name
            progress_pct: Progress percentage (0-100)
            error: Error message if failed
            report: Report dict if completed
        """
        client = await get_redis_client()

        status_data = {
            "job_id": job_id,
            "status": status,
            "current_node": current_node,
            "progress_pct": progress_pct,
            "error": error,
            "report": report,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }

        # Store as JSON with 1 hour expiry
        await client.setex(
            f"job:{job_id}",
            3600,  # 1 hour TTL
            json.dumps(status_data, default=str),
        )

        logger.info(
            "celery.job_status_updated",
            extra={
                "job_id": job_id,
                "status": status,
                "progress_pct": progress_pct,
            },
        )

    async def _get_job_status(self, job_id: str) -> dict | None:
        """
        Get job status from Redis.

        Args:
            job_id: Unique job identifier

        Returns:
            Job status dict or None
        """
        client = await get_redis_client()
        status_json = await client.get(f"job:{job_id}")

        if status_json:
            return json.loads(status_json)
        return None


@celery_app.task(
    bind=True,
    base=AuditTask,
    max_retries=2,
    name="workers.audit_tasks.run_audit_task",
)
def run_audit_task(self, job_id: str, request_dict: dict) -> dict:
    """
    Run a single compliance audit.

    This Celery task executes the full LangGraph compliance audit pipeline
    and stores progress updates in Redis.

    Args:
        job_id: Unique job identifier
        request_dict: AuditRequest as dictionary

    Returns:
        Serialized ComplianceReport dict

    Raises:
        Retry: On transient failures (max 2 retries)
    """
    import asyncio

    from models.audit import AuditRequest

    logger.info(
        "celery.audit_task.started",
        extra={"job_id": job_id},
    )

    async def _run_audit_async() -> dict:
        """Run the audit asynchronously."""
        from agents.graph import run_audit
        from models.audit import AuditRequest

        # Convert dict to AuditRequest
        request = AuditRequest(**request_dict)

        # Update status to processing
        await self.update_job_status(
            job_id,
            "processing",
            current_node="video_processor",
            progress_pct=0.0,
        )

        try:
            # Run the audit
            report = await run_audit(job_id, request)

            # Update status to completed
            await self.update_job_status(
                job_id,
                "completed",
                current_node=None,
                progress_pct=100.0,
                report=report.to_dict(),
            )

            logger.info(
                "celery.audit_task.completed",
                extra={
                    "job_id": job_id,
                    "compliance_score": report.overall_score,
                    "violations": report.violation_count,
                },
            )

            return report.to_dict()

        except Exception as e:
            logger.exception(
                "celery.audit_task.failed",
                extra={"job_id": job_id, "error": str(e)},
            )

            # Update status to failed
            await self.update_job_status(
                job_id,
                "failed",
                current_node=None,
                progress_pct=0.0,
                error=str(e),
            )

            # Retry on transient errors
            if _is_transient_error(e):
                raise self.retry(exc=e, countdown=60)

            raise

    # Run async function
    return asyncio.run(_run_audit_async())


@celery_app.task(
    bind=True,
    base=AuditTask,
    name="workers.audit_tasks.run_batch_audit_task",
)
def run_batch_audit_task(
    self,
    batch_id: str,
    job_ids: list[str],
    requests_list: list[dict],
) -> dict:
    """
    Run a batch of compliance audits.

    This Celery task dispatches individual audit tasks for each job
    and tracks aggregate batch status.

    Args:
        batch_id: Unique batch identifier
        job_ids: List of job IDs
        requests_list: List of AuditRequest dicts

    Returns:
        Batch status dict with job results
    """
    import asyncio

    logger.info(
        "celery.batch_task.started",
        extra={
            "batch_id": batch_id,
            "job_count": len(job_ids),
        },
    )

    async def _run_batch_async() -> dict:
        """Run the batch asynchronously."""
        from celery import group

        # Update batch status to processing
        client = await get_redis_client()
        await client.setex(
            f"batch:{batch_id}",
            3600,  # 1 hour TTL
            json.dumps({
                "batch_id": batch_id,
                "status": "processing",
                "job_ids": job_ids,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }),
        )

        # Dispatch individual tasks
        task_group = group(
            run_audit_task.s(job_id, request_dict)
            for job_id, request_dict in zip(job_ids, requests_list)
        )

        # Execute group and wait for results
        results = task_group.apply_async()

        # Wait for all tasks to complete
        job_results = []
        completed = 0
        failed = 0

        for i, result in enumerate(results):
            try:
                job_result = result.get(timeout=1800)  # 30 minute timeout per job
                job_results.append({
                    "job_id": job_ids[i],
                    "status": "completed",
                    "result": job_result,
                })
                completed += 1
            except Exception as e:
                logger.warning(
                    "celery.batch_task.job_failed",
                    extra={"job_id": job_ids[i], "error": str(e)},
                )
                job_results.append({
                    "job_id": job_ids[i],
                    "status": "failed",
                    "error": str(e),
                })
                failed += 1

        # Determine batch status
        if failed == 0:
            batch_status = "completed"
        elif completed == 0:
            batch_status = "failed"
        else:
            batch_status = "partial"

        # Update batch status
        await client.setex(
            f"batch:{batch_id}",
            3600,
            json.dumps({
                "batch_id": batch_id,
                "status": batch_status,
                "job_ids": job_ids,
                "job_results": job_results,
                "completed": completed,
                "failed": failed,
                "total": len(job_ids),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }),
        )

        logger.info(
            "celery.batch_task.completed",
            extra={
                "batch_id": batch_id,
                "completed": completed,
                "failed": failed,
                "total": len(job_ids),
            },
        )

        return {
            "batch_id": batch_id,
            "status": batch_status,
            "job_results": job_results,
        }

    # Run async function
    return asyncio.run(_run_batch_async())


def _is_transient_error(error: Exception) -> bool:
    """
    Determine if an error is transient and should be retried.

    Args:
        error: Exception instance

    Returns:
        True if the error is transient
    """
    transient_error_types = (
        ConnectionError,
        TimeoutError,
    )

    transient_messages = [
        "timeout",
        "connection",
        "temporary",
        "retry",
    ]

    if isinstance(error, transient_error_types):
        return True

    error_msg = str(error).lower()
    return any(msg in error_msg for msg in transient_messages)


# Optional: Cleanup task for old jobs
@celery_app.task(
    name="workers.audit_tasks.cleanup_old_jobs",
)
def cleanup_old_jobs() -> int:
    """
    Clean up old job statuses from Redis.

    This task removes job status entries older than 1 hour.

    Returns:
        Number of jobs cleaned up
    """
    import asyncio

    async def _cleanup_async() -> int:
        """Clean up asynchronously."""
        client = await get_redis_client()

        # Find all job keys
        cleaned = 0
        async for key in client.scan_iter("job:*"):
            # Delete (they have 1 hour TTL, so this is just extra cleanup)
            await client.delete(key)
            cleaned += 1

        logger.info(
            "celery.cleanup.completed",
            extra={"cleaned_count": cleaned},
        )

        return cleaned

    return asyncio.run(_cleanup_async())
