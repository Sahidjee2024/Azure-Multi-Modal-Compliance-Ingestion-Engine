"""
Compliance Auditor Node for the Compliance Engine.

This LangGraph node performs parallel GPT-4o analysis on video segments
to detect compliance violations and generates the final aggregated report.

Node Flow:
1. Build audit tasks from retrieved_rules (window_id, segment_text, rules)
2. Parallel GPT-4o calls with asyncio.gather + Semaphore
3. Aggregate ViolationReport results into ComplianceReport
4. Calculate overall_score, violations_by_severity, most_violated_rules
5. Generate recommendations_summary via GPT-4o
6. Track App Insights metrics
7. Save report to Blob Storage
8. Fire webhook if configured

Usage:
    from agents.compliance_auditor import compliance_auditor_node

    state = await compliance_auditor_node(state)
"""

import asyncio
import hashlib
import hmac
import json
import logging
from datetime import datetime, timezone

import httpx
from collections import Counter

from agents.state import ComplianceState, add_node_progress
from config.settings import settings
from models.audit import CostEstimate
from models.compliance import ComplianceReport, ViolationReport
from models.search import ComplianceRule
from services.app_insights import AppInsightsService
from services.azure_openai import AzureOpenAIService
from services.blob_storage import BlobStorageService

logger = logging.getLogger(__name__)

# Initialize services
openai_service = AzureOpenAIService(settings)
blob_service = BlobStorageService(settings)
app_insights = AppInsightsService(settings)

# Cost constants (approximate Azure OpenAI pricing)
EMBEDDING_COST_PER_1K_TOKENS = 0.0001
GPT4O_INPUT_COST_PER_1K_TOKENS = 0.005
GPT4O_OUTPUT_COST_PER_1K_TOKENS = 0.015


# =============================================================================
# Compliance Auditor Node
# =============================================================================


async def compliance_auditor_node(state: ComplianceState) -> ComplianceState:
    """
    Analyze video segments for compliance violations using GPT-4o.

    This is Node 4 in the LangGraph compliance audit pipeline. It performs
    parallel compliance analysis and generates the final aggregated report.

    Args:
        state: Current compliance state with retrieved_rules

    Returns:
        Updated state with final_report populated

    Raises:
        Exception: Sets state["error"] on failure
    """
    job_id = state.get("job_id", "unknown")
    video_url = state.get("video_url", "")

    logger.info(
        "compliance_auditor.started",
        extra={"job_id": job_id},
    )

    # Add progress tracking
    state = add_node_progress(state, "compliance_auditor", "running")

    start_time = datetime.now(timezone.utc)

    try:
        # Step 1: Build audit tasks
        logger.info("compliance_auditor.task_building_started")
        audit_tasks = _build_audit_tasks(state)

        logger.info(
            "compliance_auditor.task_building_completed",
            extra={"task_count": len(audit_tasks)},
        )

        # Step 2: Parallel GPT-4o analysis
        logger.info("compliance_auditor.analysis_started")
        semaphore = asyncio.Semaphore(settings.MAX_PARALLEL_SEGMENT_WORKERS)

        analysis_tasks = [
            _analyze_segment(task, semaphore)
            for task in audit_tasks
        ]

        results = await asyncio.gather(*analysis_tasks, return_exceptions=True)

        # Process results
        violation_reports: list[ViolationReport] = []
        successful_analyses = 0
        failed_analyses = 0

        for result in results:
            if isinstance(result, Exception):
                failed_analyses += 1
                logger.warning(f"Segment analysis failed: {result}")
            else:
                violation_reports.append(result)
                successful_analyses += 1

        logger.info(
            "compliance_auditor.analysis_completed",
            extra={
                "successful": successful_analyses,
                "failed": failed_analyses,
            },
        )

        # Step 3: Aggregate into ComplianceReport
        logger.info("compliance_auditor.report_aggregation_started")
        video_insights = state.get("video_insights")
        total_segments = video_insights.transcript_count if video_insights else len(audit_tasks)

        compliance_report = _aggregate_report(
            job_id=job_id,
            video_url=video_url,
            violation_reports=violation_reports,
            total_segments=total_segments,
        )

        logger.info(
            "compliance_auditor.report_aggregation_completed",
            extra={
                "overall_score": compliance_report.overall_score,
                "violation_count": compliance_report.violation_count,
            },
        )

        # Step 4: Generate recommendations summary
        logger.info("compliance_auditor.recommendations_generation_started")
        if violation_reports:
            recommendations = await openai_service.summarize_violations(violation_reports)
        else:
            recommendations = "No compliance violations detected. The video is fully compliant."

        compliance_report.recommendations_summary = recommendations

        # Step 5: Set processing duration
        end_time = datetime.now(timezone.utc)
        compliance_report.processing_duration_seconds = (end_time - start_time).total_seconds()

        # Set report version for versioning
        compliance_report.report_version = end_time.isoformat()

        state["violation_reports"] = violation_reports
        state["final_report"] = compliance_report

        logger.info(
            "compliance_auditor.report_generated",
            extra={
                "job_id": job_id,
                "overall_score": compliance_report.overall_score,
                "violations": len(violation_reports),
            },
        )

        # Step 6: Track App Insights metrics
        logger.info("compliance_auditor.metrics_tracking_started")
        
        # Calculate estimated cost from cost_estimate in state
        cost_estimate = state.get("cost_estimate")
        estimated_tokens = cost_estimate.estimated_tokens if cost_estimate else 0
        estimated_cost = cost_estimate.estimated_usd if cost_estimate else 0.0
        
        _track_audit_metrics(
            job_id=job_id,
            report=compliance_report,
            duration_seconds=compliance_report.processing_duration_seconds,
            estimated_tokens=estimated_tokens,
            estimated_cost=estimated_cost,
        )

        # Step 7: Save report to Blob Storage
        logger.info("compliance_auditor.blob_upload_started")
        channel_id = state.get("channel_id", "unknown_channel")
        video_id = state.get("video_id", "unknown_video")
        timestamp = end_time.strftime("%Y-%m-%dT%H-%M-%S")

        blob_path = f"{channel_id}/{video_id}/{timestamp}.json"
        report_url = await blob_service.upload_report(compliance_report, blob_path)

        logger.info(
            "compliance_auditor.blob_upload_completed",
            extra={"report_url": report_url},
        )

        # Step 8: Fire webhook if configured
        webhook_url = state.get("webhook_url")
        if webhook_url:
            logger.info("compliance_auditor.webhook_firing_started")
            await _fire_webhook(webhook_url, compliance_report)
            logger.info("compliance_auditor.webhook_firing_completed")

        # Mark node as completed
        state = add_node_progress(state, "compliance_auditor", "completed")

        logger.info(
            "compliance_auditor.completed",
            extra={
                "job_id": job_id,
                "compliance_score": compliance_report.overall_score,
                "processing_duration": compliance_report.processing_duration_seconds,
            },
        )

        return state

    except Exception as e:
        logger.exception(
            "compliance_auditor.failed",
            extra={
                "job_id": job_id,
                "error": str(e),
            },
        )

        # Track exception
        app_insights.track_exception(
            e,
            properties={
                "job_id": job_id,
                "node": "compliance_auditor",
            },
        )

        # Mark node as failed
        state = add_node_progress(
            state, "compliance_auditor", "failed", error_message=str(e)
        )

        # Set error in state
        state["error"] = f"Compliance auditor failed: {str(e)}"

        return state


# =============================================================================
# Helper Functions
# =============================================================================


def _build_audit_tasks(state: ComplianceState) -> list[dict]:
    """
    Build audit tasks from retrieved rules.

    Args:
        state: Current compliance state

    Returns:
        List of audit task dicts
    """
    tasks = []
    video_insights = state.get("video_insights")
    retrieved_rules = state.get("retrieved_rules", {})

    if not video_insights:
        return tasks

    # Create tasks for each window
    for window_id, rules in retrieved_rules.items():
        # Get segments in this window
        window_parts = window_id.split("_")
        if len(window_parts) >= 3:
            try:
                start_idx = int(window_parts[1])
                end_idx = int(window_parts[2])
                segments = video_insights.transcript[start_idx:end_idx + 1]

                if segments:
                    # Combine segment text
                    combined_text = " ".join(seg.text for seg in segments)
                    timestamp_start = segments[0].start_time
                    timestamp_end = segments[-1].end_time

                    tasks.append({
                        "window_id": window_id,
                        "segment_text": combined_text,
                        "rules": rules,
                        "timestamp_start": timestamp_start,
                        "timestamp_end": timestamp_end,
                        "segment_ids": [seg.segment_id for seg in segments],
                    })
            except (ValueError, IndexError):
                logger.warning(f"Invalid window_id format: {window_id}")
                continue

    return tasks


async def _analyze_segment(
    task: dict,
    semaphore: asyncio.Semaphore,
) -> ViolationReport:
    """
    Analyze a single segment for compliance violations.

    Args:
        task: Audit task dict
        semaphore: Concurrency limiter

    Returns:
        ViolationReport instance
    """
    async with semaphore:
        segment_id = task["window_id"]
        segment_text = task["segment_text"]
        rules = task["rules"]
        timestamp_start = task.get("timestamp_start", "00:00:00")
        timestamp_end = task.get("timestamp_end", "00:00:30")

        try:
            violation_report = await openai_service.audit_segment(
                segment_text=segment_text,
                rules=rules,
                segment_id=segment_id,
                timestamp_start=timestamp_start,
                timestamp_end=timestamp_end,
            )

            logger.debug(
                "compliance_auditor.segment_analyzed",
                extra={
                    "segment_id": segment_id,
                    "violation_detected": violation_report.violation_detected,
                    "severity": violation_report.severity,
                },
            )

            return violation_report

        except Exception as e:
            logger.warning(f"Analysis failed for segment {segment_id}: {e}")
            # Return a default "no violation" report
            return ViolationReport(
                segment_id=segment_id,
                timestamp_start=timestamp_start,
                timestamp_end=timestamp_end,
                violation_detected=False,
                violation_type="None",
                severity="info",
                rule_reference="N/A",
                evidence="Analysis failed - unable to determine compliance",
                recommendation="Manual review recommended due to analysis error",
            )


def _aggregate_report(
    job_id: str,
    video_url: str,
    violation_reports: list[ViolationReport],
    total_segments: int,
) -> ComplianceReport:
    """
    Aggregate individual violation reports into a final ComplianceReport.

    Args:
        job_id: Unique job identifier
        video_url: YouTube URL of the audited video
        violation_reports: List of violation reports
        total_segments: Total number of segments analyzed

    Returns:
        Aggregated ComplianceReport
    """
    # Calculate overall score (% of clean segments)
    segments_with_violations = sum(
        1 for v in violation_reports if v.violation_detected
    )
    clean_segments = total_segments - segments_with_violations
    overall_score = (clean_segments / total_segments * 100) if total_segments > 0 else 100.0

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
    rule_counter = Counter(
        v.rule_reference for v in violation_reports if v.violation_detected
    )
    most_violated_rules = [rule for rule, _ in rule_counter.most_common(3)]

    # Create the report
    report = ComplianceReport(
        job_id=job_id,
        video_url=video_url,
        overall_score=round(overall_score, 2),
        total_segments=total_segments,
        violations=violation_reports,
        violations_by_severity=violations_by_severity,  # type: ignore
        most_violated_rules=most_violated_rules,
        recommendations_summary="",  # Will be filled by GPT-4o
        processing_duration_seconds=0.0,  # Will be filled later
        created_at=datetime.now(timezone.utc),
        report_version="",  # Will be filled later
    )

    return report


def _track_audit_metrics(
    job_id: str,
    report: ComplianceReport,
    duration_seconds: float,
    estimated_tokens: int = 0,
    estimated_cost: float = 0.0,
) -> None:
    """
    Track audit metrics to App Insights.

    Args:
        job_id: Unique job identifier
        report: Compliance report
        duration_seconds: Processing duration in seconds
        estimated_tokens: Estimated tokens used
        estimated_cost: Estimated cost in USD
    """
    # Track audit completion with all metrics
    app_insights.track_audit_completed(
        job_id=job_id,
        duration_ms=duration_seconds * 1000,
        violations_count=report.violation_count,
        compliance_score=report.overall_score,
        tokens_used=estimated_tokens,
        cost_usd=estimated_cost,
    )

    # Track violation count
    app_insights.track_metric(
        AppInsightsService.METRIC_AUDIT_VIOLATIONS_COUNT,
        report.violation_count,
        {"job_id": job_id},
    )

    # Track compliance score
    app_insights.track_metric(
        AppInsightsService.METRIC_AUDIT_COMPLIANCE_SCORE,
        report.overall_score,
        {"job_id": job_id},
    )

    # Track cost to App Insights
    if estimated_cost > 0:
        app_insights.track_metric(
            AppInsightsService.METRIC_AUDIT_COST_USD,
            estimated_cost,
            {"job_id": job_id},
        )

        # Update Redis daily spend tracker
        _update_daily_spend(estimated_cost)


def _update_daily_spend(cost: float) -> None:
    """
    Update daily spend tracker in Redis.

    Args:
        cost: Cost to add to today's spend
    """
    import asyncio
    import redis.asyncio as redis

    from config.settings import settings

    async def _update():
        try:
            redis_client = redis.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
            )

            today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            await redis_client.incrbyfloat(f"daily_spend:{today}", cost)

            await redis_client.close()
        except Exception as e:
            logger.warning(f"Failed to update daily spend: {e}")

    # Run async in background
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            loop.create_task(_update())
        else:
            asyncio.run(_update())
    except Exception as e:
        logger.warning(f"Failed to schedule daily spend update: {e}")


async def _fire_webhook(
    webhook_url: str,
    report: ComplianceReport,
) -> None:
    """
    Fire webhook with compliance report payload.

    Signs the payload with HMAC-SHA256 using WEBHOOK_SECRET.

    Args:
        webhook_url: Webhook URL to POST to
        report: Compliance report to send
    """
    try:
        # Serialize report
        payload = json.dumps(report.to_dict(), default=str)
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
                },
            )

            logger.info(
                "compliance_auditor.webhook_response",
                extra={
                    "status_code": response.status_code,
                    "webhook_url": webhook_url[:50] + "..." if len(webhook_url) > 50 else webhook_url,
                },
            )

    except Exception as e:
        logger.warning(f"Webhook firing failed: {e}")
