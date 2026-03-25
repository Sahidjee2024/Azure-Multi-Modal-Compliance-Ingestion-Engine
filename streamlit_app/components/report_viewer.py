"""
Report Viewer Component for the Streamlit Dashboard.

This component renders the full compliance report with:
- Header with video info and audit metadata
- Compliance score card
- Violations table with expandable rows
- Download buttons (JSON and PDF)
- Recommendations summary

Usage:
    from streamlit_app.components.report_viewer import render_report_viewer
    
    render_report_viewer(job_id)
"""

import asyncio
import json
import logging
from datetime import datetime
from typing import Optional

import httpx
import streamlit as st
from weasyprint import HTML

logger = logging.getLogger(__name__)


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


async def download_report_json(job_id: str, api_base_url: str) -> Optional[bytes]:
    """
    Download report as JSON from the API.
    
    Args:
        job_id: Job identifier
        api_base_url: FastAPI backend URL
        
    Returns:
        JSON bytes or None if failed
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{api_base_url}/reports/{job_id}/download"
            )
            
            if response.status_code == 200:
                return response.content
            else:
                return None
    except Exception as e:
        logger.exception(f"Failed to download report: {e}")
        return None


def generate_pdf_report(report: dict) -> bytes:
    """
    Generate a PDF report from the report data.
    
    Args:
        report: Report dict from API
        
    Returns:
        PDF bytes
    """
    # Build HTML content
    html_content = build_report_html(report)
    
    # Convert to PDF
    pdf = HTML(string=html_content).write_pdf()
    
    return pdf


def build_report_html(report: dict) -> str:
    """
    Build HTML content for PDF export.
    
    Args:
        report: Report dict from API
        
    Returns:
        HTML string
    """
    # Extract data
    job_id = report.get("job_id", "N/A")
    video_url = report.get("video_url", "N/A")
    overall_score = report.get("overall_score", 0)
    created_at = report.get("created_at", "N/A")
    violations = report.get("violations", [])
    recommendations = report.get("recommendations_summary", "N/A")
    
    # Build violations table rows
    violations_rows = ""
    for v in violations:
        if v.get("violation_detected", False):
            severity = v.get("severity", "info").upper()
            severity_color = {
                "CRITICAL": "#dc3545",
                "WARNING": "#ffc107",
                "INFO": "#17a2b8",
            }.get(severity, "#6c757d")
            
            violations_rows += f"""
            <tr>
                <td>{v.get('timestamp_start', 'N/A')}</td>
                <td style="color: {severity_color}; font-weight: bold;">{severity}</td>
                <td>{v.get('violation_type', 'N/A')}</td>
                <td>{v.get('rule_reference', 'N/A')}</td>
                <td>{v.get('evidence', 'N/A')[:100]}</td>
            </tr>
            """
    
    if not violations_rows:
        violations_rows = "<tr><td colspan='5' style='text-align: center; color: #28a745;'>No violations detected ✅</td></tr>"
    
    # Build HTML
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Compliance Report - {job_id}</title>
        <style>
            body {{
                font-family: Arial, sans-serif;
                line-height: 1.6;
                color: #333;
                max-width: 800px;
                margin: 0 auto;
                padding: 20px;
            }}
            .header {{
                background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
                color: white;
                padding: 30px;
                border-radius: 10px;
                margin-bottom: 30px;
            }}
            .header h1 {{
                margin: 0;
                font-size: 28px;
            }}
            .header p {{
                margin: 10px 0 0 0;
                opacity: 0.9;
            }}
            .score-card {{
                background: #f8f9fa;
                padding: 20px;
                border-radius: 10px;
                text-align: center;
                margin-bottom: 30px;
                border-left: 5px solid {'#28a745' if overall_score >= 70 else '#dc3545'};
            }}
            .score-value {{
                font-size: 48px;
                font-weight: bold;
                color: {'#28a745' if overall_score >= 70 else '#dc3545'};
            }}
            .score-label {{
                font-size: 18px;
                color: #6c757d;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin-bottom: 30px;
            }}
            th {{
                background: #667eea;
                color: white;
                padding: 12px;
                text-align: left;
            }}
            td {{
                padding: 10px;
                border-bottom: 1px solid #dee2e6;
            }}
            tr:nth-child(even) {{
                background: #f8f9fa;
            }}
            .recommendations {{
                background: #e3f2fd;
                padding: 20px;
                border-radius: 10px;
                border-left: 5px solid #2196f3;
            }}
            .recommendations h3 {{
                margin-top: 0;
                color: #1976d2;
            }}
            .footer {{
                margin-top: 40px;
                padding-top: 20px;
                border-top: 1px solid #dee2e6;
                text-align: center;
                color: #6c757d;
                font-size: 12px;
            }}
        </style>
    </head>
    <body>
        <div class="header">
            <h1>🎯 Compliance Audit Report</h1>
            <p>Job ID: {job_id}</p>
            <p>Video: {video_url}</p>
            <p>Generated: {created_at}</p>
        </div>
        
        <div class="score-card">
            <div class="score-value">{overall_score:.1f}%</div>
            <div class="score-label">Compliance Score</div>
        </div>
        
        <h2>📋 Violations</h2>
        <table>
            <thead>
                <tr>
                    <th>Timestamp</th>
                    <th>Severity</th>
                    <th>Type</th>
                    <th>Rule Reference</th>
                    <th>Evidence</th>
                </tr>
            </thead>
            <tbody>
                {violations_rows}
            </tbody>
        </table>
        
        <div class="recommendations">
            <h3>💡 Recommendations Summary</h3>
            <p>{recommendations}</p>
        </div>
        
        <div class="footer">
            <p>Generated by Azure Multi-Modal Compliance Ingestion Engine v1.0.0</p>
        </div>
    </body>
    </html>
    """
    
    return html


def render_violation_row(violation: dict, index: int) -> None:
    """
    Render a single violation row with expandable details.
    
    Args:
        violation: Violation report dict
        index: Row index
    """
    severity = violation.get("severity", "info").upper()
    severity_color = {
        "CRITICAL": "red",
        "WARNING": "orange",
        "INFO": "blue",
    }.get(severity, "gray")
    
    # Create row with severity badge
    col1, col2, col3, col4, col5 = st.columns([1, 1, 2, 2, 3])
    
    with col1:
        st.write(violation.get("timestamp_start", "N/A"))
    
    with col2:
        st.markdown(
            f"<span style='color: {severity_color}; font-weight: bold; "
            f"background: #f8f9fa; padding: 4px 8px; border-radius: 4px;'>"
            f"{severity}</span>",
            unsafe_allow_html=True,
        )
    
    with col3:
        st.write(violation.get("violation_type", "N/A"))
    
    with col4:
        rule_ref = violation.get("rule_reference", "N/A")
        st.write(rule_ref[:30] + "..." if len(rule_ref) > 30 else rule_ref)
    
    with col5:
        with st.expander("📄 View Details"):
            st.markdown("**Evidence:**")
            st.info(violation.get("evidence", "N/A"))
            
            st.markdown("**Recommendation:**")
            st.success(violation.get("recommendation", "N/A"))


def render_report_viewer(job_id: str) -> None:
    """
    Render the full report viewer component.
    
    Args:
        job_id: Job identifier
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    # Fetch job report
    with st.spinner("Loading report..."):
        job_status = asyncio.run(fetch_job_report(job_id, api_base_url))
    
    if not job_status:
        st.error("❌ Failed to load report")
        return
    
    # Extract report data
    report = job_status.get("report")
    
    if not report:
        st.info("📋 No report available yet. Audit may still be in progress.")
        return
    
    # Header
    st.subheader("📄 Compliance Report")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.markdown("**Video URL:**")
        st.write(report.get("video_url", "N/A"))
    
    with col2:
        st.markdown("**Audit Date:**")
        st.write(report.get("created_at", "N/A")[:19])
    
    with col3:
        st.markdown("**Job ID:**")
        st.code(job_id[:12] + "...")
    
    st.divider()
    
    # Score card
    overall_score = report.get("overall_score", 0)
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        score_color = "green" if overall_score >= 70 else "red"
        st.markdown(
            f"<div style='text-align: center; padding: 20px; "
            f"background: #f8f9fa; border-radius: 10px; "
            f"border-left: 5px solid {score_color};'>"
            f"<div style='font-size: 36px; font-weight: bold; color: {score_color};'>"
            f"{overall_score:.1f}%</div>"
            f"<div style='color: #6c757d;'>Compliance Score</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
    
    with col2:
        st.metric(
            "Total Segments",
            report.get("total_segments", 0),
        )
    
    with col3:
        violations_count = sum(
            1 for v in report.get("violations", [])
            if v.get("violation_detected", False)
        )
        st.metric(
            "Violations Found",
            violations_count,
            delta_color="inverse" if violations_count > 0 else "normal",
        )
    
    with col4:
        processing_time = report.get("processing_duration_seconds", 0)
        st.metric(
            "Processing Time",
            f"{processing_time:.1f}s",
        )
    
    st.divider()
    
    # Violations table
    st.subheader("📋 Violations Details")
    
    violations = report.get("violations", [])
    actual_violations = [v for v in violations if v.get("violation_detected", False)]
    
    if not actual_violations:
        st.success("✅ No violations detected! The video is fully compliant.")
    else:
        # Create table header
        st.markdown(
            "<div style='display: flex; font-weight: bold; padding: 10px; "
            "background: #667eea; color: white; border-radius: 5px 5px 0 0;'>"
            "<div style='flex: 1;'>Timestamp</div>"
            "<div style='flex: 1;'>Severity</div>"
            "<div style='flex: 2;'>Type</div>"
            "<div style='flex: 2;'>Rule Reference</div>"
            "<div style='flex: 3;'>Evidence</div>"
            "</div>",
            unsafe_allow_html=True,
        )
        
        # Render each violation
        for idx, violation in enumerate(actual_violations):
            render_violation_row(violation, idx)
            st.divider()
    
    # Recommendations summary
    st.divider()
    st.subheader("💡 Recommendations Summary")
    
    recommendations = report.get("recommendations_summary", "N/A")
    st.info(recommendations)
    
    # Download buttons
    st.divider()
    st.subheader("📥 Download Report")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # JSON download
        with st.spinner("Preparing JSON..."):
            json_data = asyncio.run(download_report_json(job_id, api_base_url))
            
            if json_data:
                st.download_button(
                    label="📄 Download JSON",
                    data=json_data,
                    file_name=f"compliance_report_{job_id}.json",
                    mime="application/json",
                    use_container_width=True,
                )
            else:
                # Fallback: generate from report dict
                json_str = json.dumps(report, indent=2)
                st.download_button(
                    label="📄 Download JSON",
                    data=json_str,
                    file_name=f"compliance_report_{job_id}.json",
                    mime="application/json",
                    use_container_width=True,
                )
    
    with col2:
        # PDF download
        with st.spinner("Generating PDF..."):
            try:
                pdf_bytes = generate_pdf_report(report)
                st.download_button(
                    label="📕 Download PDF",
                    data=pdf_bytes,
                    file_name=f"compliance_report_{job_id}.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )
            except Exception as e:
                logger.exception(f"Failed to generate PDF: {e}")
                st.error("PDF generation failed. Try JSON download instead.")
