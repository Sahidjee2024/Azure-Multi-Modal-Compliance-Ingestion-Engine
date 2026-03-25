"""
Integration tests for the Video Processor node.

This module tests the video_processor_node with mocked Azure services.

Tests:
    - test_video_processor_extracts_metadata
    - test_video_processor_handles_duration_limit
    - test_video_processor_stores_insights
    - test_video_processor_sets_error_on_failure
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from agents.state import ComplianceState
from agents.video_processor import video_processor_node
from models.video import VideoInsights


@pytest.fixture
def sample_state() -> ComplianceState:
    """Create a sample ComplianceState for testing."""
    return {
        "job_id": "test_job_123",
        "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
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
            }
        ],
        ocr_blocks=[],
        key_phrases=["product", "demonstration"],
        named_entities=["Product Corp"],
    )


@pytest.mark.asyncio
async def test_video_processor_extracts_metadata(
    sample_state: ComplianceState,
) -> None:
    """Test that video processor extracts metadata correctly."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
    ) as mock_submit:
        mock_submit.return_value = "test_indexer_video_id"

        with patch(
            "agents.video_processor.video_indexer_service.poll_until_processed",
            new_callable=AsyncMock,
        ) as mock_poll:
            mock_poll.return_value = None

            with patch(
                "agents.video_processor.video_indexer_service.get_insights",
                new_callable=AsyncMock,
            ) as mock_get_insights:
                mock_get_insights.return_value = VideoInsights(
                    video_id="test_video_id",
                    duration_seconds=120,
                    language="en-US",
                    transcript=[],
                    ocr_blocks=[],
                    key_phrases=[],
                    named_entities=[],
                )

                with patch(
                    "agents.video_processor.blob_service.upload_video",
                    new_callable=AsyncMock,
                ) as mock_upload:
                    mock_upload.return_value = "https://fake.blob.core.windows.net/test?sas=token"

                    with patch(
                        "agents.video_processor.blob_service.delete_blob",
                        new_callable=AsyncMock,
                    ):
                        # Run the node
                        result = await video_processor_node(sample_state)

                        # Assert video insights were stored
                        assert result["video_insights"] is not None
                        assert result["video_insights"].video_id == "test_video_id"
                        assert result["error"] is None


@pytest.mark.asyncio
async def test_video_processor_handles_duration_limit(
    sample_state: ComplianceState,
) -> None:
    """Test that video processor rejects videos exceeding duration limit."""
    # Create mock metadata with excessive duration
    mock_metadata = {
        "duration": 7200,  # 120 minutes (exceeds 60 min limit)
        "id": "test_video_id",
        "channel_id": "test_channel",
        "title": "Test Video",
    }

    with patch(
        "agents.video_processor.get_video_metadata",
        new_callable=AsyncMock,
    ) as mock_metadata:
        mock_metadata.return_value = mock_metadata

        # Run the node
        result = await video_processor_node(sample_state)

        # Assert error was set
        assert result["error"] is not None
        assert "duration" in result["error"].lower()


@pytest.mark.asyncio
async def test_video_processor_stores_insights(
    sample_state: ComplianceState,
    mock_video_insights: VideoInsights,
) -> None:
    """Test that video processor stores video insights in state."""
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
                        # Run the node
                        result = await video_processor_node(sample_state)

                        # Assert insights were stored
                        assert result["video_insights"] is not None
                        assert (
                            result["video_insights"].video_id == "test_video_id"
                        )
                        assert len(result["video_insights"].transcript) > 0
                        assert result["error"] is None


@pytest.mark.asyncio
async def test_video_processor_sets_error_on_failure(
    sample_state: ComplianceState,
) -> None:
    """Test that video processor sets error on failure."""
    with patch(
        "agents.video_processor.video_indexer_service.submit_video",
        new_callable=AsyncMock,
        side_effect=Exception("Upload failed"),
    ):
        # Run the node
        result = await video_processor_node(sample_state)

        # Assert error was set
        assert result["error"] is not None
        assert "Upload failed" in result["error"]
        assert result["video_insights"] is None


@pytest.mark.asyncio
async def test_video_processor_tracks_app_insights(
    sample_state: ComplianceState,
    mock_video_insights: VideoInsights,
) -> None:
    """Test that video processor tracks metrics with App Insights."""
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
                            "agents.video_processor.app_insights.track_metric",
                        ) as mock_track_metric:
                            # Run the node
                            await video_processor_node(sample_state)

                            # Assert metrics were tracked
                            assert mock_track_metric.called


# Helper function for mocking metadata extraction
async def get_video_metadata(url: str) -> dict:
    """Mock function for extracting video metadata."""
    return {
        "duration": 120,
        "id": "test_video_id",
        "channel_id": "test_channel",
        "title": "Test Video",
    }
