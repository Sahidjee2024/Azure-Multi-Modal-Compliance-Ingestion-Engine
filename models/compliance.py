"""
Compliance-related Pydantic models for the Compliance Engine.

This module defines the core data structures for compliance violation reports
and overall compliance assessment results.

Models:
    Severity: Enum for violation severity levels (critical, warning, info)
    ViolationReport: Detailed report for a single video segment violation
    ComplianceReport: Aggregated compliance assessment for an entire video
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Severity(str):
    """
    Enumeration of violation severity levels.
    
    Members:
        CRITICAL: Severe violations requiring immediate attention
        WARNING: Moderate violations that should be addressed
        INFO: Minor violations or informational notices
    """
    
    CRITICAL = "critical"
    WARNING = "warning"
    INFO = "info"
    
    @classmethod
    def get_priority(cls, severity: str) -> int:
        """
        Get numeric priority for a severity level.
        
        Higher numbers indicate higher priority.
        
        Args:
            severity: The severity level string
            
        Returns:
            Priority value (3=critical, 2=warning, 1=info)
        """
        priorities = {
            cls.CRITICAL: 3,
            cls.WARNING: 2,
            cls.INFO: 1,
        }
        return priorities.get(severity, 0)


class ViolationReport(BaseModel):
    """
    Detailed report for a compliance violation in a video segment.
    
    This model represents the output from GPT-4o analysis of a single
    video segment against applicable compliance rules.
    
    Attributes:
        segment_id: Unique identifier for the video segment
        timestamp_start: Start timestamp of the segment (HH:MM:SS format)
        timestamp_end: End timestamp of the segment (HH:MM:SS format)
        violation_detected: Whether a violation was detected
        violation_type: Category/type of the violation
        severity: Severity level (critical, warning, info)
        rule_reference: Reference to the violated compliance rule
        evidence: Textual evidence of the violation from the segment
        recommendation: Suggested action to remediate the violation
    
    Example:
        >>> report = ViolationReport(
        ...     segment_id="seg_001",
        ...     timestamp_start="00:01:30",
        ...     timestamp_end="00:02:00",
        ...     violation_detected=True,
        ...     violation_type="Undisclosed Sponsorship",
        ...     severity="critical",
        ...     rule_reference="FTC-ADV-003",
        ...     evidence="Video contains 'thanks to our sponsor' without clear disclosure",
        ...     recommendation="Add clear 'Sponsored' label at video start"
        ... )
    """
    
    segment_id: str = Field(
        ...,
        description="Unique identifier for the video segment",
        min_length=1,
    )
    timestamp_start: str = Field(
        ...,
        description="Start timestamp of the segment (HH:MM:SS format)",
        pattern=r"^\d{2}:\d{2}:\d{2}$",
    )
    timestamp_end: str = Field(
        ...,
        description="End timestamp of the segment (HH:MM:SS format)",
        pattern=r"^\d{2}:\d{2}:\d{2}$",
    )
    violation_detected: bool = Field(
        ...,
        description="Whether a violation was detected",
    )
    violation_type: str = Field(
        ...,
        description="Category/type of the violation",
        min_length=1,
    )
    severity: Literal["critical", "warning", "info"] = Field(
        ...,
        description="Severity level",
    )
    rule_reference: str = Field(
        ...,
        description="Reference to the violated compliance rule",
        min_length=1,
    )
    evidence: str = Field(
        ...,
        description="Textual evidence of the violation from the segment",
        min_length=1,
    )
    recommendation: str = Field(
        ...,
        description="Suggested action to remediate the violation",
        min_length=1,
    )
    
    @field_validator("timestamp_end")
    @classmethod
    def validate_timestamps(cls, v: str, info) -> str:
        """Validate that end timestamp is after start timestamp."""
        if "timestamp_start" in info.data:
            start = info.data["timestamp_start"]
            if v <= start:
                raise ValueError(
                    "timestamp_end must be after timestamp_start"
                )
        return v
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class ComplianceReport(BaseModel):
    """
    Aggregated compliance assessment report for an entire video.
    
    This model represents the final output of the compliance audit pipeline,
    aggregating individual segment violations into a comprehensive report.
    
    Attributes:
        job_id: Unique identifier for the audit job
        video_url: URL of the audited video
        overall_score: Compliance score (0.0-100.0, % of clean segments)
        total_segments: Total number of segments analyzed
        violations: List of individual violation reports
        violations_by_severity: Count of violations by severity level
        most_violated_rules: Top 3 most frequently violated rules
        recommendations_summary: Executive summary of recommendations
        processing_duration_seconds: Total processing time in seconds
        created_at: Report generation timestamp (ISO format)
        report_version: Version identifier for report versioning
    
    Example:
        >>> report = ComplianceReport(
        ...     job_id="job_abc123",
        ...     video_url="https://youtube.com/watch?v=xyz",
        ...     overall_score=85.5,
        ...     total_segments=20,
        ...     violations=[violation1, violation2],
        ...     violations_by_severity={
        ...         "critical": 1,
        ...         "warning": 2,
        ...         "info": 0
        ...     },
        ...     most_violated_rules=["FTC-ADV-003", "GDPR-CONSENT-001"],
        ...     recommendations_summary="Add clear disclosures for sponsored content...",
        ...     processing_duration_seconds=145.5,
        ...     created_at=datetime.now(),
        ...     report_version="2024-03-24T10:30:00Z"
        ... )
    """
    
    job_id: str = Field(
        ...,
        description="Unique identifier for the audit job",
        min_length=1,
    )
    video_url: str = Field(
        ...,
        description="URL of the audited video",
        min_length=1,
    )
    overall_score: float = Field(
        ...,
        description="Compliance score (0.0-100.0, % of clean segments)",
        ge=0.0,
        le=100.0,
    )
    total_segments: int = Field(
        ...,
        description="Total number of segments analyzed",
        ge=1,
    )
    violations: list[ViolationReport] = Field(
        default_factory=list,
        description="List of individual violation reports",
    )
    violations_by_severity: dict[Literal["critical", "warning", "info"], int] = Field(
        default_factory=lambda: {"critical": 0, "warning": 0, "info": 0},
        description="Count of violations by severity level",
    )
    most_violated_rules: list[str] = Field(
        default_factory=list,
        description="Top 3 most frequently violated rules",
        max_length=3,
    )
    recommendations_summary: str = Field(
        default="",
        description="Executive summary of recommendations",
    )
    processing_duration_seconds: float = Field(
        ...,
        description="Total processing time in seconds",
        ge=0.0,
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Report generation timestamp",
    )
    report_version: str = Field(
        ...,
        description="Version identifier for report versioning (ISO timestamp)",
        min_length=1,
    )
    
    @property
    def violation_count(self) -> int:
        """Get total number of violations detected."""
        return len(self.violations)
    
    @property
    def clean_segments(self) -> int:
        """Get number of segments without violations."""
        violations_count = sum(
            1 for v in self.violations if v.violation_detected
        )
        return self.total_segments - violations_count
    
    @property
    def compliance_status(self) -> str:
        """
        Get overall compliance status based on score.
        
        Returns:
            "compliant" (>=90), "partial" (70-89), or "non-compliant" (<70)
        """
        if self.overall_score >= 90:
            return "compliant"
        elif self.overall_score >= 70:
            return "partial"
        else:
            return "non-compliant"
    
    def get_violations_by_severity(
        self,
        severity: Literal["critical", "warning", "info"],
    ) -> list[ViolationReport]:
        """
        Get all violations of a specific severity level.
        
        Args:
            severity: The severity level to filter by
            
        Returns:
            List of violations matching the severity
        """
        return [v for v in self.violations if v.severity == severity]
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")
    
    def model_post_init(self, __context) -> None:
        """
        Initialize derived fields after model validation.
        
        Automatically calculates violations_by_severity if not provided.
        """
        if not self.violations_by_severity or all(
            v == 0 for v in self.violations_by_severity.values()
        ):
            self.violations_by_severity = {
                "critical": len(
                    [v for v in self.violations if v.severity == "critical"]
                ),
                "warning": len(
                    [v for v in self.violations if v.severity == "warning"]
                ),
                "info": len(
                    [v for v in self.violations if v.severity == "info"]
                ),
            }
