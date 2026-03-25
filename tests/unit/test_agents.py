"""
Unit tests for LangGraph agent nodes.

This module contains smoke tests for each agent node to verify
they import correctly and have the expected interface.

Run with:
    uv run pytest tests/unit/test_agents.py -v
"""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from agents.state import ComplianceState, NodeProgress


class TestStateDefinitions:
    """Test state TypedDict definitions."""

    def test_compliance_state_has_required_fields(self):
        """Test ComplianceState has all required fields."""
        # Create a minimal valid state
        state: ComplianceState = {
            "job_id": "job_123",
            "video_url": "https://youtube.com/watch?v=test",
            "video_insights": None,
            "compliance_chunks": [],
            "retrieved_rules": {},
            "violation_reports": [],
            "final_report": None,
            "error": None,
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
        }

        assert state["job_id"] == "job_123"
        assert state["video_url"] is not None
        assert isinstance(state["violation_reports"], list)

    def test_node_progress_structure(self):
        """Test NodeProgress TypedDict structure."""
        progress: NodeProgress = {
            "node_name": "video_processor",
            "started_at": "2024-03-24T10:30:00Z",
            "completed_at": "2024-03-24T10:32:00Z",
            "status": "completed",
        }

        assert progress["node_name"] == "video_processor"
        assert progress["status"] == "completed"


class TestVideoProcessorNode:
    """Tests for video_processor node."""

    @pytest.mark.asyncio
    async def test_video_processor_imports(self):
        """Test that video_processor node imports correctly."""
        from agents.video_processor import video_processor_node
        assert callable(video_processor_node)

    @pytest.mark.asyncio
    async def test_video_processor_node_signature(self):
        """Test video_processor node has correct signature."""
        from agents.video_processor import video_processor_node
        import inspect

        sig = inspect.signature(video_processor_node)
        params = list(sig.parameters.keys())

        assert "state" in params


class TestRAGWorkflowNode:
    """Tests for rag_workflow node."""

    @pytest.mark.asyncio
    async def test_rag_workflow_imports(self):
        """Test that rag_workflow node imports correctly."""
        from agents.rag_workflow import rag_workflow_node
        assert callable(rag_workflow_node)

    @pytest.mark.asyncio
    async def test_rag_workflow_node_signature(self):
        """Test rag_workflow node has correct signature."""
        from agents.rag_workflow import rag_workflow_node
        import inspect

        sig = inspect.signature(rag_workflow_node)
        params = list(sig.parameters.keys())

        assert "state" in params


class TestRetrievalEngineNode:
    """Tests for retrieval_engine node."""

    @pytest.mark.asyncio
    async def test_retrieval_engine_imports(self):
        """Test that retrieval_engine node imports correctly."""
        from agents.retrieval_engine import retrieval_engine_node
        assert callable(retrieval_engine_node)

    @pytest.mark.asyncio
    async def test_retrieval_engine_node_signature(self):
        """Test retrieval_engine node has correct signature."""
        from agents.retrieval_engine import retrieval_engine_node
        import inspect

        sig = inspect.signature(retrieval_engine_node)
        params = list(sig.parameters.keys())

        assert "state" in params


class TestComplianceAuditorNode:
    """Tests for compliance_auditor node."""

    @pytest.mark.asyncio
    async def test_compliance_auditor_imports(self):
        """Test that compliance_auditor node imports correctly."""
        from agents.compliance_auditor import compliance_auditor_node
        assert callable(compliance_auditor_node)

    @pytest.mark.asyncio
    async def test_compliance_auditor_node_signature(self):
        """Test compliance_auditor node has correct signature."""
        from agents.compliance_auditor import compliance_auditor_node
        import inspect

        sig = inspect.signature(compliance_auditor_node)
        params = list(sig.parameters.keys())

        assert "state" in params


class TestErrorHandlerNode:
    """Tests for error_handler node."""

    @pytest.mark.asyncio
    async def test_error_handler_imports(self):
        """Test that error_handler node imports correctly."""
        from agents.error_handler import error_handler_node
        assert callable(error_handler_node)

    @pytest.mark.asyncio
    async def test_error_handler_node_signature(self):
        """Test error_handler node has correct signature."""
        from agents.error_handler import error_handler_node
        import inspect

        sig = inspect.signature(error_handler_node)
        params = list(sig.parameters.keys())

        assert "state" in params


class TestGraph:
    """Tests for LangGraph graph construction."""

    def test_graph_imports(self):
        """Test that graph module imports correctly."""
        from agents.graph import compliance_graph, run_audit, route_on_error
        assert compliance_graph is not None
        assert callable(run_audit)
        assert callable(route_on_error)

    def test_route_on_error_function(self):
        """Test route_on_error routing logic."""
        from agents.graph import route_on_error

        # Test with error
        state_with_error = {"error": "Something went wrong"}
        assert route_on_error(state_with_error) == "error"

        # Test without error
        state_ok = {"error": None}
        assert route_on_error(state_ok) == "ok"

        # Test with missing error key
        state_no_key = {}
        assert route_on_error(state_no_key) == "ok"

    def test_add_node_progress_helper(self):
        """Test add_node_progress helper function."""
        from agents.graph import add_node_progress
        from datetime import datetime, timezone

        state: ComplianceState = {
            "job_id": "job_123",
            "video_url": "https://youtube.com/watch?v=test",
            "video_insights": None,
            "compliance_chunks": [],
            "retrieved_rules": {},
            "violation_reports": [],
            "final_report": None,
            "error": None,
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
        }

        # Add running progress
        state = add_node_progress(state, "video_processor", "running")
        assert len(state["node_progress"]) == 1
        assert state["node_progress"][0]["status"] == "running"

        # Update to completed
        state = add_node_progress(state, "video_processor", "completed")
        assert len(state["node_progress"]) == 1
        assert state["node_progress"][0]["status"] == "completed"
        assert state["node_progress"][0]["completed_at"] is not None


class TestAgentNodesIntegration:
    """Integration tests for agent nodes with mocked services."""

    @pytest.mark.asyncio
    async def test_video_processor_node_with_error(self):
        """Test video_processor node handles errors gracefully."""
        from agents.video_processor import video_processor_node

        state: ComplianceState = {
            "job_id": "job_test",
            "video_url": "https://youtube.com/watch?v=invalid",
            "video_insights": None,
            "compliance_chunks": [],
            "retrieved_rules": {},
            "violation_reports": [],
            "final_report": None,
            "error": None,
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
        }

        # Mock services to raise error
        with patch("agents.video_processor._extract_video_metadata") as mock_extract:
            mock_extract.side_effect = Exception("Metadata extraction failed")

            result = await video_processor_node(state)

            # Should set error in state
            assert result["error"] is not None
            assert "Metadata extraction failed" in result["error"]

    @pytest.mark.asyncio
    async def test_error_handler_node(self):
        """Test error_handler node processes errors correctly."""
        from agents.error_handler import error_handler_node

        state: ComplianceState = {
            "job_id": "job_test",
            "video_url": "https://youtube.com/watch?v=test",
            "video_insights": None,
            "compliance_chunks": [],
            "retrieved_rules": {},
            "violation_reports": [],
            "final_report": None,
            "error": "Test error from previous node",
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
        }

        # Mock services
        with patch("agents.error_handler.blob_service"), \
             patch("agents.error_handler.app_insights"):

            result = await error_handler_node(state)

            # Error should be cleared
            assert result.get("error") is None

            # Should have partial report
            assert result.get("final_report") is not None

    @pytest.mark.asyncio
    async def test_compliance_auditor_node_aggregation(self):
        """Test compliance_auditor node aggregates reports correctly."""
        from agents.compliance_auditor import compliance_auditor_node
        from models.compliance import ViolationReport
        from models.video import VideoInsights, TranscriptSegment

        # Create state with mock insights
        state: ComplianceState = {
            "job_id": "job_test",
            "video_url": "https://youtube.com/watch?v=test",
            "video_insights": VideoInsights(
                video_id="test_video",
                duration_seconds=300,
                language="en",
                transcript=[
                    TranscriptSegment(
                        segment_id="seg_1",
                        text="Test transcript segment 1",
                        start_time="00:00:00",
                        end_time="00:00:30",
                        confidence=0.95,
                    ),
                    TranscriptSegment(
                        segment_id="seg_2",
                        text="Test transcript segment 2",
                        start_time="00:00:30",
                        end_time="00:01:00",
                        confidence=0.95,
                    ),
                ],
                ocr_blocks=[],
                key_phrases=[],
                named_entities=[],
            ),
            "compliance_chunks": [],
            "retrieved_rules": {
                "window_0_1": [],
            },
            "violation_reports": [],
            "final_report": None,
            "error": None,
            "cost_estimate": None,
            "webhook_url": None,
            "node_progress": [],
        }

        # Mock OpenAI service to return no violations
        with patch("agents.compliance_auditor.openai_service") as mock_openai:
            mock_openai.audit_segment = AsyncMock(return_value=ViolationReport(
                segment_id="window_0_1",
                timestamp_start="00:00:00",
                timestamp_end="00:01:00",
                violation_detected=False,
                violation_type="None",
                severity="info",
                rule_reference="N/A",
                evidence="No violations detected",
                recommendation="None",
            ))
            mock_openai.summarize_violations = AsyncMock(return_value="No violations")

            # Mock blob service
            with patch("agents.compliance_auditor.blob_service"):
                result = await compliance_auditor_node(state)

                # Should have final report
                assert result.get("final_report") is not None
                assert result["final_report"].overall_score == 100.0
