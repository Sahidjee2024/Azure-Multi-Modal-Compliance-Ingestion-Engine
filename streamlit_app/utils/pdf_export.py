"""
PDF Export Utility for Compliance Reports.

This module provides PDF generation functionality for compliance audit reports
using Jinja2 templating and WeasyPrint.

Usage:
    from streamlit_app.utils.pdf_export import generate_pdf_report

    pdf_bytes = generate_pdf_report(compliance_report)
"""

import base64
import io
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import plotly.graph_objects as go
from jinja2 import Template
from weasyprint import HTML

from models.compliance import ComplianceReport

logger = logging.getLogger(__name__)


def generate_pdf_report(report: ComplianceReport) -> bytes:
    """
    Generate a PDF report from a ComplianceReport.

    Args:
        report: Compliance report to render

    Returns:
        PDF bytes
    """
    # Load HTML template
    template_path = Path(__file__).parent.parent / "report_template.html"

    with open(template_path, "r", encoding="utf-8") as f:
        template = Template(f.read())

    # Prepare template context
    context = _prepare_template_context(report)

    # Render HTML
    html_content = template.render(**context)

    # Generate PDF
    pdf_bytes = _render_pdf(html_content)

    logger.info(
        "pdf_export.generated",
        extra={
            "job_id": report.job_id,
            "pdf_size_bytes": len(pdf_bytes),
        },
    )

    return pdf_bytes


def _prepare_template_context(report: ComplianceReport) -> Dict[str, Any]:
    """
    Prepare context dictionary for Jinja2 template rendering.

    Args:
        report: Compliance report

    Returns:
        Context dictionary with all template variables
    """
    # Calculate severity counts
    violations_by_severity = report.violations_by_severity or {}
    critical_count = violations_by_severity.get("critical", 0)
    warning_count = violations_by_severity.get("warning", 0)
    info_count = violations_by_severity.get("info", 0)

    violations_with_detected = [v for v in report.violations if v.violation_detected]
    violations_count = len(violations_with_detected)
    clean_count = report.total_segments - violations_count

    # Format created_at
    created_at = report.created_at.isoformat() if isinstance(report.created_at, datetime) else str(report.created_at)

    # Calculate processing duration in seconds
    processing_duration = report.processing_duration_seconds or 0.0

    return {
        "job_id": report.job_id,
        "video_url": report.video_url,
        "overall_score": report.overall_score,
        "total_segments": report.total_segments,
        "violations": report.violations,
        "violations_count": violations_count,
        "critical_count": critical_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "clean_count": clean_count,
        "recommendations_summary": report.recommendations_summary,
        "created_at": created_at,
        "processing_duration": processing_duration,
        "most_violated_rules": report.most_violated_rules or [],
    }


def _render_pdf(html_content: str) -> bytes:
    """
    Render HTML content to PDF bytes using WeasyPrint.

    Args:
        html_content: HTML string to render

    Returns:
        PDF bytes
    """
    try:
        # Create PDF from HTML
        pdf = HTML(string=html_content)
        pdf_bytes = pdf.write_pdf()

        return pdf_bytes

    except Exception as e:
        logger.exception(f"PDF rendering failed: {e}")
        raise


def plotly_to_png(fig: go.Figure, width: int = 800, height: int = 600) -> bytes:
    """
    Convert a Plotly figure to PNG bytes for embedding in PDF.

    Args:
        fig: Plotly figure
        width: Image width in pixels
        height: Image height in pixels

    Returns:
        PNG bytes
    """
    try:
        # Use kaleido for static image export
        img_bytes = fig.to_image(format="png", width=width, height=height, scale=2)
        return img_bytes
    except Exception as e:
        logger.warning(f"Failed to export Plotly figure to PNG: {e}")
        # Return empty bytes as fallback
        return b""


def bytes_to_base64(data: bytes) -> str:
    """
    Convert bytes to base64 string for embedding in HTML.

    Args:
        data: Bytes to encode

    Returns:
        Base64 encoded string
    """
    return base64.b64encode(data).decode("utf-8")


def create_embedded_image_src(data: bytes, mime_type: str = "image/png") -> str:
    """
    Create a data URI for embedding an image in HTML.

    Args:
        data: Image bytes
        mime_type: MIME type of the image

    Returns:
        Data URI string
    """
    base64_str = bytes_to_base64(data)
    return f"data:{mime_type};base64,{base64_str}"
