"""
Video-related Pydantic models for the Compliance Engine.

This module defines the data structures for video insights extracted from
Azure Video Indexer, including transcripts, OCR blocks, and metadata.

Models:
    TranscriptSegment: A segment of transcribed speech from the video
    OCRBlock: A block of text detected via optical character recognition
    VideoInsights: Complete video analysis results from Video Indexer
"""

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class TranscriptSegment(BaseModel):
    """
    A segment of transcribed speech from the video.
    
    This model represents a single contiguous segment of speech that has
    been transcribed by Azure Video Indexer.
    
    Attributes:
        segment_id: Unique identifier for the segment
        text: Transcribed text content
        start_time: Start timestamp (HH:MM:SS format)
        end_time: End timestamp (HH:MM:SS format)
        confidence: Transcription confidence score (0.0-1.0)
    
    Example:
        >>> segment = TranscriptSegment(
        ...     segment_id="transcript_001",
        ...     text="Welcome to our channel. Today we'll discuss...",
        ...     start_time="00:00:05",
        ...     end_time="00:00:15",
        ...     confidence=0.95
        ... )
    """
    
    segment_id: str = Field(
        ...,
        description="Unique identifier for the segment",
        min_length=1,
    )
    text: str = Field(
        ...,
        description="Transcribed text content",
        min_length=1,
    )
    start_time: str = Field(
        ...,
        description="Start timestamp (HH:MM:SS format)",
        pattern=r"^\d{2}:\d{2}:\d{2}$",
    )
    end_time: str = Field(
        ...,
        description="End timestamp (HH:MM:SS format)",
        pattern=r"^\d{2}:\d{2}:\d{2}$",
    )
    confidence: float = Field(
        ...,
        description="Transcription confidence score (0.0-1.0)",
        ge=0.0,
        le=1.0,
    )
    
    @property
    def duration_seconds(self) -> int:
        """Calculate segment duration in seconds."""
        return self._time_to_seconds(self.end_time) - self._time_to_seconds(self.start_time)
    
    @staticmethod
    def _time_to_seconds(time_str: str) -> int:
        """
        Convert HH:MM:SS format to total seconds.
        
        Args:
            time_str: Time string in HH:MM:SS format
            
        Returns:
            Total seconds as integer
        """
        parts = time_str.split(":")
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class OCRBlock(BaseModel):
    """
    A block of text detected via optical character recognition.
    
    This model represents text that was visually detected in the video
    frames, such as on-screen text, signs, or graphics.
    
    Attributes:
        block_id: Unique identifier for the OCR block
        text: Detected text content
        timestamp: Timestamp when the text appeared (HH:MM:SS format)
        confidence: OCR confidence score (0.0-1.0)
    
    Example:
        >>> ocr = OCRBlock(
        ...     block_id="ocr_001",
        ...     text="SPONSORED CONTENT",
        ...     timestamp="00:00:01",
        ...     confidence=0.98
        ... )
    """
    
    block_id: str = Field(
        ...,
        description="Unique identifier for the OCR block",
        min_length=1,
    )
    text: str = Field(
        ...,
        description="Detected text content",
        min_length=1,
    )
    timestamp: str = Field(
        ...,
        description="Timestamp when the text appeared (HH:MM:SS format)",
        pattern=r"^\d{2}:\d{2}:\d{2}$",
    )
    confidence: float = Field(
        ...,
        description="OCR confidence score (0.0-1.0)",
        ge=0.0,
        le=1.0,
    )
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")


class VideoInsights(BaseModel):
    """
    Complete video analysis results from Azure Video Indexer.
    
    This model aggregates all insights extracted from a video, including
    transcripts, OCR results, key phrases, and named entities.
    
    Attributes:
        video_id: Unique identifier for the video
        duration_seconds: Total video duration in seconds
        language: Detected language code (e.g., "en", "es", "fr")
        transcript: List of transcript segments
        ocr_blocks: List of OCR text blocks
        key_phrases: Extracted key phrases from the content
        named_entities: Recognized named entities (people, organizations, etc.)
    
    Example:
        >>> insights = VideoInsights(
        ...     video_id="vid_abc123",
        ...     duration_seconds=300,
        ...     language="en",
        ...     transcript=[segment1, segment2],
        ...     ocr_blocks=[ocr1],
        ...     key_phrases=["compliance", "financial regulations"],
        ...     named_entities=["SEC", "John Smith"]
        ... )
    """
    
    video_id: str = Field(
        ...,
        description="Unique identifier for the video",
        min_length=1,
    )
    duration_seconds: int = Field(
        ...,
        description="Total video duration in seconds",
        ge=1,
    )
    language: str = Field(
        default="en",
        description="Detected language code (e.g., 'en', 'es', 'fr')",
        min_length=2,
    )
    transcript: list[TranscriptSegment] = Field(
        default_factory=list,
        description="List of transcript segments",
    )
    ocr_blocks: list[OCRBlock] = Field(
        default_factory=list,
        description="List of OCR text blocks",
    )
    key_phrases: list[str] = Field(
        default_factory=list,
        description="Extracted key phrases from the content",
    )
    named_entities: list[str] = Field(
        default_factory=list,
        description="Recognized named entities (people, organizations, etc.)",
    )
    
    @property
    def duration_minutes(self) -> float:
        """Get video duration in minutes."""
        return self.duration_seconds / 60.0
    
    @property
    def transcript_count(self) -> int:
        """Get number of transcript segments."""
        return len(self.transcript)
    
    @property
    def ocr_count(self) -> int:
        """Get number of OCR blocks."""
        return len(self.ocr_blocks)
    
    @property
    def total_text_content(self) -> str:
        """
        Get combined text from transcript and OCR.
        
        Returns:
            Combined text content from all sources
        """
        transcript_text = " ".join(seg.text for seg in self.transcript)
        ocr_text = " ".join(block.text for block in self.ocr_blocks)
        return f"{transcript_text} {ocr_text}".strip()
    
    def get_segments_in_range(
        self,
        start_time: str,
        end_time: str,
    ) -> list[TranscriptSegment]:
        """
        Get transcript segments within a time range.
        
        Args:
            start_time: Start of range (HH:MM:SS)
            end_time: End of range (HH:MM:SS)
            
        Returns:
            List of segments within the range
        """
        start_sec = TranscriptSegment._time_to_seconds(start_time)
        end_sec = TranscriptSegment._time_to_seconds(end_time)
        
        return [
            seg for seg in self.transcript
            if (TranscriptSegment._time_to_seconds(seg.start_time) >= start_sec and
                TranscriptSegment._time_to_seconds(seg.end_time) <= end_sec)
        ]
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")
    
    @field_validator("language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        """Validate language code format."""
        if len(v) < 2:
            raise ValueError("Language code must be at least 2 characters")
        return v.lower()
