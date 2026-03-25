"""
Progress Tracker Component for the Streamlit Dashboard.

This component provides real-time progress tracking for audit jobs:
- Auto-polls the API every 3 seconds
- Shows animated stepper for LangGraph nodes
- Displays overall progress bar
- Shows live log updates

Usage:
    from streamlit_app.components.progress_tracker import render_progress_tracker
    
    render_progress_tracker(job_id)
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

import httpx
import streamlit as st

logger = logging.getLogger(__name__)

# LangGraph node definitions with icons and descriptions
NODE_DEFINITIONS = {
    "video_processor": {
        "icon": "📹",
        "label": "Video Processor",
        "description": "Downloading video, extracting insights via Azure Video Indexer",
    },
    "rag_workflow": {
        "icon": "📚",
        "label": "RAG Workflow",
        "description": "Loading and embedding compliance rules",
    },
    "retrieval_engine": {
        "icon": "🔍",
        "label": "Retrieval Engine",
        "description": "Retrieving relevant rules for each segment",
    },
    "compliance_auditor": {
        "icon": "⚖️",
        "label": "Compliance Auditor",
        "description": "Analyzing segments with GPT-4o for violations",
    },
    "error_handler": {
        "icon": "❌",
        "label": "Error Handler",
        "description": "Processing error and generating partial report",
    },
}

# Node order for display
NODE_ORDER = [
    "video_processor",
    "rag_workflow",
    "retrieval_engine",
    "compliance_auditor",
]


async def fetch_job_status(job_id: str, api_base_url: str) -> Optional[dict]:
    """
    Fetch job status from the API.
    
    Args:
        job_id: Job identifier
        api_base_url: FastAPI backend URL
        
    Returns:
        Job status dict or None if failed
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{api_base_url}/audit/{job_id}")
            
            if response.status_code == 200:
                return response.json()
            else:
                return None
    except Exception as e:
        logger.exception(f"Failed to fetch job status: {e}")
        return None


def get_node_status_icon(status: str, current_node: Optional[str], node_name: str) -> str:
    """
    Get the appropriate icon for a node based on its status.
    
    Args:
        status: Overall job status
        current_node: Currently active node
        node_name: Name of the node to get icon for
        
    Returns:
        Icon emoji string
    """
    if status == "failed":
        if node_name == current_node:
            return "❌"
        elif NODE_ORDER.index(node_name) < NODE_ORDER.index(current_node or ""):
            return "✅"
        else:
            return "⏳"
    
    if status == "completed":
        return "✅"
    
    if node_name == current_node:
        return "🔄"
    
    # Check if node is completed based on progress
    if current_node:
        try:
            current_idx = NODE_ORDER.index(current_node)
            node_idx = NODE_ORDER.index(node_name)
            
            if node_idx < current_idx:
                return "✅"
            elif node_idx > current_idx:
                return "⏳"
        except ValueError:
            pass
    
    return "⏳"


def render_node_stepper(
    job_status: dict,
    elapsed_seconds: float,
) -> None:
    """
    Render the animated node stepper.
    
    Args:
        job_status: Job status dict from API
        elapsed_seconds: Elapsed time since job started
    """
    status = job_status.get("status", "queued")
    current_node = job_status.get("current_node")
    progress_pct = job_status.get("progress_pct", 0)
    
    st.markdown("### Pipeline Progress")
    
    # Create columns for each node
    cols = st.columns(len(NODE_ORDER))
    
    for idx, node_name in enumerate(NODE_ORDER):
        node_def = NODE_DEFINITIONS[node_name]
        icon = get_node_status_icon(status, current_node, node_name)
        
        with cols[idx]:
            # Node icon and label
            st.markdown(f"### {icon} {node_def['label']}")
            
            # Node description
            st.caption(node_def["description"])
            
            # Status indicator
            if node_name == current_node and status not in ["completed", "failed"]:
                st.markdown(
                    f'<div style="background-color: #e3f2fd; padding: 0.5rem; '
                    f'border-radius: 0.25rem; text-align: center; '
                    f'font-weight: 600;">Running</div>',
                    unsafe_allow_html=True,
                )
            elif status == "completed" or (
                current_node and NODE_ORDER.index(node_name) < NODE_ORDER.index(current_node)
            ):
                st.markdown(
                    f'<div style="background-color: #d4edda; padding: 0.5rem; '
                    f'border-radius: 0.25rem; text-align: center; '
                    f'font-weight: 600;">Completed</div>',
                    unsafe_allow_html=True,
                )
            elif status == "failed" and node_name == current_node:
                st.markdown(
                    f'<div style="background-color: #f8d7da; padding: 0.5rem; '
                    f'border-radius: 0.25rem; text-align: center; '
                    f'font-weight: 600;">Failed</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<div style="background-color: #f8f9fa; padding: 0.5rem; '
                    f'border-radius: 0.25rem; text-align: center; '
                    f'color: #6c757d;">Pending</div>',
                    unsafe_allow_html=True,
                )
    
    # Overall progress bar
    st.markdown("### Overall Progress")
    st.progress(progress_pct / 100.0)
    st.caption(f"{progress_pct:.1f}% complete")
    
    # Elapsed time
    elapsed_min = int(elapsed_seconds // 60)
    elapsed_sec = int(elapsed_seconds % 60)
    st.caption(f"⏱️ Elapsed: {elapsed_min}:{elapsed_sec:02d}")
    
    # Status message
    if status == "queued":
        st.info("📋 Job is queued and waiting to start...")
    elif status == "processing":
        if current_node:
            node_def = NODE_DEFINITIONS.get(current_node, {})
            st.info(f"⚙️ Currently processing: {node_def.get('label', current_node)}")
    elif status == "completed":
        st.success("✅ Audit completed successfully!")
    elif status == "failed":
        error_msg = job_status.get("error_message", "Unknown error")
        st.error(f"❌ Audit failed: {error_msg}")
    elif status == "partial":
        st.warning("⚠️ Audit completed with partial results")


def render_live_logs(job_status: dict) -> None:
    """
    Render live log updates.
    
    Args:
        job_status: Job status dict from API
    """
    with st.expander("📜 Live Logs", expanded=False):
        status = job_status.get("status", "queued")
        current_node = job_status.get("current_node")
        created_at = job_status.get("created_at", "")
        completed_at = job_status.get("completed_at")
        
        # Job metadata
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("**Job ID:**")
            st.code(job_status.get("job_id", "N/A"))
        
        with col2:
            st.markdown("**Status:**")
            st.code(status)
        
        # Timeline
        if created_at:
            st.markdown("**Created:**")
            st.caption(created_at)
        
        if completed_at:
            st.markdown("**Completed:**")
            st.caption(completed_at)
        
        # Current node info
        if current_node and status == "processing":
            node_def = NODE_DEFINITIONS.get(current_node, {})
            st.markdown("**Current Activity:**")
            st.info(f"{node_def.get('icon', '')} {node_def.get('description', 'Processing...')}")


def render_progress_tracker(job_id: str) -> None:
    """
    Render the progress tracker component.
    
    This component auto-polls the API and displays real-time progress.
    
    Args:
        job_id: Job identifier to track
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    # Initialize tracking state
    if f"job_start_time_{job_id}" not in st.session_state:
        st.session_state[f"job_start_time_{job_id}"] = datetime.now()
    
    start_time = st.session_state[f"job_start_time_{job_id}"]
    elapsed = (datetime.now() - start_time).total_seconds()
    
    # Create placeholder for dynamic updates
    status_container = st.empty()
    
    with status_container:
        # Fetch job status
        with st.spinner("Fetching job status..."):
            job_status = asyncio.run(fetch_job_status(job_id, api_base_url))
        
        if not job_status:
            st.error("❌ Failed to fetch job status. Is the API running?")
            return
        
        # Display status
        status = job_status.get("status", "unknown")
        
        # Render node stepper
        render_node_stepper(job_status, elapsed)
        
        # Render live logs
        render_live_logs(job_status)
        
        # Auto-refresh if still processing
        if status in ["queued", "processing"]:
            st.caption("🔄 Auto-refreshing every 3 seconds...")
            
            # Store last status for comparison
            last_status = st.session_state.get(f"last_status_{job_id}")
            
            if last_status != status:
                st.session_state[f"last_status_{job_id}"] = status
                st.rerun()
            else:
                # Auto-rerun after delay
                import time
                time.sleep(3)
                st.rerun()
        
        # Show action buttons when completed
        elif status == "completed":
            st.divider()
            
            col1, col2 = st.columns(2)
            
            with col1:
                if st.button("📊 View Full Report", use_container_width=True):
                    st.session_state.last_viewed_report = job_id
                    st.rerun()
            
            with col2:
                if st.button("🔄 Start New Audit", use_container_width=True):
                    st.session_state.current_job_id = None
                    st.rerun()
        
        elif status == "failed":
            st.divider()
            
            if st.button("🔄 Retry Audit", use_container_width=True):
                # Clear job state
                st.session_state[f"job_start_time_{job_id}"] = datetime.now()
                st.rerun()
