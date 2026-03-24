"""
Pydantic models for the Compliance Engine.

This module exports all model classes for use throughout the application.

Usage:
    from models import (
        AuditRequest,
        AuditJob,
        ComplianceReport,
        ViolationReport,
        VideoInsights,
        ComplianceRule,
    )
"""

from models.audit import (
    AuditJob,
    AuditRequest,
    AuditStatus,
    BatchAuditRequest,
    CostEstimate,
)
from models.compliance import (
    ComplianceReport,
    Severity,
    ViolationReport,
)
from models.search import (
    ComplianceRule,
    SearchResult,
)
from models.video import (
    OCRBlock,
    TranscriptSegment,
    VideoInsights,
)

# Resolve forward references
# AuditJob references ComplianceReport and CostEstimate
# This is handled automatically by Pydantic v2

__all__ = [
    # Audit models
    "AuditRequest",
    "BatchAuditRequest",
    "AuditStatus",
    "AuditJob",
    "CostEstimate",
    # Compliance models
    "Severity",
    "ViolationReport",
    "ComplianceReport",
    # Video models
    "TranscriptSegment",
    "OCRBlock",
    "VideoInsights",
    # Search models
    "ComplianceRule",
    "SearchResult",
]
