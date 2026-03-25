"""
LangGraph state definitions for the Compliance Engine.

This module defines the TypedDict structures used for state management
throughout the LangGraph orchestration pipeline.

The ComplianceState tracks the flow of data between LangGraph nodes:
video_processor → rag_workflow → retrieval_engine → compliance_auditor

Usage:
    from agents.state import ComplianceState, NodeProgress

    initial_state: ComplianceState = {
        "job_id": "job_123",
        "video_url": "https://youtube.com/watch?v=xyz",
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
"""

from datetime import datetime, timezone
from typing import Literal, Optional, TypedDict

from models.audit import CostEstimate
from models.compliance import ComplianceReport, ViolationReport
from models.search import ComplianceRule
from models.video import VideoInsights


class NodeProgress(TypedDict, total=False):
    """
    Progress tracking for a LangGraph node execution.

    This TypedDict tracks the lifecycle of each node in the graph,
    including start time, completion time, and status.

    Attributes:
        node_name: Name of the LangGraph node
        started_at: ISO timestamp when node started
        completed_at: ISO timestamp when node completed (None if running)
        status: Current status (running, completed, failed)
        error_message: Error message if status is failed

    Example:
        >>> progress: NodeProgress = {
        ...     "node_name": "video_processor",
        ...     "started_at": "2024-03-24T10:30:00Z",
        ...     "completed_at": "2024-03-24T10:32:00Z",
        ...     "status": "completed",
        ... }
    """

    node_name: str
    started_at: str
    completed_at: Optional[str]
    status: Literal["running", "completed", "failed"]
    error_message: Optional[str]


class ComplianceState(TypedDict, total=False):
    """
    State container for the compliance audit LangGraph workflow.

    This TypedDict holds all data flowing through the LangGraph pipeline,
    from initial video URL to final compliance report.

    Attributes:
        job_id: Unique identifier for the audit job
        video_url: YouTube URL of the video to audit
        video_insights: Extracted video insights (transcript, OCR, etc.)
        compliance_chunks: List of compliance rules loaded and chunked
        retrieved_rules: Mapping of segment_id → retrieved compliance rules
        violation_reports: List of individual segment violation reports
        final_report: Aggregated final compliance report
        error: Error message if any node failed
        cost_estimate: Estimated cost for the audit job
        webhook_url: Optional callback URL for job completion
        node_progress: List of node execution progress records
        channel_id: YouTube channel ID for report versioning
        video_id: YouTube video ID for report versioning
        processing_started_at: Timestamp when processing began

    Example:
        >>> state: ComplianceState = {
        ...     "job_id": "job_abc123",
        ...     "video_url": "https://youtube.com/watch?v=xyz",
        ...     "video_insights": insights,
        ...     "compliance_chunks": chunks,
        ...     "retrieved_rules": {"seg_1": [rule1, rule2]},
        ...     "violation_reports": [report1],
        ...     "final_report": None,
        ...     "error": None,
        ...     "cost_estimate": estimate,
        ...     "webhook_url": None,
        ...     "node_progress": [],
        ... }
    """

    job_id: str
    video_url: str
    video_insights: Optional[VideoInsights]
    compliance_chunks: list[ComplianceRule]
    retrieved_rules: dict[str, list[ComplianceRule]]
    violation_reports: list[ViolationReport]
    final_report: Optional[ComplianceReport]
    error: Optional[str]
    cost_estimate: Optional[CostEstimate]
    webhook_url: Optional[str]
    node_progress: list[NodeProgress]
    channel_id: Optional[str]
    video_id: Optional[str]
    processing_started_at: Optional[str]


# =============================================================================
# Node Progress Helpers
# =============================================================================


def add_node_progress(
    state: ComplianceState,
    node_name: str,
    status: Literal["running", "completed", "failed"],
    error_message: Optional[str] = None,
) -> ComplianceState:
    """
    Add or update node progress in state.

    This helper function tracks the execution progress of each node,
    which is useful for live progress reporting in the API.

    Args:
        state: Current compliance state
        node_name: Name of the node to track
        status: Current status of the node
        error_message: Optional error message if failed

    Returns:
        Updated state with progress record

    Example:
        >>> state = add_node_progress(state, "video_processor", "running")
        >>> # ... execute node ...
        >>> state = add_node_progress(state, "video_processor", "completed")
    """
    progress: NodeProgress = {
        "node_name": node_name,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "completed_at": None,
        "status": status,
        "error_message": error_message,
    }

    if status in ("completed", "failed"):
        progress["completed_at"] = datetime.now(timezone.utc).isoformat()

    # Find existing progress for this node and update it
    node_progress = state.get("node_progress", [])
    existing_idx = next(
        (i for i, p in enumerate(node_progress) if p["node_name"] == node_name),
        None,
    )

    if existing_idx is not None:
        node_progress[existing_idx] = progress
    else:
        node_progress.append(progress)

    state["node_progress"] = node_progress
    return state
