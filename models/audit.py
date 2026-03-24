"""
Audit-related Pydantic models for the Compliance Engine.

This module defines the data structures for audit requests, job status tracking,
and cost estimation.

Models:
    AuditRequest: Request payload for initiating a video audit
    BatchAuditRequest: Request payload for batch auditing multiple videos
    AuditStatus: Enum for job status states
    AuditJob: Job status and result container
    CostEstimate: Estimated cost and token usage for an audit
"""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator


class AuditRequest(BaseModel):
    """
    Request payload for initiating a video compliance audit.
    
    This model represents the input required to start a single video audit job.
    
    Attributes:
        video_url: YouTube URL of the video to audit
        compliance_ruleset: Name of the compliance ruleset to apply
        webhook_url: Optional callback URL for job completion notification
        priority: Job priority level (low, normal, high)
    
    Example:
        >>> request = AuditRequest(
        ...     video_url="https://youtube.com/watch?v=xyz",
        ...     compliance_ruleset="default",
        ...     priority="high"
        ... )
    """
    
    video_url: HttpUrl = Field(
        ...,
        description="YouTube URL of the video to audit",
    )
    compliance_ruleset: str = Field(
        default="default",
        description="Name of the compliance ruleset to apply",
        min_length=1,
    )
    webhook_url: Optional[HttpUrl] = Field(
        default=None,
        description="Optional callback URL for job completion notification",
    )
    priority: Literal["low", "normal", "high"] = Field(
        default="normal",
        description="Job priority level",
    )
    
    @property
    def video_id(self) -> str:
        """
        Extract video ID from YouTube URL.
        
        Returns:
            YouTube video ID string
        """
        url_str = str(self.video_url)
        if "youtube.com/watch?v=" in url_str:
            return url_str.split("v=")[1].split("&")[0]
        elif "youtu.be/" in url_str:
            return url_str.split("youtu.be/")[1].split("?")[0]
        return url_str
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class BatchAuditRequest(BaseModel):
    """
    Request payload for batch auditing multiple videos.
    
    This model allows submitting up to 10 videos for audit in a single request.
    
    Attributes:
        video_urls: List of YouTube URLs to audit (max 10)
        compliance_ruleset: Name of the compliance ruleset to apply
        webhook_url: Optional callback URL for batch completion notification
    
    Example:
        >>> request = BatchAuditRequest(
        ...     video_urls=[
        ...         "https://youtube.com/watch?v=abc",
        ...         "https://youtube.com/watch?v=def",
        ...     ],
        ...     compliance_ruleset="financial",
        ... )
    """
    
    video_urls: list[HttpUrl] = Field(
        ...,
        description="List of YouTube URLs to audit (max 10)",
        min_length=1,
        max_length=10,
    )
    compliance_ruleset: str = Field(
        ...,
        description="Name of the compliance ruleset to apply",
        min_length=1,
    )
    webhook_url: Optional[HttpUrl] = Field(
        default=None,
        description="Optional callback URL for batch completion notification",
    )
    
    @field_validator("video_urls")
    @classmethod
    def validate_video_urls(cls, v: list[HttpUrl]) -> list[HttpUrl]:
        """Validate that video URLs list is not empty and has max 10 URLs."""
        if len(v) == 0:
            raise ValueError("video_urls cannot be empty")
        if len(v) > 10:
            raise ValueError("video_urls cannot exceed 10 URLs")
        return v
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class AuditStatus(str):
    """
    Enumeration of audit job status states.
    
    Members:
        QUEUED: Job is queued waiting for processing
        PROCESSING: Job is currently being processed
        COMPLETED: Job completed successfully
        FAILED: Job failed with an error
        PARTIAL: Job completed with partial results (some segments failed)
    """
    
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"
    
    @classmethod
    def is_terminal(cls, status: str) -> bool:
        """
        Check if a status is a terminal state.
        
        Terminal states are COMPLETED, FAILED, and PARTIAL.
        
        Args:
            status: The status to check
            
        Returns:
            True if the status is terminal
        """
        return status in {cls.COMPLETED, cls.FAILED, cls.PARTIAL}
    
    @classmethod
    def is_running(cls, status: str) -> bool:
        """
        Check if a status indicates active processing.
        
        Args:
            status: The status to check
            
        Returns:
            True if the job is actively processing
        """
        return status == cls.PROCESSING


class AuditJob(BaseModel):
    """
    Job status and result container for an audit job.
    
    This model represents the current state of an audit job, including
    progress tracking and final results.
    
    Attributes:
        job_id: Unique identifier for the audit job
        status: Current job status
        current_node: Name of the active LangGraph node (if processing)
        progress_pct: Progress percentage (0-100)
        created_at: Job creation timestamp
        completed_at: Job completion timestamp (if finished)
        report: Final compliance report (if completed)
        error_message: Error message (if failed)
        cost_estimate: Cost estimate for the job
    
    Example:
        >>> job = AuditJob(
        ...     job_id="job_abc123",
        ...     status=AuditStatus.PROCESSING,
        ...     current_node="compliance_auditor",
        ...     progress_pct=75.0,
        ...     created_at=datetime.now(),
        ... )
    """
    
    job_id: str = Field(
        ...,
        description="Unique identifier for the audit job",
        min_length=1,
    )
    status: AuditStatus = Field(
        ...,
        description="Current job status",
    )
    current_node: Optional[str] = Field(
        default=None,
        description="Name of the active LangGraph node (if processing)",
    )
    progress_pct: float = Field(
        default=0.0,
        description="Progress percentage (0-100)",
        ge=0.0,
        le=100.0,
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Job creation timestamp",
    )
    completed_at: Optional[datetime] = Field(
        default=None,
        description="Job completion timestamp (if finished)",
    )
    report: Optional["ComplianceReport"] = Field(  # type: ignore[name-defined]
        default=None,
        description="Final compliance report (if completed)",
    )
    error_message: Optional[str] = Field(
        default=None,
        description="Error message (if failed)",
    )
    cost_estimate: Optional["CostEstimate"] = Field(  # type: ignore[name-defined]
        default=None,
        description="Cost estimate for the job",
    )
    
    @property
    def is_complete(self) -> bool:
        """Check if the job has reached a terminal state."""
        return AuditStatus.is_terminal(self.status.value)
    
    @property
    def is_failed(self) -> bool:
        """Check if the job failed."""
        return self.status == AuditStatus.FAILED
    
    @property
    def has_report(self) -> bool:
        """Check if the job has a completed report."""
        return self.report is not None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class CostEstimate(BaseModel):
    """
    Estimated cost and token usage for an audit job.
    
    This model provides a breakdown of estimated costs before running
    a full audit, allowing users to understand potential expenses.
    
    Attributes:
        estimated_usd: Total estimated cost in USD
        estimated_tokens: Total estimated token count
        estimated_duration_minutes: Estimated processing duration
        breakdown: Cost breakdown by component (embedding, gpt4o, etc.)
    
    Example:
        >>> estimate = CostEstimate(
        ...     estimated_usd=0.47,
        ...     estimated_tokens=3500,
        ...     estimated_duration_minutes=5,
        ...     breakdown={
        ...         "embedding": 0.02,
        ...         "gpt4o": 0.45,
        ...     }
        ... )
    """
    
    estimated_usd: float = Field(
        ...,
        description="Total estimated cost in USD",
        ge=0.0,
    )
    estimated_tokens: int = Field(
        ...,
        description="Total estimated token count",
        ge=0,
    )
    estimated_duration_minutes: int = Field(
        ...,
        description="Estimated processing duration in minutes",
        ge=0,
    )
    breakdown: dict[str, float] = Field(
        default_factory=dict,
        description="Cost breakdown by component",
    )
    
    @property
    def embedding_cost(self) -> float:
        """Get embedding cost from breakdown."""
        return self.breakdown.get("embedding", 0.0)
    
    @property
    def gpt4o_cost(self) -> float:
        """Get GPT-4o cost from breakdown."""
        return self.breakdown.get("gpt4o", 0.0)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")
    
    @classmethod
    def from_video_duration(
        cls,
        duration_minutes: int,
        avg_words_per_minute: int = 150,
        tokens_per_word: float = 1.3,
    ) -> "CostEstimate":
        """
        Create a cost estimate from video duration.
        
        This is a convenience method that calculates estimated costs
        based on typical video characteristics.
        
        Args:
            duration_minutes: Video duration in minutes
            avg_words_per_minute: Average spoken words per minute
            tokens_per_word: Average tokens per word
            
        Returns:
            CostEstimate instance
        """
        # Estimate token counts
        total_words = duration_minutes * avg_words_per_minute
        total_tokens = int(total_words * tokens_per_word)
        
        # Segment count (assume 30-second segments)
        segment_count = duration_minutes * 2
        
        # Token distribution
        embedding_tokens = total_tokens
        gpt4o_input_tokens = int(total_tokens * 0.5)  # 50% for context
        gpt4o_output_tokens = segment_count * 100  # ~100 tokens per segment output
        
        # Pricing (approximate, adjust based on current Azure pricing)
        # Embedding: $0.0001 per 1K tokens
        # GPT-4o: $0.005 per 1K input tokens, $0.015 per 1K output tokens
        embedding_cost = (embedding_tokens / 1000) * 0.0001
        gpt4o_input_cost = (gpt4o_input_tokens / 1000) * 0.005
        gpt4o_output_cost = (gpt4o_output_tokens / 1000) * 0.015
        total_gpt4o_cost = gpt4o_input_cost + gpt4o_output_cost
        
        # Processing time estimate (assume 1 minute per minute of video)
        processing_minutes = max(duration_minutes, 2)
        
        return cls(
            estimated_usd=round(embedding_cost + total_gpt4o_cost, 4),
            estimated_tokens=embedding_tokens + gpt4o_input_tokens + gpt4o_output_tokens,
            estimated_duration_minutes=processing_minutes,
            breakdown={
                "embedding": round(embedding_cost, 4),
                "gpt4o": round(total_gpt4o_cost, 4),
            },
        )


# Forward reference resolution for ComplianceReport
# This is handled at module import time by models/__init__.py
