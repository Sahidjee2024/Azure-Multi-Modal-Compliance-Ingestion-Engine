"""
LangGraph StateGraph definition for the Compliance Engine.

This module defines the orchestration graph that connects all LangGraph nodes:
video_processor → rag_workflow → retrieval_engine → compliance_auditor

The graph includes conditional edges for error handling and checkpointing
for resumable execution.

Usage:
    from agents.graph import compliance_graph, run_audit

    # Run a full audit
    report = await run_audit(job_id, audit_request)

    # Or invoke the graph directly
    final_state = await compliance_graph.ainvoke(initial_state)
"""

import logging
from datetime import datetime, timezone
from typing import Literal

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

from agents.state import ComplianceState, NodeProgress
from config.settings import settings

logger = logging.getLogger(__name__)


# =============================================================================
# Router Functions
# =============================================================================


def route_on_error(state: ComplianceState) -> Literal["ok", "error"]:
    """
    Route to next node or error handler based on state.

    This function checks if an error has occurred during node execution.
    If an error is present, it routes to the error_handler node.
    Otherwise, it continues to the next node in the pipeline.

    Args:
        state: Current compliance state

    Returns:
        "error" if state has an error, "ok" otherwise

    Example:
        >>> if route_on_error(state) == "error":
        ...     # Route to error_handler
        ...     pass
    """
    if state.get("error"):
        logger.warning(
            "Routing to error handler",
            extra={
                "job_id": state.get("job_id"),
                "error": state.get("error"),
            },
        )
        return "error"
    return "ok"


# =============================================================================
# Graph Construction
# =============================================================================


def build_compliance_graph() -> StateGraph:
    """
    Build and compile the LangGraph StateGraph for compliance auditing.

    This function constructs the full orchestration graph with:
    - 5 nodes: video_processor, rag_workflow, retrieval_engine, compliance_auditor, error_handler
    - Conditional edges with error routing after each node
    - Checkpointing for resumable execution

    Returns:
        Compiled StateGraph ready for invocation

    The graph flow:
        START → video_processor → rag_workflow → retrieval_engine → compliance_auditor → END
                                    ↓                    ↓                    ↓
                                error_handler ←────────┴────────────────────┘
    """
    # Import nodes here to avoid circular imports
    # Note: These imports must be inside the function to prevent circular dependency
    import agents.compliance_auditor as compliance_auditor_module
    import agents.error_handler as error_handler_module
    import agents.rag_workflow as rag_workflow_module
    import agents.retrieval_engine as retrieval_engine_module
    import agents.video_processor as video_processor_module

    # Get node functions from modules
    video_processor_node = video_processor_module.video_processor_node
    rag_workflow_node = rag_workflow_module.rag_workflow_node
    retrieval_engine_node = retrieval_engine_module.retrieval_engine_node
    compliance_auditor_node = compliance_auditor_module.compliance_auditor_node
    error_handler_node = error_handler_module.error_handler_node

    # Build the graph
    graph = StateGraph(ComplianceState)

    # Add nodes
    graph.add_node("video_processor", video_processor_node)
    graph.add_node("rag_workflow", rag_workflow_node)
    graph.add_node("retrieval_engine", retrieval_engine_node)
    graph.add_node("compliance_auditor", compliance_auditor_node)
    graph.add_node("error_handler", error_handler_node)

    # Add entry point
    graph.set_entry_point("video_processor")

    # Conditional edges with error routing
    graph.add_conditional_edges(
        "video_processor",
        route_on_error,
        {"ok": "rag_workflow", "error": "error_handler"},
    )
    graph.add_conditional_edges(
        "rag_workflow",
        route_on_error,
        {"ok": "retrieval_engine", "error": "error_handler"},
    )
    graph.add_conditional_edges(
        "retrieval_engine",
        route_on_error,
        {"ok": "compliance_auditor", "error": "error_handler"},
    )

    # Final nodes route to exit point
    graph.set_finish_point("compliance_auditor")
    graph.set_finish_point("error_handler")

    # Configure checkpointing based on environment
    if settings.is_production:
        # Production: Use PostgresSaver for distributed checkpointing
        logger.info("Using PostgresSaver for production checkpointing")
        checkpointer = PostgresSaver.from_conn_string(
            settings.DATABASE_URL or settings.REDIS_URL
        )
    else:
        # Development: Use SqliteSaver for simple local checkpointing
        logger.info("Using SqliteSaver for development checkpointing")
        checkpointer = SqliteSaver(":memory:")

    # Compile the graph with checkpointing
    compiled_graph = graph.compile(checkpointer=checkpointer)

    logger.info("Compliance graph built and compiled successfully")

    return compiled_graph


# Create the compiled graph instance
compliance_graph = build_compliance_graph()


# =============================================================================
# High-Level API
# =============================================================================


async def run_audit(job_id: str, request: "AuditRequest") -> "ComplianceReport":  # type: ignore[name-defined]
    """
    Run a full compliance audit using the LangGraph workflow.

    This is the main entry point for executing the compliance audit pipeline.
    It initializes the state, invokes the graph, and returns the final report.

    Args:
        job_id: Unique identifier for the audit job
        request: AuditRequest containing video URL and configuration

    Returns:
        ComplianceReport with audit results

    Raises:
        Exception: If the audit fails (error will be in state["error"])

    Example:
        >>> from models.audit import AuditRequest
        >>> request = AuditRequest(
        ...     video_url="https://youtube.com/watch?v=xyz",
        ...     compliance_ruleset="default",
        ... )
        >>> report = await run_audit("job_123", request)
        >>> print(f"Compliance score: {report.overall_score}")
    """
    from models.audit import AuditRequest  # noqa: F401

    # Import here to avoid circular imports
    from agents.state import ComplianceState

    # Initialize state
    initial_state: ComplianceState = {
        "job_id": job_id,
        "video_url": str(request.video_url),
        "video_insights": None,
        "compliance_chunks": [],
        "retrieved_rules": {},
        "violation_reports": [],
        "final_report": None,
        "error": None,
        "cost_estimate": None,
        "webhook_url": str(request.webhook_url) if request.webhook_url else None,
        "node_progress": [],
        "channel_id": None,
        "video_id": None,
        "processing_started_at": datetime.now(timezone.utc).isoformat(),
    }

    logger.info(
        "Starting compliance audit",
        extra={
            "job_id": job_id,
            "video_url": str(request.video_url),
            "ruleset": request.compliance_ruleset,
        },
    )

    # Invoke the graph with checkpointing config
    config = {
        "configurable": {
            "thread_id": job_id,
        },
        "tags": [
            "compliance_audit",
            f"job:{job_id}",
            f"ruleset:{request.compliance_ruleset}",
        ],
        "metadata": {
            "job_id": job_id,
            "video_url": str(request.video_url),
            "compliance_ruleset": request.compliance_ruleset,
        },
    }

    # Run the graph
    final_state = await compliance_graph.ainvoke(initial_state, config=config)

    # Check for errors
    if final_state.get("error"):
        logger.error(
            "Audit failed",
            extra={
                "job_id": job_id,
                "error": final_state.get("error"),
            },
        )
        raise Exception(final_state.get("error"))

    # Return the final report
    if not final_state.get("final_report"):
        raise Exception("Audit completed but no final report generated")

    logger.info(
        "Audit completed successfully",
        extra={
            "job_id": job_id,
            "compliance_score": final_state["final_report"].overall_score,
            "violations": len(final_state["final_report"].violations),
        },
    )

    return final_state["final_report"]
