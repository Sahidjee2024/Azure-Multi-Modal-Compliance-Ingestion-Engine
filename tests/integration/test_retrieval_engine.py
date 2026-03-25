"""
Integration tests for the Retrieval Engine node.

This module tests the retrieval_engine_node with mocked Azure AI Search.

Tests:
    - test_retrieval_engine_creates_windows
    - test_retrieval_engine_retrieves_rules
    - test_retrieval_engine_handles_empty_transcript
    - test_retrieval_engine_concurrent_search
"""

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest

from agents.retrieval_engine import retrieval_engine_node
from agents.state import ComplianceState
from models.search import ComplianceRule, SearchResult
from models.video import VideoInsights


@pytest.fixture
def sample_state_with_insights() -> ComplianceState:
    """Create a sample ComplianceState with video insights."""
    return {
        "job_id": "test_job_123",
        "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "video_insights": VideoInsights(
            video_id="test_video_id",
            duration_seconds=180,
            language="en-US",
            transcript=[
                {
                    "segment_id": "seg_001",
                    "text": "This product is amazing and works great!",
                    "start_time": "00:00:00",
                    "end_time": "00:00:05",
                    "confidence": 0.95,
                },
                {
                    "segment_id": "seg_002",
                    "text": "We guarantee 100% satisfaction or money back.",
                    "start_time": "00:00:05",
                    "end_time": "00:00:10",
                    "confidence": 0.92,
                },
                {
                    "segment_id": "seg_003",
                    "text": "Results may vary depending on usage.",
                    "start_time": "00:00:10",
                    "end_time": "00:00:15",
                    "confidence": 0.88,
                },
                {
                    "segment_id": "seg_004",
                    "text": "Contact us for more information.",
                    "start_time": "00:00:15",
                    "end_time": "00:00:20",
                    "confidence": 0.90,
                },
                {
                    "segment_id": "seg_005",
                    "text": "Thank you for watching!",
                    "start_time": "00:00:20",
                    "end_time": "00:00:25",
                    "confidence": 0.97,
                },
            ],
            ocr_blocks=[],
            key_phrases=["product", "satisfaction", "guarantee"],
            named_entities=["Product Corp"],
        ),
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
def mock_search_results() -> list[SearchResult]:
    """Create mock search results."""
    return [
        SearchResult(
            rule=ComplianceRule(
                chunk_id="rule_001",
                rule_text="All advertising claims must be substantiated by evidence.",
                regulation_name="FTC Advertising Guidelines",
                severity="critical",
                category="advertising",
            ),
            score=0.95,
            highlights=["<em>advertising claims</em> must be substantiated"],
            semantic_answer=None,
        ),
        SearchResult(
            rule=ComplianceRule(
                chunk_id="rule_002",
                rule_text="Guarantees must clearly state terms and conditions.",
                regulation_name="FTC Advertising Guidelines",
                severity="warning",
                category="advertising",
            ),
            score=0.88,
            highlights=["<em>Guarantees</em> must clearly state"],
            semantic_answer=None,
        ),
        SearchResult(
            rule=ComplianceRule(
                chunk_id="rule_003",
                rule_text="Disclaimers must be clear and conspicuous.",
                regulation_name="FTC Advertising Guidelines",
                severity="info",
                category="advertising",
            ),
            score=0.82,
            highlights=["<em>Disclaimers</em> must be clear"],
            semantic_answer=None,
        ),
    ]


@pytest.mark.asyncio
async def test_retrieval_engine_creates_windows(
    sample_state_with_insights: ComplianceState,
) -> None:
    """Test that retrieval engine creates sliding windows correctly."""
    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        new_callable=AsyncMock,
    ) as mock_search:
        mock_search.return_value = []

        # Run the node
        result = await retrieval_engine_node(sample_state_with_insights)

        # Assert retrieved_rules has multiple windows
        assert "retrieved_rules" in result
        assert len(result["retrieved_rules"]) > 0


@pytest.mark.asyncio
async def test_retrieval_engine_retrieves_rules(
    sample_state_with_insights: ComplianceState,
    mock_search_results: list[SearchResult],
) -> None:
    """Test that retrieval engine retrieves rules for each window."""
    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        new_callable=AsyncMock,
    ) as mock_search:
        mock_search.return_value = mock_search_results

        # Run the node
        result = await retrieval_engine_node(sample_state_with_insights)

        # Assert rules were retrieved for all windows
        assert "retrieved_rules" in result
        assert len(result["retrieved_rules"]) > 0

        # Check structure of retrieved rules
        for window_id, rules in result["retrieved_rules"].items():
            assert isinstance(rules, list)
            assert len(rules) > 0


@pytest.mark.asyncio
async def test_retrieval_engine_handles_empty_transcript(
    sample_state: ComplianceState,
) -> None:
    """Test that retrieval engine handles empty transcript gracefully."""
    # Create state with empty transcript
    empty_state = sample_state.copy()
    empty_state["video_insights"] = VideoInsights(
        video_id="test_video_id",
        duration_seconds=0,
        language="en-US",
        transcript=[],
        ocr_blocks=[],
        key_phrases=[],
        named_entities=[],
    )

    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        new_callable=AsyncMock,
    ) as mock_search:
        mock_search.return_value = []

        # Run the node
        result = await retrieval_engine_node(empty_state)

        # Assert no error and empty retrieved_rules
        assert result["error"] is None
        assert result["retrieved_rules"] == {}


@pytest.mark.asyncio
async def test_retrieval_engine_concurrent_search(
    sample_state_with_insights: ComplianceState,
) -> None:
    """Test that retrieval engine performs concurrent search operations."""
    async def mock_search(query: str, top_k: int = 5) -> list[SearchResult]:
        """Mock search with slight delay to simulate concurrency."""
        await asyncio.sleep(0.01)
        return [
            SearchResult(
                rule=ComplianceRule(
                    chunk_id="rule_001",
                    rule_text="Test rule",
                    regulation_name="Test Regulation",
                    severity="info",
                    category="general",
                ),
                score=0.9,
            )
        ]

    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        side_effect=mock_search,
    ):
        # Run the node
        result = await retrieval_engine_node(sample_state_with_insights)

        # Assert all windows were processed
        assert result["error"] is None
        assert len(result["retrieved_rules"]) > 0


@pytest.mark.asyncio
async def test_retrieval_engine_sets_error_on_failure(
    sample_state_with_insights: ComplianceState,
) -> None:
    """Test that retrieval engine sets error on search failure."""
    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        new_callable=AsyncMock,
        side_effect=Exception("Search failed"),
    ):
        # Run the node
        result = await retrieval_engine_node(sample_state_with_insights)

        # Assert error was set
        assert result["error"] is not None
        assert "Search failed" in result["error"]


@pytest.mark.asyncio
async def test_retrieval_engine_tracks_app_insights(
    sample_state_with_insights: ComplianceState,
) -> None:
    """Test that retrieval engine tracks metrics with App Insights."""
    with patch(
        "agents.retrieval_engine.ai_search_service.hybrid_search",
        new_callable=AsyncMock,
    ) as mock_search:
        mock_search.return_value = []

        with patch(
            "agents.retrieval_engine.app_insights.track_event",
        ) as mock_track_event:
            # Run the node
            await retrieval_engine_node(sample_state_with_insights)

            # Assert events were tracked
            assert mock_track_event.called
