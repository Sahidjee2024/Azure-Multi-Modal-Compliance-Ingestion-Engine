"""
Severity Breakdown Component for the Streamlit Dashboard.

This component renders a Plotly donut chart showing the severity
distribution of violations.

Usage:
    from streamlit_app.components.severity_breakdown import render_severity_breakdown
    
    render_severity_breakdown(job_id)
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
    "Critical": "#dc3545",   # Red
    "Warning": "#ffc107",    # Amber/Yellow
    "Info": "#17a2b8",       # Blue
    "Clean": "#28a745",      # Green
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


def create_severity_donut_chart(
    violations: list[dict],
    total_segments: int,
    overall_score: float,
) -> go.Figure:
    """
    Create a Plotly donut chart showing severity breakdown.
    
    Args:
        violations: List of violation reports
        total_segments: Total number of segments analyzed
        overall_score: Overall compliance score (0-100)
        
    Returns:
        Plotly Figure object
    """
    # Count by severity
    severity_counts = {
        "Critical": 0,
        "Warning": 0,
        "Info": 0,
        "Clean": 0,
    }
    
    for violation in violations:
        if violation.get("violation_detected", False):
            severity = violation.get("severity", "info").capitalize()
            if severity in severity_counts:
                severity_counts[severity] += 1
        else:
            severity_counts["Clean"] += 1
    
    # If no violations, all are clean
    if total_segments == 0:
        total_segments = len(violations)
    
    # Ensure clean count is correct
    violation_count = sum(1 for v in violations if v.get("violation_detected", False))
    severity_counts["Clean"] = max(0, total_segments - violation_count)
    
    # Remove zero values for cleaner chart
    labels = []
    values = []
    colors = []
    
    for severity, count in severity_counts.items():
        if count > 0:
            labels.append(severity)
            values.append(count)
            colors.append(SEVERITY_COLORS[severity])
    
    # Create donut chart
    fig = go.Figure(data=[go.Pie(
        labels=labels,
        values=values,
        hole=0.5,
        marker=dict(colors=colors),
        textinfo="percent+label",
        insidetextorientation="radial",
        hoverinfo="label+value+percent",
    )])
    
    # Add compliance score in center
    fig.add_annotation(
        text=f"{overall_score:.0f}%<br><span style='font-size: 12px'>Clean</span>",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=24, color="#28a745" if overall_score >= 70 else "#dc3545"),
    )
    
    # Update layout
    fig.update_layout(
        title=dict(
            text="📊 Severity Breakdown",
            font=dict(size=18),
            x=0.5,
        ),
        showlegend=False,
        height=400,
        margin=dict(t=60, b=20, l=20, r=20),
    )
    
    return fig


def create_severity_bar_chart(violations: list[dict]) -> go.Figure:
    """
    Create a horizontal bar chart showing severity counts.
    
    Args:
        violations: List of violation reports
        
    Returns:
        Plotly Figure object
    """
    # Count by severity (only violations)
    severity_counts = {
        "Critical": 0,
        "Warning": 0,
        "Info": 0,
    }
    
    for violation in violations:
        if violation.get("violation_detected", False):
            severity = violation.get("severity", "info").capitalize()
            if severity in severity_counts:
                severity_counts[severity] += 1
    
    # Filter to non-zero
    labels = [k for k, v in severity_counts.items() if v > 0]
    values = [severity_counts[k] for k in labels]
    colors = [SEVERITY_COLORS[k] for k in labels]
    
    if not values:
        fig = go.Figure()
        fig.add_annotation(
            text="No Violations",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=18, color="#28a745"),
        )
        fig.update_layout(
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            height=200,
        )
        return fig
    
    # Create horizontal bar chart
    fig = go.Figure(data=[
        go.Bar(
            y=labels,
            x=values,
            orientation="h",
            marker_color=colors,
            text=values,
            textposition="auto",
        )
    ])
    
    fig.update_layout(
        title=dict(
            text="📈 Violation Counts",
            font=dict(size=16),
        ),
        xaxis=dict(
            title="Count",
            showgrid=True,
            gridcolor="lightgray",
        ),
        yaxis=dict(
            title="Severity",
        ),
        plot_bgcolor="#f8f9fa",
        paper_bgcolor="#ffffff",
        height=250,
        showlegend=False,
        margin=dict(t=50, b=20, l=60, r=20),
    )
    
    return fig


def render_severity_breakdown(job_id: str) -> None:
    """
    Render the severity breakdown component.
    
    Args:
        job_id: Job identifier
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    # Fetch job report
    with st.spinner("Loading severity data..."):
        job_status = asyncio.run(fetch_job_report(job_id, api_base_url))
    
    if not job_status:
        st.error("❌ Failed to load severity data")
        return
    
    # Extract report data
    report = job_status.get("report")
    
    if not report:
        st.info("📋 No report available yet. Audit may still be in progress.")
        return
    
    violations = report.get("violations", [])
    overall_score = report.get("overall_score", 0)
    total_segments = report.get("total_segments", len(violations))
    
    # Display metrics
    st.subheader("📊 Compliance Score")
    
    # Score gauge using metric
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        delta = overall_score - 70  # Compare to 70% threshold
        st.metric(
            label="Overall Score",
            value=f"{overall_score:.1f}%",
            delta=f"{delta:+.1f}%",
            delta_color="normal" if overall_score >= 70 else "inverse",
        )
    
    # Count by severity
    critical_count = sum(1 for v in violations if v.get("severity") == "critical" and v.get("violation_detected"))
    warning_count = sum(1 for v in violations if v.get("severity") == "warning" and v.get("violation_detected"))
    info_count = sum(1 for v in violations if v.get("severity") == "info" and v.get("violation_detected"))
    clean_count = sum(1 for v in violations if not v.get("violation_detected"))
    
    with col2:
        st.metric(
            label="Critical",
            value=critical_count,
            delta_color="inverse" if critical_count > 0 else "normal",
        )
    
    with col3:
        st.metric(
            label="Warnings",
            value=warning_count,
            delta_color="inverse" if warning_count > 0 else "normal",
        )
    
    with col4:
        st.metric(
            label="Clean Segments",
            value=clean_count,
            delta_color="normal",
        )
    
    st.divider()
    
    # Render charts
    col1, col2 = st.columns([2, 1])
    
    with col1:
        # Donut chart
        fig_donut = create_severity_donut_chart(violations, total_segments, overall_score)
        st.plotly_chart(fig_donut, use_container_width=True)
    
    with col2:
        # Bar chart
        fig_bar = create_severity_bar_chart(violations)
        st.plotly_chart(fig_bar, use_container_width=True)
    
    # Detailed breakdown
    st.divider()
    st.subheader("📋 Detailed Breakdown")
    
    # Create breakdown table
    breakdown_data = []
    
    for severity in ["critical", "warning", "info"]:
        severity_violations = [
            v for v in violations
            if v.get("severity") == severity and v.get("violation_detected")
        ]
        
        if severity_violations:
            for v in severity_violations:
                breakdown_data.append({
                    "Severity": severity.upper(),
                    "Timestamp": v.get("timestamp_start", "N/A"),
                    "Type": v.get("violation_type", "N/A"),
                    "Rule Reference": v.get("rule_reference", "N/A"),
                    "Evidence": (v.get("evidence", "")[:50] + "...") if len(v.get("evidence", "")) > 50 else v.get("evidence", "N/A"),
                })
    
    if breakdown_data:
        st.dataframe(
            breakdown_data,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Severity": st.column_config.TextColumn(
                    "Severity",
                    help="Violation severity level",
                ),
            },
        )
    else:
        st.success("✅ No violations detected! All segments are compliant.")
