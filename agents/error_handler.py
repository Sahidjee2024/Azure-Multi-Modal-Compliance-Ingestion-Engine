"""
Error Handler Node for the Compliance Engine.

This LangGraph node handles errors that occur during the compliance audit
pipeline, logging errors, saving partial reports, and firing webhooks.

Node Flow:
1. Log error with full structlog context
2. Track exception with App Insights
3. Build partial ComplianceReport with error note
4. Upload partial report to Blob Storage
5. Fire webhook with failed status if configured
6. Clear state["error"] for clean graph termination

Usage:
    from agents.error_handler import error_handler_node

    state = await error_handler_node(state)
"""

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone

import httpx

from agents.state import ComplianceState, add_node_progress
from config.settings import settings
from models.compliance import ComplianceReport
from services.app_insights import AppInsightsService
from services.blob_storage import BlobStorageService

logger = logging.getLogger(__name__)

# Initialize services
blob_service = BlobStorageService(settings)
app_insights = AppInsightsService(settings)


# =============================================================================
# Error Handler Node
# =============================================================================


async def error_handler_node(state: ComplianceState) -> ComplianceState:
    """
    Handle errors in the compliance audit pipeline.

    This is the error handler node in the LangGraph workflow. It is invoked
    when any previous node sets state["error"]. This node ensures graceful
    failure with proper logging, partial report generation, and webhook notification.

    Args:
        state: Current compliance state with error set

    Returns:
        Updated state with error cleared and partial report (if possible)

    Raises:
        Exception: Re-raises if error handling itself fails
    """
    job_id = state.get("job_id", "unknown")
    video_url = state.get("video_url", "")
    error_message = state.get("error", "Unknown error")

    logger.error(
        "error_handler.invoked",
        extra={
            "job_id": job_id,
            "video_url": video_url,
            "error": error_message,
            "failed_node": _get_failed_node(state),
        },
    )

    # Add progress tracking
    state = add_node_progress(
        state,
        "error_handler",
        "running",
    )

    try:
        # Step 1: Track exception with App Insights
        logger.info("error_handler.tracking_exception")
        app_insights.track_exception(
            Exception(error_message),
            properties={
                "job_id": job_id,
                "video_url": video_url[:100] + "..." if len(video_url) > 100 else video_url,
                "failed_node": _get_failed_node(state),
            },
        )

        # Step 2: Build partial report
        logger.info("error_handler.building_partial_report")
        partial_report = _build_partial_report(state)

        # Step 3: Upload partial report to Blob Storage
        logger.info("error_handler.uploading_partial_report")
        channel_id = state.get("channel_id", "unknown_channel")
        video_id = state.get("video_id", "unknown_video")
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")

        blob_path = f"{channel_id}/{video_id}/{timestamp}_FAILED.json"

        try:
            report_url = await blob_service.upload_report(partial_report, blob_path)
            logger.info(
                "error_handler.partial_report_uploaded",
                extra={"report_url": report_url},
            )
        except Exception as upload_error:
            logger.error(
                "error_handler.report_upload_failed",
                extra={"error": str(upload_error)},
            )

        # Step 4: Fire webhook if configured
        webhook_url = state.get("webhook_url")
        if webhook_url:
            logger.info("error_handler.firing_webhook")
            await _fire_failed_webhook(webhook_url, partial_report, error_message)
            logger.info("error_handler.webhook_fired")

        # Step 5: Store partial report in state
        state["final_report"] = partial_report

        # Step 6: Clear error for clean graph termination
        error_message = state.pop("error", None)
        logger.info(
            "error_handler.error_cleared",
            extra={"job_id": job_id},
        )

        # Mark node as completed
        state = add_node_progress(state, "error_handler", "completed")

        logger.info(
            "error_handler.completed",
            extra={
                "job_id": job_id,
                "partial_report_generated": True,
                "webhook_fired": bool(webhook_url),
            },
        )

        return state

    except Exception as e:
        # Critical failure in error handler itself
        logger.exception(
            "error_handler.critical_failure",
            extra={
                "job_id": job_id,
                "original_error": error_message,
                "handler_error": str(e),
            },
        )

        # Track critical exception
        app_insights.track_exception(
            e,
            properties={
                "job_id": job_id,
                "node": "error_handler",
                "original_error": error_message,
            },
        )

        # Mark node as failed but don't re-raise
        # We want the graph to terminate cleanly
        state = add_node_progress(
            state,
            "error_handler",
            "failed",
            error_message=str(e),
        )

        # Still clear the original error to allow graph termination
        state.pop("error", None)

        return state


# =============================================================================
# Helper Functions
# =============================================================================


def _get_failed_node(state: ComplianceState) -> str:
    """
    Determine which node failed based on node_progress.

    Args:
        state: Current compliance state

    Returns:
        Name of the failed node or "unknown"
    """
    node_progress = state.get("node_progress", [])

    # Find the last node that was running or failed
    for progress in reversed(node_progress):
        if progress.get("status") == "failed":
            return progress.get("node_name", "unknown")
        if progress.get("status") == "running":
            return progress.get("node_name", "unknown")

    return "unknown"


def _build_partial_report(state: ComplianceState) -> ComplianceReport:
    """
    Build a partial compliance report for failed audits.

    Args:
        state: Current compliance state

    Returns:
        Partial ComplianceReport with error information
    """
    job_id = state.get("job_id", "unknown")
    video_url = state.get("video_url", "")
    error_message = state.get("error", "Unknown error")
    violation_reports = state.get("violation_reports", [])

    # Get partial insights if available
    video_insights = state.get("video_insights")
    total_segments = video_insights.transcript_count if video_insights else 0

    # Calculate partial score
    if violation_reports:
        segments_with_violations = sum(
            1 for v in violation_reports if v.violation_detected
        )
        clean_segments = total_segments - segments_with_violations
        overall_score = (clean_segments / total_segments * 100) if total_segments > 0 else 0.0
    else:
        overall_score = 0.0

    # Count violations by severity
    violations_by_severity = {
        "critical": 0,
        "warning": 0,
        "info": 0,
    }

    for report in violation_reports:
        if report.violation_detected:
            severity = report.severity
            if severity in violations_by_severity:
                violations_by_severity[severity] += 1

    # Find most violated rules
    from collections import Counter
    rule_counter = Counter(
        v.rule_reference for v in violation_reports if v.violation_detected
    )
    most_violated_rules = [rule for rule, _ in rule_counter.most_common(3)]

    # Create partial report
    now = datetime.now(timezone.utc)
    partial_report = ComplianceReport(
        job_id=job_id,
        video_url=video_url,
        overall_score=round(overall_score, 2),
        total_segments=total_segments,
        violations=violation_reports,
        violations_by_severity=violations_by_severity,  # type: ignore
        most_violated_rules=most_violated_rules,
        recommendations_summary=(
            f"Audit failed: {error_message}. "
            f"Partial results included if available. "
            f"Please review the error and retry if appropriate."
        ),
        processing_duration_seconds=0.0,
        created_at=now,
        report_version=now.isoformat(),
    )

    return partial_report


async def _fire_failed_webhook(
    webhook_url: str,
    report: ComplianceReport,
    error_message: str,
) -> None:
    """
    Fire webhook with failed audit payload.

    Signs the payload with HMAC-SHA256 using WEBHOOK_SECRET.

    Args:
        webhook_url: Webhook URL to POST to
        report: Partial compliance report
        error_message: Error message to include
    """
    try:
        # Build payload with status
        payload_dict = {
            "status": "failed",
            "job_id": report.job_id,
            "error": error_message,
            "partial_report": report.to_dict(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        payload = json.dumps(payload_dict, default=str)
        payload_bytes = payload.encode("utf-8")

        # Sign payload
        secret = settings.WEBHOOK_SECRET.encode("utf-8")
        signature = hmac.new(
            secret,
            payload_bytes,
            hashlib.sha256,
        ).hexdigest()

        # POST to webhook
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                webhook_url,
                content=payload_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-Compliance-Signature": f"sha256={signature}",
                    "X-Compliance-Status": "failed",
                },
            )

            logger.info(
                "error_handler.webhook_response",
                extra={
                    "status_code": response.status_code,
                    "webhook_url": webhook_url[:50] + "..." if len(webhook_url) > 50 else webhook_url,
                },
            )

    except Exception as e:
        logger.warning(f"Failed webhook firing failed: {e}")
