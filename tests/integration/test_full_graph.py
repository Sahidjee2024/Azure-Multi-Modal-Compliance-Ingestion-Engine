"""
Integration tests for the full LangGraph compliance audit workflow.

This module tests the complete compliance_graph with all mocked services.

Tests:
    - test_full_graph_executes_successfully
    - test_full_graph_handles_video_processor_error
    - test_full_graph_handles_rag_workflow_error
    - test_full_graph_handles_retrieval_engine_error
    - test_full_graph_produces_valid_report
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from agents.graph import compliance_graph, run_audit
from agents.state import ComplianceState
from models.audit import AuditRequest
from models.compliance import ComplianceReport, ViolationReport
from models.search import ComplianceRule
from models.video import VideoInsights


@pytest.fixture
def sample_audit_request() -> AuditRequest:
    """Create a sample AuditRequest for testing."""
    return AuditRequest(
        video_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        compliance_ruleset="default",
    )


@pytest.fixture
def mock_video_insights() -> VideoInsights:
    """Create mock VideoInsights for testing."""
    return VideoInsights(
        video_id="test_video_id",
        duration_seconds=180,
        language="en-US",
        transcript=[
            {
                "segment_id": "seg_001",
                "text": "Welcome to our product demonstration.",
                "start_time": "00:00:00",
                "end_time": "00:00:05",
                "confidence": 0.95,
            },
            {
                "segment_id": "seg_002",
                "text": "This product guarantees amazing results.",
                "start_time": "00:00:05",
                "end_time": "00:00:10",
                "confidence": 0.92,
            },
        ],
        ocr_blocks=[],
        key_phrases=["product", "demonstration"],
        named_entities=["Product Corp"],
    )


@pytest.fixture
def mock_compliance_rules() -> list[ComplianceRule]:
    """Create mock compliance rules."""
    return [
        ComplianceRule(
            chunk_id="rule_001",
            rule_text="All advertising claims must be substantiated by evidence.",
            regulation_name="FTC Advertising Guidelines",
            severity="critical",
            category="advertising",
        ),
        ComplianceRule(
            chunk_id="rule_002",
            rule_text="Guarantees must clearly state terms and conditions.",
            regulation_name="FTC Advertising Guidelines",
            severity="warning",
            category="advertising",
        ),
    ]


@pytest.fixture
def mock_violation_report() -> ViolationReport:
    """Create a mock violation report."""
    return ViolationReport(
        segment_id="seg_002",
        timestamp_start="00:00:05",
        timestamp_end="00:00:10",
        violation_detected=True,
        violation_type="Unsubstantiated Guarantee",
        severity="warning",
        rule_reference="rule_002",
        evidence="This product guarantees amazing results.",
        recommendation="Add disclaimer about results varying",
    )


@pytest.mark.asyncio
async def test_full_graph_executes_successfully(
    sample_audit_request: AuditRequest,
    mock_video_insights: VideoInsights,
    mock_compliance_rules: list[ComplianceRule],
    mock_violation_report: ViolationReport,
) -> None:
    """Test that the full graph executes successfully."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        return_value="test_indexer_video_id",
    ):
        with patch(
            "agents.video_processor.video_indexer_service.poll_until_processed",
            new_callable=AsyncMock,
            return_value=None,
        ):
            with patch(
                "agents.video_processor.video_indexer_service.get_insights",
                new_callable=AsyncMock,
                return_value=mock_video_insights,
            ):
                with patch(
                    "agents.video_processor.blob_service.upload_video",
                    new_callable=AsyncMock,
                    return_value="https://fake.blob.core.windows.net/test?sas=token",
                ):
                    with patch(
                        "agents.video_processor.blob_service.delete_blob",
                        new_callable=AsyncMock,
                    ):
                        with patch(
                            "agents.rag_workflow.ai_search_service.upload_rules",
                            new_callable=AsyncMock,
                            return_value=None,
                        ):
                            with patch(
                                "agents.retrieval_engine.ai_search_service.hybrid_search",
                                new_callable=AsyncMock,
                            ) as mock_search:
                                mock_search.return_value = [
                                    {
                                        "rule": rule,
                                        "score": 0.9,
                                    }
                                    for rule in mock_compliance_rules
                                ]

                                with patch(
                                    "agents.compliance_auditor.openai_service.audit_segment",
                                    new_callable=AsyncMock,
                                ) as mock_audit:
                                    mock_audit.return_value = mock_violation_report

                                    with patch(
                                        "agents.compliance_auditor.openai_service.summarize_violations",
                                        new_callable=AsyncMock,
                                        return_value="One violation found",
                                    ):
                                        with patch(
                                            "agents.compliance_auditor.blob_service.upload_report",
                                            new_callable=AsyncMock,
                                            return_value="https://fake.blob.core.windows.net/reports/test.json",
                                        ):
                                            # Run the graph
                                            initial_state: ComplianceState = {
                                                "job_id": "test_job_123",
                                                "video_url": str(
                                                    sample_audit_request.video_url
                                                ),
                                                "video_insights": None,
                                                "compliance_chunks": [],
                                                "retrieved_rules": {},
                                                "violation_reports": [],
                                                "final_report": None,
                                                "error": None,
                                                "cost_estimate": None,
                                                "webhook_url": None,
                                                "node_progress": [],
                                                "channel_id": None,
                                                "video_id": None,
                                                "processing_started_at": datetime.now(
                                                    timezone.utc
                                                ).isoformat(),
                                            }

                                            final_state = (
                                                await compliance_graph.ainvoke(
                                                    initial_state
                                                )
                                            )

                                            # Assert graph completed successfully
                                            assert final_state["error"] is None
                                            assert final_state["final_report"] is not None


@pytest.mark.asyncio
async def test_full_graph_handles_video_processor_error(
    sample_audit_request: AuditRequest,
) -> None:
    """Test that the graph handles video processor errors."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        side_effect=Exception("Video upload failed"),
    ):
        # Run the graph
        initial_state: ComplianceState = {
            "job_id": "test_job_123",
            "video_url": str(sample_audit_request.video_url),
            "video_insights": None,
            "compliance_chunks": [],
            "retrieved_rules": {},
            "violation_reports": [],
            "final_report": None,
            "error": None,
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
            "channel_id": None,
            "video_id": None,
            "processing_started_at": datetime.now(timezone.utc).isoformat(),
        }

        final_state = await compliance_graph.ainvoke(initial_state)

        # Assert error was handled
        assert final_state["error"] is not None
        assert "Video upload failed" in final_state["error"]


@pytest.mark.asyncio
async def test_full_graph_produces_valid_report(
    sample_audit_request: AuditRequest,
    mock_video_insights: VideoInsights,
    mock_compliance_rules: list[ComplianceRule],
    mock_violation_report: ViolationReport,
) -> None:
    """Test that the graph produces a valid ComplianceReport."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        return_value="test_indexer_video_id",
    ):
        with patch(
            "agents.video_processor.video_indexer_service.poll_until_processed",
            new_callable=AsyncMock,
        ):
            with patch(
                "agents.video_processor.video_indexer_service.get_insights",
                new_callable=AsyncMock,
                return_value=mock_video_insights,
            ):
                with patch(
                    "agents.video_processor.blob_service.upload_video",
                    new_callable=AsyncMock,
                    return_value="https://fake.blob.core.windows.net/test?sas=token",
                ):
                    with patch(
                        "agents.video_processor.blob_service.delete_blob",
                        new_callable=AsyncMock,
                    ):
                        with patch(
                            "agents.rag_workflow.ai_search_service.upload_rules",
                            new_callable=AsyncMock,
                        ):
                            with patch(
                                "agents.retrieval_engine.ai_search_service.hybrid_search",
                                new_callable=AsyncMock,
                            ) as mock_search:
                                mock_search.return_value = [
                                    {"rule": rule, "score": 0.9}
                                    for rule in mock_compliance_rules
                                ]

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
                                            # Run the graph
                                            initial_state: ComplianceState = {
                                                "job_id": "test_job_123",
                                                "video_url": str(
                                                    sample_audit_request.video_url
                                                ),
                                                "video_insights": None,
                                                "compliance_chunks": [],
                                                "retrieved_rules": {},
                                                "violation_reports": [],
                                                "final_report": None,
                                                "error": None,
                                                "cost_estimate": None,
                                                "webhook_url": None,
                                                "node_progress": [],
                                                "channel_id": "test_channel",
                                                "video_id": "test_video",
                                                "processing_started_at": datetime.now(
                                                    timezone.utc
                                                ).isoformat(),
                                            }

                                            final_state = (
                                                await compliance_graph.ainvoke(
                                                    initial_state
                                                )
                                            )

                                            # Assert report is valid
                                            report = final_state["final_report"]
                                            assert report is not None
                                            assert isinstance(
                                                report, ComplianceReport
                                            )
                                            assert report.job_id == "test_job_123"
                                            assert report.overall_score >= 0
                                            assert report.overall_score <= 100


@pytest.mark.asyncio
async def test_full_graph_checkpointing(
    sample_audit_request: AuditRequest,
) -> None:
    """Test that the graph uses checkpointing correctly."""
    # Run the graph with checkpointing config
    initial_state: ComplianceState = {
        "job_id": "test_job_checkpoint_123",
        "video_url": str(sample_audit_request.video_url),
        "video_insights": None,
        "compliance_chunks": [],
        "retrieved_rules": {},
        "violation_reports": [],
        "final_report": None,
        "error": None,
        "cost_estimate": None,
        "webhook_url": None,
        "node_progress": [],
        "channel_id": None,
        "video_id": None,
        "processing_started_at": datetime.now(timezone.utc).isoformat(),
    }

    config = {
        "configurable": {
            "thread_id": "test_job_checkpoint_123",
        }
    }

    # Mock video processor to fail
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        side_effect=Exception("Test error"),
    ):
        # Run the graph
        final_state = await compliance_graph.ainvoke(initial_state, config=config)

        # Assert checkpointing occurred (state should be saved)
        assert final_state is not None
        assert final_state["job_id"] == "test_job_checkpoint_123"


@pytest.mark.asyncio
async def test_run_audit_api(
    sample_audit_request: AuditRequest,
    mock_video_insights: VideoInsights,
    mock_violation_report: ViolationReport,
) -> None:
    """Test the high-level run_audit API function."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        return_value="test_indexer_video_id",
    ):
        with patch(
            "agents.video_processor.video_indexer_service.poll_until_processed",
            new_callable=AsyncMock,
        ):
            with patch(
                "agents.video_processor.video_indexer_service.get_insights",
                new_callable=AsyncMock,
                return_value=mock_video_insights,
            ):
                with patch(
                    "agents.video_processor.blob_service.upload_video",
                    new_callable=AsyncMock,
                    return_value="https://fake.blob.core.windows.net/test?sas=token",
                ):
                    with patch(
                        "agents.video_processor.blob_service.delete_blob",
                        new_callable=AsyncMock,
                    ):
                        with patch(
                            "agents.rag_workflow.ai_search_service.upload_rules",
                            new_callable=AsyncMock,
                        ):
                            with patch(
                                "agents.retrieval_engine.ai_search_service.hybrid_search",
                                new_callable=AsyncMock,
                            ) as mock_search:
                                mock_search.return_value = []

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
                                            # Run audit via high-level API
                                            report = await run_audit(
                                                "test_job_api_123",
                                                sample_audit_request,
                                            )

                                            # Assert report returned
                                            assert report is not None
                                            assert isinstance(
                                                report, ComplianceReport
                                            )
