"""
Integration tests for the Compliance Auditor node.

This module tests the compliance_auditor_node with mocked GPT-4o calls.

Tests:
    - test_compliance_auditor_aggregates_violations
    - test_compliance_auditor_calculates_score_correctly
    - test_compliance_auditor_handles_zero_violations
    - test_compliance_auditor_handles_all_critical
    - test_compliance_auditor_tracks_metrics
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from agents.compliance_auditor import compliance_auditor_node
from agents.state import ComplianceState
from models.compliance import ComplianceReport, Severity, ViolationReport
from models.search import ComplianceRule


@pytest.fixture
def sample_state_with_rules() -> ComplianceState:
    """Create a sample ComplianceState with retrieved rules."""
    return {
        "job_id": "test_job_123",
        "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "video_insights": None,
        "compliance_chunks": [],
        "retrieved_rules": {
            "window_001": [
                ComplianceRule(
                    chunk_id="rule_001",
                    rule_text="All advertising claims must be substantiated.",
                    regulation_name="FTC Guidelines",
                    severity="critical",
                    category="advertising",
                )
            ],
            "window_002": [
                ComplianceRule(
                    chunk_id="rule_002",
                    rule_text="Financial promotions must include risk warnings.",
                    regulation_name="FCA Rules",
                    severity="warning",
                    category="financial",
                )
            ],
        },
        "violation_reports": [],
        "final_report": None,
        "error": None,
        "cost_estimate": None,
        "webhook_url": None,
        "node_progress": [],
        "channel_id": "test_channel_123",
        "video_id": "test_video_456",
        "processing_started_at": datetime.now(timezone.utc).isoformat(),
    }


@pytest.fixture
def mock_violation_report() -> ViolationReport:
    """Create a mock violation report."""
    return ViolationReport(
        segment_id="seg_001",
        timestamp_start="00:00:05",
        timestamp_end="00:00:10",
        violation_detected=True,
        violation_type="Unsubstantiated Claim",
        severity="critical",
        rule_reference="rule_001",
        evidence="We guarantee 100% results!",
        recommendation="Add disclaimer about results varying",
    )


@pytest.fixture
def mock_clean_report() -> ViolationReport:
    """Create a mock clean (no violation) report."""
    return ViolationReport(
        segment_id="seg_002",
        timestamp_start="00:00:10",
        timestamp_end="00:00:15",
        violation_detected=False,
        violation_type="None",
        severity="none",
        rule_reference="N/A",
        evidence="",
        recommendation="",
    )


@pytest.mark.asyncio
async def test_compliance_auditor_aggregates_violations(
    sample_state_with_rules: ComplianceState,
    mock_violation_report: ViolationReport,
) -> None:
    """Test that compliance auditor correctly aggregates violations."""
    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        new_callable=AsyncMock,
    ) as mock_audit:
        mock_audit.return_value = mock_violation_report

        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
        ) as mock_summarize:
            mock_summarize.return_value = "Multiple violations detected"

            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
            ) as mock_upload:
                mock_upload.return_value = "https://fake.blob.core.windows.net/reports/test.json"

                # Run the node
                result = await compliance_auditor_node(sample_state_with_rules)

                # Assert final report was generated
                assert result["final_report"] is not None
                assert isinstance(result["final_report"], ComplianceReport)

                # Assert violations were aggregated
                assert len(result["final_report"].violations) > 0
                assert result["error"] is None


@pytest.mark.asyncio
async def test_compliance_auditor_calculates_score_correctly(
    sample_state_with_rules: ComplianceState,
    mock_violation_report: ViolationReport,
    mock_clean_report: ViolationReport,
) -> None:
    """Test that compliance auditor calculates overall score correctly."""
    # Return one violation and one clean report
    call_count = {"value": 0}

    async def mock_audit_side_effect(*args, **kwargs):
        call_count["value"] += 1
        if call_count["value"] == 1:
            return mock_violation_report
        return mock_clean_report

    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        side_effect=mock_audit_side_effect,
    ):
        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
            return_value="Summary",
        ):
            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
                return_value="https://fake.blob.core.windows.net/reports/test.json",
            ):
                # Run the node
                result = await compliance_auditor_node(sample_state_with_rules)

                # Assert score is 50% (1 clean out of 2)
                assert result["final_report"] is not None
                assert result["final_report"].overall_score == 50.0


@pytest.mark.asyncio
async def test_compliance_auditor_handles_zero_violations(
    sample_state_with_rules: ComplianceState,
    mock_clean_report: ViolationReport,
) -> None:
    """Test that compliance auditor handles zero violations correctly."""
    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        new_callable=AsyncMock,
    ) as mock_audit:
        mock_audit.return_value = mock_clean_report

        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
            return_value="No violations detected",
        ):
            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
                return_value="https://fake.blob.core.windows.net/reports/test.json",
            ):
                # Run the node
                result = await compliance_auditor_node(sample_state_with_rules)

                # Assert score is 100%
                assert result["final_report"] is not None
                assert result["final_report"].overall_score == 100.0

                # Assert no violations
                violations = [
                    v for v in result["final_report"].violations
                    if v.violation_detected
                ]
                assert len(violations) == 0


@pytest.mark.asyncio
async def test_compliance_auditor_handles_all_critical(
    sample_state_with_rules: ComplianceState,
    mock_violation_report: ViolationReport,
) -> None:
    """Test that compliance auditor handles all critical violations."""
    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        new_callable=AsyncMock,
    ) as mock_audit:
        mock_audit.return_value = mock_violation_report

        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
            return_value="Critical violations found",
        ):
            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
                return_value="https://fake.blob.core.windows.net/reports/test.json",
            ):
                # Run the node
                result = await compliance_auditor_node(sample_state_with_rules)

                # Assert score is 0%
                assert result["final_report"] is not None
                assert result["final_report"].overall_score == 0.0

                # Assert all violations are critical
                assert result["final_report"].violations_by_severity.get(
                    Severity.CRITICAL, 0
                ) > 0


@pytest.mark.asyncio
async def test_compliance_auditor_tracks_metrics(
    sample_state_with_rules: ComplianceState,
    mock_violation_report: ViolationReport,
) -> None:
    """Test that compliance auditor tracks metrics with App Insights."""
    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        new_callable=AsyncMock,
    ) as mock_audit:
        mock_audit.return_value = mock_violation_report

        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
            return_value="Summary",
        ):
            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
                return_value="https://fake.blob.core.windows.net/reports/test.json",
            ):
                with patch(
                    "agents.compliance_auditor.app_insights.track_metric",
                ) as mock_track_metric:
                    # Run the node
                    await compliance_auditor_node(sample_state_with_rules)

                    # Assert metrics were tracked
                    assert mock_track_metric.called


@pytest.mark.asyncio
async def test_compliance_auditor_sets_error_on_failure(
    sample_state_with_rules: ComplianceState,
) -> None:
    """Test that compliance auditor sets error on failure."""
    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        new_callable=AsyncMock,
        side_effect=Exception("GPT-4o call failed"),
    ):
        # Run the node
        result = await compliance_auditor_node(sample_state_with_rules)

        # Assert error was set
        assert result["error"] is not None
        assert "GPT-4o call failed" in result["error"]


@pytest.mark.asyncio
async def test_compliance_auditor_violations_by_severity(
    sample_state_with_rules: ComplianceState,
) -> None:
    """Test that compliance auditor correctly counts violations by severity."""
    # Create reports with different severities
    reports = [
        ViolationReport(
            segment_id=f"seg_{i}",
            timestamp_start="00:00:00",
            timestamp_end="00:00:05",
            violation_detected=True,
            violation_type="Test",
            severity=severity,
            rule_reference="rule_001",
            evidence="Test evidence",
            recommendation="Test recommendation",
        )
        for i, severity in enumerate(["critical", "warning", "info", "critical"])
    ]

    call_count = {"value": 0}

    async def mock_audit_side_effect(*args, **kwargs):
        call_count["value"] += 1
        return reports[call_count["value"] - 1]

    with patch(
        "agents.compliance_auditor.openai_service.audit_segment",
        side_effect=mock_audit_side_effect,
    ):
        with patch(
            "agents.compliance_auditor.openai_service.summarize_violations",
            new_callable=AsyncMock,
            return_value="Summary",
        ):
            with patch(
                "agents.compliance_auditor.blob_service.upload_report",
                new_callable=AsyncMock,
                return_value="https://fake.blob.core.windows.net/reports/test.json",
            ):
                # Run the node
                result = await compliance_auditor_node(sample_state_with_rules)

                # Assert severity counts
                assert result["final_report"] is not None
                assert result["final_report"].violations_by_severity.get(
                    Severity.CRITICAL, 0
                ) == 2
                assert result["final_report"].violations_by_severity.get(
                    Severity.WARNING, 0
                ) == 1
                assert result["final_report"].violations_by_severity.get(
                    Severity.INFO, 0
                ) == 1
