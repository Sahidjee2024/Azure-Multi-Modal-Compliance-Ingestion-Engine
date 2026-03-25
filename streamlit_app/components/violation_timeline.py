"""
Violation Timeline Component for the Streamlit Dashboard.

This component renders a Plotly timeline chart showing violations
by timestamp with color-coded severity levels.

Usage:
    from streamlit_app.components.violation_timeline import render_violation_timeline
    
    render_violation_timeline(job_id)
"""

import asyncio
import logging
from typing import Optional

import httpx
import plotly.graph_objects as go
import streamlit as st

logger = logging.getLogger(__name__)

# Severity color mapping
SEVERITY_COLORS = {
    "critical": "#dc3545",  # Red
    "warning": "#ffc107",   # Amber/Yellow
    "info": "#17a2b8",      # Blue
    "none": "#28a745",      # Green
}

# Severity numeric mapping for y-axis
SEVERITY_Y_VALUES = {
    "critical": 3,
    "warning": 2,
    "info": 1,
    "none": 0,
}


async def fetch_job_report(job_id: str, api_base_url: str) -> Optional[dict]:
    """
    Fetch full job report from the API.
    
    Args:
        job_id: Job identifier
        api_base_url: FastAPI backend URL
        
    Returns:
        Report dict or None if failed
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(f"{api_base_url}/audit/{job_id}")
            
            if response.status_code == 200:
                return response.json()
            else:
                return None
    except Exception as e:
        logger.exception(f"Failed to fetch job report: {e}")
        return None


def parse_timestamp(timestamp_str: str) -> float:
    """
    Parse timestamp string to seconds.
    
    Args:
        timestamp_str: Timestamp in HH:MM:SS or MM:SS format
        
    Returns:
        Total seconds as float
    """
    try:
        parts = timestamp_str.split(":")
        
        if len(parts) == 3:
            # HH:MM:SS
            hours, minutes, seconds = map(int, parts)
            return hours * 3600 + minutes * 60 + seconds
        elif len(parts) == 2:
            # MM:SS
            minutes, seconds = map(int, parts)
            return minutes * 60 + seconds
        else:
            return 0.0
    except Exception:
        return 0.0


def create_timeline_chart(violations: list[dict], video_duration: Optional[int] = None) -> go.Figure:
    """
    Create a Plotly timeline chart for violations.
    
    Args:
        violations: List of violation reports
        video_duration: Optional video duration in seconds
        
    Returns:
        Plotly Figure object
    """
    if not violations:
        # Create empty chart with "All Clear" message
        fig = go.Figure()
        fig.add_annotation(
            text="✅ All Clear - No Violations Detected",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=24, color="#28a745"),
        )
        fig.update_layout(
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            plot_bgcolor="#ffffff",
            height=300,
        )
        return fig
    
    # Extract violation data
    timestamps = []
    severities = []
    colors = []
    hover_texts = []
    violation_types = []
    
    for violation in violations:
        if not violation.get("violation_detected", False):
            continue
        
        # Parse timestamp
        ts_start = violation.get("timestamp_start", "00:00:00")
        ts_seconds = parse_timestamp(ts_start)
        timestamps.append(ts_seconds)
        
        # Get severity
        severity = violation.get("severity", "info")
        severities.append(SEVERITY_Y_VALUES.get(severity, 1))
        colors.append(SEVERITY_COLORS.get(severity, "#17a2b8"))
        
        # Build hover text
        hover_text = (
            f"<b>Segment:</b> {violation.get('segment_id', 'N/A')}<br>"
            f"<b>Type:</b> {violation.get('violation_type', 'N/A')}<br>"
            f"<b>Severity:</b> {severity.upper()}<br>"
            f"<b>Rule:</b> {violation.get('rule_reference', 'N/A')}<br>"
            f"<b>Evidence:</b> {violation.get('evidence', '')[:100]}..."
        )
        hover_texts.append(hover_text)
        
        violation_types.append(violation.get("violation_type", "Unknown"))
    
    # Create scatter plot
    fig = go.Figure()
    
    fig.add_trace(go.Scatter(
        x=timestamps,
        y=severities,
        mode="markers",
        marker=dict(
            size=16,
            color=colors,
            opacity=0.8,
            line=dict(width=2, color="DarkSlateGrey"),
            symbol="circle",
        ),
        hoverinfo="text",
        text=hover_texts,
        name="Violations",
    ))
    
    # Update layout
    fig.update_layout(
        title=dict(
            text="📍 Violation Timeline",
            font=dict(size=18),
        ),
        xaxis=dict(
            title="Video Timestamp (seconds)",
            showgrid=True,
            gridcolor="lightgray",
            zeroline=True,
            zerolinecolor="gray",
        ),
        yaxis=dict(
            title="Severity Level",
            tickmode="array",
            tickvals=[0, 1, 2, 3],
            ticktext=["None", "Info", "Warning", "Critical"],
            showgrid=True,
            gridcolor="lightgray",
            range=[-0.5, 3.5],
        ),
        plot_bgcolor="#f8f9fa",
        paper_bgcolor="#ffffff",
        height=400,
        showlegend=False,
        hovermode="closest",
    )
    
    # Add video duration marker if available
    if video_duration:
        fig.add_vline(
            x=video_duration,
            line_dash="dash",
            line_color="gray",
            annotation_text="Video End",
            annotation_position="top",
        )
    
    return fig


def create_violation_type_chart(violations: list[dict]) -> go.Figure:
    """
    Create a bar chart showing violations by type.
    
    Args:
        violations: List of violation reports
        
    Returns:
        Plotly Figure object
    """
    # Count violations by type
    type_counts = {}
    for violation in violations:
        if not violation.get("violation_detected", False):
            continue
        
        vtype = violation.get("violation_type", "Unknown")
        type_counts[vtype] = type_counts.get(vtype, 0) + 1
    
    if not type_counts:
        fig = go.Figure()
        fig.add_annotation(
            text="No Violations to Display",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=18, color="#6c757d"),
        )
        fig.update_layout(
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            height=200,
        )
        return fig
    
    # Create bar chart
    fig = go.Figure(data=[
        go.Bar(
            x=list(type_counts.keys()),
            y=list(type_counts.values()),
            marker_color=[
                SEVERITY_COLORS.get("warning", "#ffc107")
                for _ in type_counts
            ],
            text=list(type_counts.values()),
            textposition="auto",
        )
    ])
    
    fig.update_layout(
        title=dict(
            text="📊 Violations by Type",
            font=dict(size=16),
        ),
        xaxis=dict(
            title="Violation Type",
            tickangle=45,
        ),
        yaxis=dict(
            title="Count",
        ),
        plot_bgcolor="#f8f9fa",
        paper_bgcolor="#ffffff",
        height=300,
        showlegend=False,
    )
    
    return fig


def render_violation_timeline(job_id: str) -> None:
    """
    Render the violation timeline component.
    
    Args:
        job_id: Job identifier
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    # Fetch job report
    with st.spinner("Loading violation data..."):
        job_status = asyncio.run(fetch_job_report(job_id, api_base_url))
    
    if not job_status:
        st.error("❌ Failed to load violation data")
        return
    
    # Extract report data
    report = job_status.get("report")
    
    if not report:
        st.info("📋 No report available yet. Audit may still be in progress.")
        return
    
    violations = report.get("violations", [])
    
    # Filter to only violations
    actual_violations = [v for v in violations if v.get("violation_detected", False)]
    
    if not actual_violations:
        st.success("✅ No violations detected! The video is fully compliant.")
        
        # Show clean chart
        fig = create_timeline_chart([])
        st.plotly_chart(fig, use_container_width=True)
        return
    
    # Display summary metrics
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric(
            "Total Violations",
            len(actual_violations),
        )
    
    with col2:
        critical_count = sum(
            1 for v in actual_violations
            if v.get("severity") == "critical"
        )
        st.metric(
            "Critical",
            critical_count,
            delta_color="inverse" if critical_count > 0 else "normal",
        )
    
    with col3:
        warning_count = sum(
            1 for v in actual_violations
            if v.get("severity") == "warning"
        )
        st.metric(
            "Warnings",
            warning_count,
            delta_color="inverse" if warning_count > 0 else "normal",
        )
    
    st.divider()
    
    # Render timeline chart
    fig = create_timeline_chart(actual_violations)
    st.plotly_chart(fig, use_container_width=True)
    
    # Render violation type breakdown
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.subheader("📍 Timeline Details")
        
        # Create violations table
        table_data = []
        for v in actual_violations:
            table_data.append({
                "Timestamp": v.get("timestamp_start", "N/A"),
                "Severity": v.get("severity", "N/A").upper(),
                "Type": v.get("violation_type", "N/A"),
                "Rule": v.get("rule_reference", "N/A")[:30] + "..." if len(v.get("rule_reference", "")) > 30 else v.get("rule_reference", "N/A"),
            })
        
        st.dataframe(
            table_data,
            use_container_width=True,
            hide_index=True,
        )
    
    with col2:
        st.subheader("📊 By Type")
        fig_types = create_violation_type_chart(actual_violations)
        st.plotly_chart(fig_types, use_container_width=True)
