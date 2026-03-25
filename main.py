#!/usr/bin/env python3
"""
CLI entry point for the Azure Multi-Modal Compliance Ingestion Engine.

This script provides a command-line interface for running compliance audits
directly without using the FastAPI + Celery workflow.

Usage:
    uv run main.py --url <youtube_url> [--ruleset default] [--estimate-only]

Examples:
    # Run a full audit
    uv run main.py --url "https://youtube.com/watch?v=xyz"

    # Get cost estimate only
    uv run main.py --url "https://youtube.com/watch?v=xyz" --estimate-only

    # Specify ruleset
    uv run main.py --url "https://youtube.com/watch?v=xyz" --ruleset financial
"""

import argparse
import asyncio
import json
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import structlog
import yt_dlp
from langchain_community.utils.user_agent import get_user_agent

from config.logging import setup_logging
from config.settings import settings
from models.audit import AuditRequest, CostEstimate

# Setup logging
setup_logging()
log = structlog.get_logger(__name__)
logger = logging.getLogger(__name__)


# =============================================================================
# CLI Argument Parser
# =============================================================================


def parse_args() -> argparse.Namespace:
    """
    Parse command-line arguments.

    Returns:
        Parsed arguments namespace
    """
    parser = argparse.ArgumentParser(
        description="Azure Multi-Modal Compliance Ingestion Engine - CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run main.py --url "https://youtube.com/watch?v=xyz"
  uv run main.py --url "https://youtube.com/watch?v=xyz" --estimate-only
  uv run main.py --url "https://youtube.com/watch?v=xyz" --ruleset financial
        """,
    )

    parser.add_argument(
        "--url",
        type=str,
        required=True,
        help="YouTube URL of the video to audit",
    )

    parser.add_argument(
        "--ruleset",
        type=str,
        default="default",
        help="Compliance ruleset to apply (default: default)",
    )

    parser.add_argument(
        "--estimate-only",
        action="store_true",
        help="Only estimate cost, don't run the audit",
    )

    parser.add_argument(
        "--output-dir",
        type=str,
        default="./reports",
        help="Directory to save reports (default: ./reports)",
    )

    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose (debug) logging",
    )

    return parser.parse_args()


# =============================================================================
# Main Functions
# =============================================================================


async def estimate_cost(video_url: str) -> CostEstimate:
    """
    Estimate the cost of auditing a video.

    Args:
        video_url: YouTube URL

    Returns:
        CostEstimate instance
    """
    log.info("cli.estimate.started", video_url=video_url)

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
                info = ydl.extract_info(video_url, download=False)
                return info.get("duration", 0)
        except yt_dlp.utils.DownloadError as e:
            raise Exception(f"Failed to extract video metadata: {e}")

    # Run in executor
    loop = asyncio.get_event_loop()
    duration_seconds = await loop.run_in_executor(None, _extract_duration)

    if duration_seconds <= 0:
        raise ValueError("Could not determine video duration")

    # Calculate estimate
    duration_minutes = int(duration_seconds / 60) + 1  # Round up
    estimate = CostEstimate.from_video_duration(duration_minutes)

    log.info(
        "cli.estimate.completed",
        duration_minutes=duration_minutes,
        estimated_usd=estimate.estimated_usd,
    )

    return estimate


async def run_audit_cli(
    job_id: str,
    request: AuditRequest,
    output_dir: str,
) -> dict:
    """
    Run a compliance audit via CLI.

    Args:
        job_id: Unique job identifier
        request: Audit request
        output_dir: Directory to save reports

    Returns:
        Report dict
    """
    log.info(
        "cli.audit.started",
        job_id=job_id,
        video_url=str(request.video_url),
        ruleset=request.compliance_ruleset,
    )

    # Import here to avoid circular imports
    from agents.graph import run_audit

    try:
        # Run the audit
        report = await run_audit(job_id, request)

        # Save report locally
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        report_file = output_path / f"{job_id}_report.json"
        with open(report_file, "w") as f:
            json.dump(report.to_dict(), f, indent=2, default=str)

        log.info(
            "cli.audit.completed",
            job_id=job_id,
            compliance_score=report.overall_score,
            violations=report.violation_count,
            report_path=str(report_file),
        )

        # Print summary
        print_summary(report)

        return report.to_dict()

    except Exception as e:
        log.exception(
            "cli.audit.failed",
            job_id=job_id,
            error=str(e),
        )
        raise


def print_summary(report: "ComplianceReport") -> None:  # type: ignore[name-defined]
    """
    Print a summary of the compliance report to console.

    Args:
        report: Compliance report instance
    """
    from models.compliance import ComplianceReport  # noqa: F401

    print("\n" + "=" * 60)
    print("COMPLIANCE AUDIT REPORT")
    print("=" * 60)
    print(f"Job ID:          {report.job_id}")
    print(f"Video URL:       {report.video_url}")
    print(f"Date:            {report.created_at.strftime('%Y-%m-%d %H:%M:%S')}")
    print("-" * 60)
    print(f"Compliance Score: {report.overall_score:.1f}%")
    print(f"Total Segments:   {report.total_segments}")
    print(f"Clean Segments:   {report.clean_segments}")
    print(f"Violations:       {report.violation_count}")
    print("-" * 60)
    print("Violations by Severity:")
    for severity, count in report.violations_by_severity.items():
        print(f"  {severity.capitalize():12} {count}")
    print("-" * 60)

    if report.most_violated_rules:
        print("Most Violated Rules:")
        for rule in report.most_violated_rules:
            print(f"  - {rule}")
        print("-" * 60)

    print("Recommendations Summary:")
    print(f"  {report.recommendations_summary[:200]}...")
    print("=" * 60)

    if report.violations:
        print("\nDetailed Violations:")
        for i, v in enumerate(report.violations[:5], 1):
            if v.violation_detected:
                print(f"\n  {i}. [{v.severity.upper()}] {v.violation_type}")
                print(f"     Time: {v.timestamp_start} - {v.timestamp_end}")
                print(f"     Rule: {v.rule_reference}")
                print(f"     Evidence: {v.evidence[:100]}...")

        if len(report.violations) > 5:
            print(f"\n  ... and {len(report.violations) - 5} more violations")

    print("\n")


# =============================================================================
# Main Entry Point
# =============================================================================


def main() -> int:
    """
    Main CLI entry point.

    Returns:
        Exit code (0 for success, 1 for error)
    """
    args = parse_args()

    # Set log level if verbose
    if args.verbose:
        import logging
        logging.getLogger().setLevel(logging.DEBUG)

    try:
        if args.estimate_only:
            # Estimate only mode
            print(f"\nEstimating cost for: {args.url}")
            estimate = asyncio.run(estimate_cost(args.url))

            print("\n" + "=" * 60)
            print("COST ESTIMATE")
            print("=" * 60)
            print(f"Estimated Duration: {estimate.estimated_duration_minutes} minutes")
            print(f"Estimated Tokens:   {estimate.estimated_tokens:,}")
            print(f"Estimated Cost:     ${estimate.estimated_usd:.4f} USD")
            print("-" * 60)
            print("Cost Breakdown:")
            for component, cost in estimate.breakdown.items():
                print(f"  {component.capitalize():15} ${cost:.4f}")
            print("=" * 60)
            print("\nNote: This is an estimate. Actual costs may vary.")
            print("Run without --estimate-only to perform the full audit.\n")

            return 0

        else:
            # Full audit mode
            job_id = f"job_{uuid.uuid4().hex[:12]}"

            request = AuditRequest(
                video_url=args.url,
                compliance_ruleset=args.ruleset,
            )

            print(f"\nStarting compliance audit...")
            print(f"Job ID: {job_id}")
            print(f"Video: {args.url}")
            print(f"Ruleset: {args.ruleset}")
            print("-" * 60)

            # Run the audit
            asyncio.run(run_audit_cli(job_id, request, args.output_dir))

            return 0

    except KeyboardInterrupt:
        print("\n\nAudit cancelled by user.")
        return 1

    except Exception as e:
        logger.exception(f"CLI error: {e}")
        print(f"\nError: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
