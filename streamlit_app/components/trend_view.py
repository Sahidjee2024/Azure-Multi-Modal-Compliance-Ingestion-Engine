"""
Trend Analysis Component for the Streamlit Dashboard.

This component renders compliance score trends over time for channels:
- Line chart showing compliance scores across audits
- Color bands for score thresholds (green >90%, amber 70-90%, red <70%)
- Table of all audits for the channel

Usage:
    from streamlit_app.components.trend_view import render_trend_analysis
    
    render_trend_analysis()
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

import httpx
import plotly.graph_objects as go
import streamlit as st

logger = logging.getLogger(__name__)


async def fetch_channel_trend(channel_id: str, api_base_url: str) -> Optional[list[dict]]:
    """
    Fetch compliance trend data for a channel from the API.
    
    Args:
        channel_id: Channel identifier
        api_base_url: FastAPI backend URL
        
    Returns:
        List of audit records or None if failed
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{api_base_url}/reports/{channel_id}/trend"
            )
            
            if response.status_code == 200:
                data = response.json()
                return data.get("audits", [])
            else:
                return None
    except Exception as e:
        logger.exception(f"Failed to fetch channel trend: {e}")
        return None


def create_trend_chart(audits: list[dict]) -> go.Figure:
    """
    Create a Plotly line chart showing compliance score trends.
    
    Args:
        audits: List of audit records with scores and dates
        
    Returns:
        Plotly Figure object
    """
    if not audits:
        fig = go.Figure()
        fig.add_annotation(
            text="No Audit Data Available",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=20, color="#6c757d"),
        )
        fig.update_layout(
            xaxis=dict(visible=False),
            yaxis=dict(visible=False),
            height=400,
        )
        return fig
    
    # Sort by date
    sorted_audits = sorted(audits, key=lambda x: x.get("created_at", ""))
    
    # Extract data
    dates = []
    scores = []
    hover_texts = []
    
    for audit in sorted_audits:
        created_at = audit.get("created_at", "")
        score = audit.get("overall_score", 0)
        job_id = audit.get("job_id", "N/A")
        violations = audit.get("violations_count", 0)
        
        # Parse date
        try:
            date_obj = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
            dates.append(date_obj)
        except Exception:
            dates.append(datetime.now())
        
        scores.append(score)
        
        hover_text = (
            f"<b>Date:</b> {created_at[:10]}<br>"
            f"<b>Score:</b> {score:.1f}%<br>"
            f"<b>Violations:</b> {violations}<br>"
            f"<b>Job ID:</b> {job_id[:12]}..."
        )
        hover_texts.append(hover_text)
    
    # Create figure
    fig = go.Figure()
    
    # Add score line
    fig.add_trace(go.Scatter(
        x=dates,
        y=scores,
        mode="lines+markers",
        name="Compliance Score",
        line=dict(color="#667eea", width=3),
        marker=dict(
            size=10,
            color=scores,
            colorscale="RdYlGn",
            colorbar=dict(title="Score"),
            line=dict(width=2, color="DarkSlateGrey"),
        ),
        hoverinfo="text",
        text=hover_texts,
    ))
    
    # Add threshold bands
    fig.add_hrect(
        y0=90,
        y1=100,
        fillcolor="#28a745",
        opacity=0.1,
        line_width=0,
        annotation_text="Excellent (>90%)",
        annotation_position="top",
    )
    
    fig.add_hrect(
        y0=70,
        y1=90,
        fillcolor="#ffc107",
        opacity=0.1,
        line_width=0,
        annotation_text="Good (70-90%)",
        annotation_position="top",
    )
    
    fig.add_hrect(
        y0=0,
        y1=70,
        fillcolor="#dc3545",
        opacity=0.1,
        line_width=0,
        annotation_text="Needs Improvement (<70%)",
        annotation_position="bottom",
    )
    
    # Add threshold lines
    fig.add_hline(
        y=90,
        line_dash="dash",
        line_color="#28a745",
        opacity=0.5,
    )
    
    fig.add_hline(
        y=70,
        line_dash="dash",
        line_color="#dc3545",
        opacity=0.5,
    )
    
    # Update layout
    fig.update_layout(
        title=dict(
            text="📈 Compliance Score Trend",
            font=dict(size=18),
        ),
        xaxis=dict(
            title="Audit Date",
            showgrid=True,
            gridcolor="lightgray",
            tickformat="%Y-%m-%d",
        ),
        yaxis=dict(
            title="Compliance Score (%)",
            range=[0, 100],
            showgrid=True,
            gridcolor="lightgray",
        ),
        plot_bgcolor="#f8f9fa",
        paper_bgcolor="#ffffff",
        height=450,
        showlegend=False,
        hovermode="x unified",
    )
    
    return fig


def create_improvement_indicator(audits: list[dict]) -> tuple[str, float]:
    """
    Calculate improvement trend indicator.
    
    Args:
        audits: List of audit records
        
    Returns:
        Tuple of (trend_text, delta_value)
    """
    if len(audits) < 2:
        return "No trend data", 0.0
    
    # Sort by date
    sorted_audits = sorted(audits, key=lambda x: x.get("created_at", ""))
    
    # Get first and last scores
    first_score = sorted_audits[0].get("overall_score", 0)
    last_score = sorted_audits[-1].get("overall_score", 0)
    
    delta = last_score - first_score
    
    if delta > 0:
        trend_text = "📈 Improving"
    elif delta < 0:
        trend_text = "📉 Declining"
    else:
        trend_text = "➡️ Stable"
    
    return trend_text, delta


def render_trend_analysis() -> None:
    """
    Render the trend analysis component.
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    st.subheader("📈 Channel Compliance Trends")
    st.markdown(
        "Track compliance score improvements over time for specific channels."
    )
    
    # Channel ID input
    col1, col2 = st.columns([3, 1])
    
    with col1:
        channel_id = st.text_input(
            "Channel ID",
            placeholder="Enter channel identifier",
            help="Channel ID to analyze trends for",
        )
    
    with col2:
        load_button = st.button(
            "🔍 Load Trends",
            use_container_width=True,
        )
    
    if not channel_id:
        st.info("👆 Enter a channel ID to view trends")
        return
    
    if load_button or f"channel_trend_{channel_id}" in st.session_state:
        with st.spinner("Loading trend data..."):
            audits = asyncio.run(fetch_channel_trend(channel_id, api_base_url))
        
        if audits is None:
            st.error("❌ Failed to load trend data. Is the API running?")
            return
        
        if not audits:
            st.warning(f"📋 No audit history found for channel: {channel_id}")
            return
        
        # Store in session state
        st.session_state[f"channel_trend_{channel_id}"] = audits
        
        # Display summary metrics
        st.divider()
        
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            latest_score = audits[-1].get("overall_score", 0) if audits else 0
            st.metric(
                "Latest Score",
                f"{latest_score:.1f}%",
            )
        
        with col2:
            avg_score = sum(a.get("overall_score", 0) for a in audits) / len(audits)
            st.metric(
                "Average Score",
                f"{avg_score:.1f}%",
            )
        
        with col3:
            trend_text, delta = create_improvement_indicator(audits)
            st.metric(
                "Trend",
                trend_text,
                delta=f"{delta:+.1f}%",
            )
        
        with col4:
            st.metric(
                "Total Audits",
                len(audits),
            )
        
        st.divider()
        
        # Render trend chart
        fig = create_trend_chart(audits)
        st.plotly_chart(fig, use_container_width=True)
        
        # Audits table
        st.divider()
        st.subheader("📋 Audit History")
        
        # Build table data
        table_data = []
        for audit in sorted(audits, key=lambda x: x.get("created_at", ""), reverse=True):
            score = audit.get("overall_score", 0)
            score_badge = "🟢" if score >= 90 else "🟡" if score >= 70 else "🔴"
            
            table_data.append({
                "Date": audit.get("created_at", "N/A")[:19],
                "Score": f"{score:.1f}%",
                "Status": score_badge,
                "Violations": audit.get("violations_count", 0),
                "Job ID": audit.get("job_id", "N/A")[:12] + "...",
            })
        
        st.dataframe(
            table_data,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Status": st.column_config.TextColumn(
                    "Status",
                    help="Score indicator: 🟢 Excellent, 🟡 Good, 🔴 Needs Improvement",
                ),
            },
        )
        
        # Export button
        st.divider()
        
        import json
        
        json_data = json.dumps(audits, indent=2)
        st.download_button(
            label="📥 Download Trend Data (JSON)",
            data=json_data,
            file_name=f"trend_{channel_id}.json",
            mime="application/json",
            use_container_width=True,
        )
