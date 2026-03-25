"""
Retrieval Engine Node for the Compliance Engine.

This LangGraph node handles retrieving relevant compliance rules for each
video segment using hybrid search (vector + BM25) with sliding windows.

Node Flow:
1. Combine transcript segments + OCR blocks into unified ContentSegment list
2. Create overlapping sliding windows (size=3, step=2)
3. For each window, perform hybrid search to retrieve relevant rules
4. Store retrieved rules in state[retrieved_rules][window_id]
5. Use asyncio.gather with Semaphore for concurrent search

Usage:
    from agents.retrieval_engine import retrieval_engine_node

    state = await retrieval_engine_node(state)
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

from agents.state import ComplianceState, add_node_progress
from config.settings import settings
from models.search import ComplianceRule
from services.ai_search import AISearchService
from services.app_insights import AppInsightsService
from services.azure_openai import AzureOpenAIService

logger = logging.getLogger(__name__)

# Initialize services
ai_search_service = AISearchService(settings)
openai_service = AzureOpenAIService(settings)
app_insights = AppInsightsService(settings)

# Concurrency limit for search operations
SEARCH_CONCURRENCY_LIMIT = 10


@dataclass
class ContentSegment:
    """
    Unified content segment from transcript or OCR.

    Attributes:
        segment_id: Unique identifier
        text: Text content
        start_time: Start timestamp (HH:MM:SS)
        end_time: End timestamp (HH:MM:SS)
        source: Source type (transcript or ocr)
        confidence: Confidence score
    """

    segment_id: str
    text: str
    start_time: str
    end_time: str
    source: Literal["transcript", "ocr"]
    confidence: float


# =============================================================================
# Retrieval Engine Node
# =============================================================================


async def retrieval_engine_node(state: ComplianceState) -> ComplianceState:
    """
    Retrieve relevant compliance rules for each video segment.

    This is Node 3 in the LangGraph compliance audit pipeline. It uses
    sliding windows and hybrid search to find applicable rules for analysis.

    Args:
        state: Current compliance state with video_insights

    Returns:
        Updated state with retrieved_rules populated

    Raises:
        Exception: Sets state["error"] on failure
    """
    job_id = state.get("job_id", "unknown")

    logger.info(
        "retrieval_engine.started",
        extra={"job_id": job_id},
    )

    # Add progress tracking
    state = add_node_progress(state, "retrieval_engine", "running")

    try:
        # Step 1: Combine transcript + OCR into unified segments
        logger.info("retrieval_engine.segment_unification_started")
        video_insights = state.get("video_insights")

        if not video_insights:
            raise ValueError("No video insights available - video_processor may have failed")

        content_segments = _unify_content_segments(video_insights)

        logger.info(
            "retrieval_engine.segment_unification_completed",
            extra={"total_segments": len(content_segments)},
        )

        # Step 2: Create sliding windows
        logger.info("retrieval_engine.window_creation_started")
        windows = _create_sliding_windows(content_segments, window_size=3, step_size=2)

        logger.info(
            "retrieval_engine.window_creation_completed",
            extra={"windows_created": len(windows)},
        )

        # Step 3: Retrieve rules for each window (concurrent)
        logger.info("retrieval_engine.retrieval_started")
        semaphore = asyncio.Semaphore(SEARCH_CONCURRENCY_LIMIT)

        retrieval_tasks = [
            _retrieve_rules_for_window(window_id, window_segments, semaphore)
            for window_id, window_segments in windows
        ]

        results = await asyncio.gather(*retrieval_tasks, return_exceptions=True)

        # Process results
        retrieved_rules: dict[str, list[ComplianceRule]] = {}
        successful_windows = 0
        failed_windows = 0

        for i, result in enumerate(results):
            window_id = windows[i][0]

            if isinstance(result, Exception):
                logger.warning(
                    "retrieval_engine.window_failed",
                    extra={"window_id": window_id, "error": str(result)},
                )
                failed_windows += 1
                retrieved_rules[window_id] = []
            else:
                retrieved_rules[window_id] = result
                successful_windows += 1

        state["retrieved_rules"] = retrieved_rules

        # Calculate average rules per window
        total_rules = sum(len(rules) for rules in retrieved_rules.values())
        avg_rules_per_window = total_rules / len(windows) if windows else 0

        logger.info(
            "retrieval_engine.retrieval_completed",
            extra={
                "successful_windows": successful_windows,
                "failed_windows": failed_windows,
                "total_rules_retrieved": total_rules,
                "avg_rules_per_window": avg_rules_per_window,
            },
        )

        # Track metrics
        app_insights.track_metric(
            "retrieval.windows_processed",
            len(windows),
            properties={"job_id": job_id},
        )
        app_insights.track_metric(
            "retrieval.rules_retrieved",
            total_rules,
            properties={"job_id": job_id},
        )

        # Mark node as completed
        state = add_node_progress(state, "retrieval_engine", "completed")

        logger.info(
            "retrieval_engine.completed",
            extra={
                "job_id": job_id,
                "windows": len(windows),
                "rules_retrieved": total_rules,
            },
        )

        return state

    except Exception as e:
        logger.exception(
            "retrieval_engine.failed",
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
                "node": "retrieval_engine",
            },
        )

        # Mark node as failed
        state = add_node_progress(
            state, "retrieval_engine", "failed", error_message=str(e)
        )

        # Set error in state
        state["error"] = f"Retrieval engine failed: {str(e)}"

        return state


# =============================================================================
# Helper Functions
# =============================================================================


def _unify_content_segments(video_insights) -> list[ContentSegment]:
    """
    Combine transcript segments and OCR blocks into unified list.

    Args:
        video_insights: VideoInsights object

    Returns:
        List of ContentSegment objects
    """
    segments = []

    # Add transcript segments
    for seg in video_insights.transcript:
        segments.append(ContentSegment(
            segment_id=f"transcript_{seg.segment_id}",
            text=seg.text,
            start_time=seg.start_time,
            end_time=seg.end_time,
            source="transcript",
            confidence=seg.confidence,
        ))

    # Add OCR blocks
    for ocr in video_insights.ocr_blocks:
        segments.append(ContentSegment(
            segment_id=f"ocr_{ocr.block_id}",
            text=ocr.text,
            start_time=ocr.timestamp,
            end_time=ocr.timestamp,  # OCR doesn't have end time
            source="ocr",
            confidence=ocr.confidence,
        ))

    # Sort by start time
    segments.sort(key=lambda s: s.start_time)

    return segments


def _create_sliding_windows(
    segments: list[ContentSegment],
    window_size: int = 3,
    step_size: int = 2,
) -> list[tuple[str, list[ContentSegment]]]:
    """
    Create overlapping sliding windows over segments.

    Args:
        segments: List of content segments
        window_size: Number of segments per window
        step_size: Step between windows

    Returns:
        List of (window_id, segments) tuples
    """
    windows = []

    for i in range(0, len(segments), step_size):
        window_segments = segments[i:i + window_size]

        if len(window_segments) == 0:
            continue

        # Create window ID from first and last segment timestamps
        window_id = f"window_{i}_{i + len(window_segments) - 1}"

        windows.append((window_id, window_segments))

    return windows


async def _retrieve_rules_for_window(
    window_id: str,
    segments: list[ContentSegment],
    semaphore: asyncio.Semaphore,
) -> list[ComplianceRule]:
    """
    Retrieve compliance rules for a single window.

    Args:
        window_id: Window identifier
        segments: Segments in the window
        semaphore: Concurrency limiter

    Returns:
        List of retrieved ComplianceRule objects
    """
    async with semaphore:
        # Combine text from all segments in window
        combined_text = " ".join(seg.text for seg in segments)

        # Generate query from combined text
        query = _generate_search_query(combined_text)

        # Get embedding for the query
        try:
            query_embedding = await openai_service.embed(query)
        except Exception as e:
            logger.warning(f"Embedding failed for window {window_id}: {e}")
            query_embedding = None

        # Perform hybrid search
        try:
            search_results = await ai_search_service.hybrid_search(
                query=query,
                top_k=5,
                vector_embedding=query_embedding,
            )

            # Extract rules from results
            rules = [result.rule for result in search_results]

            logger.debug(
                "retrieval_engine.window_rules_retrieved",
                extra={
                    "window_id": window_id,
                    "rules_count": len(rules),
                },
            )

            return rules

        except Exception as e:
            logger.warning(f"Search failed for window {window_id}: {e}")
            return []


def _generate_search_query(segment_text: str) -> str:
    """
    Generate a search query from segment text.

    Extracts key compliance-related terms from the text.

    Args:
        segment_text: Combined text from window segments

    Returns:
        Search query string
    """
    # Truncate if too long
    if len(segment_text) > 500:
        segment_text = segment_text[:500]

    # Extract key phrases (simple approach - could be enhanced)
    # Look for compliance-relevant terms
    compliance_keywords = [
        "sponsor", "advertise", "disclose", "endorse", "compensation",
        "investment", "financial", "risk", "return", "guarantee",
        "consent", "privacy", "data", "personal", "recording",
        "claim", "product", "service", "promotion", "offer",
    ]

    # Build query from sentences containing keywords
    sentences = segment_text.split(". ")
    relevant_sentences = []

    for sentence in sentences:
        sentence_lower = sentence.lower()
        for keyword in compliance_keywords:
            if keyword in sentence_lower:
                relevant_sentences.append(sentence)
                break

    if relevant_sentences:
        query = ". ".join(relevant_sentences[:3])  # Limit to 3 sentences
    else:
        # Fall back to first 200 characters
        query = segment_text[:200]

    return query.strip()
