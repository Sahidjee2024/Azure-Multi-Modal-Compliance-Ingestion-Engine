"""
Azure Video Indexer service for the Compliance Engine.

This module provides async operations for submitting videos to Video Indexer,
polling for processing completion, and retrieving insights.

Usage:
    from services import VideoIndexerService
    from config import settings
    
    indexer = VideoIndexerService(settings)
    
    # Submit a video for processing
    video_id = await indexer.submit_video(sas_url, "my_video.mp4")
    
    # Wait for processing to complete
    await indexer.poll_until_processed(video_id, timeout_minutes=30)
    
    # Get the insights
    insights = await indexer.get_insights(video_id)
"""

import asyncio
from datetime import datetime, timezone
from typing import Any, Optional

import aiohttp
import structlog
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings
from models.video import OCRBlock, TranscriptSegment, VideoInsights

log = structlog.get_logger(__name__)


class VideoIndexerService:
    """
    Async service for Azure Video Indexer operations.
    
    This class provides methods for submitting videos, polling for processing
    status, and retrieving transcription/OCR insights.
    
    Attributes:
        settings: Application settings instance
        account_id: Video Indexer account ID
        location: Video Indexer location
        subscription_id: Azure subscription ID
        resource_group: Azure resource group name
    
    Example:
        >>> service = VideoIndexerService(settings)
        >>> video_id = await service.submit_video(sas_url, "video.mp4")
    """
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Video Indexer service.
        
        Args:
            settings: Application settings with Azure credentials
        """
        self.settings = settings
        self.account_id = settings.VIDEO_INDEXER_ACCOUNT_ID
        self.location = settings.VIDEO_INDEXER_LOCATION
        self.subscription_id = settings.VIDEO_INDEXER_SUBSCRIPTION_ID
        self.resource_group = settings.VIDEO_INDEXER_RESOURCE_GROUP
        
        self._access_token: Optional[str] = None
        self._token_expiry: Optional[datetime] = None
        
        log.info(
            "video_indexer.initialized",
            account_id=self.account_id,
            location=self.location,
        )
    
    @property
    def base_url(self) -> str:
        """Get the base API URL for Video Indexer."""
        return f"https://api.videoindexer.ai/{self.location}/Accounts/{self.account_id}/Videos"
    
    @property
    def access_token_url(self) -> str:
        """Get the access token URL."""
        return (
            f"https://api.videoindexer.ai/{self.location}"
            f"/Accounts/{self.account_id}/AccessToken"
        )
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def get_access_token(self) -> str:
        """
        Get or refresh the Video Indexer access token.
        
        Returns:
            Valid access token string
            
        Raises:
            aiohttp.ClientError: If the token request fails
        """
        # Check if we have a valid cached token
        if (
            self._access_token
            and self._token_expiry
            and datetime.now(timezone.utc) < self._token_expiry
        ):
            return self._access_token
        
        log.info("video_indexer.token.refreshing")
        
        async with aiohttp.ClientSession() as session:
            params = {
                "allowEdit": "false",
            }
            
            headers = {
                "Ocp-Apim-Subscription-Key": self.subscription_id,
            }
            
            async with session.get(
                self.access_token_url,
                params=params,
                headers=headers,
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    log.error(
                        "video_indexer.token.failed",
                        status=response.status,
                        error=error_text,
                    )
                    raise aiohttp.ClientError(
                        f"Failed to get access token: {response.status} - {error_text}"
                    )
                
                self._access_token = await response.text()
                # Token expires in 1 hour, cache for 50 minutes
                self._token_expiry = datetime.now(timezone.utc) + timedelta(minutes=50)
                
                log.info("video_indexer.token.refreshed")
                return self._access_token
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def submit_video(
        self,
        sas_url: str,
        video_name: str,
    ) -> str:
        """
        Submit a video to Video Indexer for processing.
        
        Args:
            sas_url: SAS URL of the video in blob storage
            video_name: Display name for the video
            
        Returns:
            Video Indexer video ID
            
        Raises:
            aiohttp.ClientError: If the submission fails
        """
        access_token = await self.get_access_token()
        
        log.info(
            "video_indexer.submit.started",
            video_name=video_name,
            sas_url=sas_url[:50] + "...",
        )
        
        async with aiohttp.ClientSession() as session:
            params = {
                "accessToken": access_token,
                "name": video_name,
                "description": "Compliance audit video",
                "privacy": "private",
            }
            
            headers = {
                "Content-Type": "application/json",
            }
            
            body = {
                "fileName": video_name,
                "description": "Compliance audit video",
                "type": "File",
                "source": {
                    "type": "sasToken",
                    "sasToken": sas_url,
                },
            }
            
            async with session.post(
                self.base_url,
                params=params,
                headers=headers,
                json=body,
            ) as response:
                if response.status not in (200, 201):
                    error_text = await response.text()
                    log.error(
                        "video_indexer.submit.failed",
                        status=response.status,
                        error=error_text,
                    )
                    raise aiohttp.ClientError(
                        f"Failed to submit video: {response.status} - {error_text}"
                    )
                
                result = await response.json()
                video_id = result.get("id")
                
                if not video_id:
                    raise ValueError("Video Indexer did not return a video ID")
                
                log.info(
                    "video_indexer.submit.completed",
                    video_name=video_name,
                    video_id=video_id,
                )
                
                return video_id
    
    async def poll_until_processed(
        self,
        video_id: str,
        timeout_minutes: int = 30,
    ) -> None:
        """
        Poll Video Indexer until the video is fully processed.
        
        Uses async sleep (non-blocking) with 30-second polling intervals.
        
        Args:
            video_id: Video Indexer video ID
            timeout_minutes: Maximum time to wait in minutes
            
        Raises:
            asyncio.TimeoutError: If processing exceeds timeout
            aiohttp.ClientError: If status check fails
            ValueError: If video enters a failed state
        """
        log.info(
            "video_indexer.poll.started",
            video_id=video_id,
            timeout_minutes=timeout_minutes,
        )
        
        start_time = datetime.now(timezone.utc)
        timeout_delta = timedelta(minutes=timeout_minutes)
        poll_interval = 30  # seconds
        
        while True:
            # Check timeout
            elapsed = datetime.now(timezone.utc) - start_time
            if elapsed > timeout_delta:
                log.error(
                    "video_indexer.poll.timeout",
                    video_id=video_id,
                    elapsed_seconds=elapsed.total_seconds(),
                )
                raise asyncio.TimeoutError(
                    f"Video processing timed out after {timeout_minutes} minutes"
                )
            
            # Get status
            status = await self.get_video_status(video_id)
            state = status.get("state", "").lower()
            
            log.info(
                "video_indexer.poll.status",
                video_id=video_id,
                state=state,
                elapsed_seconds=elapsed.total_seconds(),
            )
            
            # Check terminal states
            if state == "processed":
                log.info(
                    "video_indexer.poll.completed",
                    video_id=video_id,
                    total_seconds=elapsed.total_seconds(),
                )
                return
            
            if state in ("failed", "error", "deleted"):
                error_message = status.get("error", {}).get("message", "Unknown error")
                log.error(
                    "video_indexer.poll.failed",
                    video_id=video_id,
                    state=state,
                    error=error_message,
                )
                raise ValueError(f"Video processing failed: {error_message}")
            
            # Wait before next poll (async, non-blocking)
            await asyncio.sleep(poll_interval)
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def get_video_status(self, video_id: str) -> dict[str, Any]:
        """
        Get the current status of a video.
        
        Args:
            video_id: Video Indexer video ID
            
        Returns:
            Status dictionary from Video Indexer
            
        Raises:
            aiohttp.ClientError: If the request fails
        """
        access_token = await self.get_access_token()
        
        async with aiohttp.ClientSession() as session:
            params = {
                "accessToken": access_token,
            }
            
            async with session.get(
                f"{self.base_url}/{video_id}",
                params=params,
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    raise aiohttp.ClientError(
                        f"Failed to get video status: {response.status} - {error_text}"
                    )
                
                return await response.json()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    async def get_insights(self, video_id: str) -> VideoInsights:
        """
        Get the full insights for a processed video.
        
        Args:
            video_id: Video Indexer video ID
            
        Returns:
            VideoInsights instance with transcripts, OCR, and metadata
            
        Raises:
            aiohttp.ClientError: If the request fails
            ValueError: If insights cannot be parsed
        """
        access_token = await self.get_access_token()
        
        log.info(
            "video_indexer.insights.fetching",
            video_id=video_id,
        )
        
        async with aiohttp.ClientSession() as session:
            params = {
                "accessToken": access_token,
                "language": "en",  # Default to English
            }
            
            async with session.get(
                f"{self.base_url}/{video_id}/Insights",
                params=params,
            ) as response:
                if response.status != 200:
                    error_text = await response.text()
                    log.error(
                        "video_indexer.insights.failed",
                        video_id=video_id,
                        status=response.status,
                        error=error_text,
                    )
                    raise aiohttp.ClientError(
                        f"Failed to get insights: {response.status} - {error_text}"
                    )
                
                data = await response.json()
                
        # Parse insights into VideoInsights model
        insights = self._parse_insights(video_id, data)
        
        log.info(
            "video_indexer.insights.fetched",
            video_id=video_id,
            duration_seconds=insights.duration_seconds,
            transcript_segments=len(insights.transcript),
            ocr_blocks=len(insights.ocr_blocks),
        )
        
        return insights
    
    def _parse_insights(
        self,
        video_id: str,
        data: dict[str, Any],
    ) -> VideoInsights:
        """
        Parse Video Indexer insights into VideoInsights model.
        
        Args:
            video_id: Video Indexer video ID
            data: Raw insights JSON from Video Indexer
            
        Returns:
            VideoInsights instance
        """
        # Extract duration
        duration_seconds = int(data.get("durationInSeconds", 0))
        
        # Extract language
        language = data.get("languageId", "en")
        
        # Parse transcript segments
        transcript = []
        transcripts_data = data.get("transcript", [])
        
        for i, segment in enumerate(transcripts_data):
            start = segment.get("startTimeInSeconds", 0)
            end = segment.get("endTimeInSeconds", 0)
            
            transcript.append(TranscriptSegment(
                segment_id=f"transcript_{i:04d}",
                text=segment.get("text", ""),
                start_time=self._seconds_to_timestamp(start),
                end_time=self._seconds_to_timestamp(end),
                confidence=segment.get("confidence", 0.0),
            ))
        
        # Parse OCR blocks
        ocr_blocks = []
        ocr_data = data.get("ocr", [])
        
        for i, block in enumerate(ocr_data):
            for line in block.get("lines", []):
                text = line.get("text", "")
                if text:
                    ocr_blocks.append(OCRBlock(
                        block_id=f"ocr_{i:04d}",
                        text=text,
                        timestamp=self._seconds_to_timestamp(
                            line.get("startTimeInSeconds", 0)
                        ),
                        confidence=line.get("confidence", 0.0),
                    ))
        
        # Extract key phrases
        key_phrases = [
            phrase.get("text", "")
            for phrase in data.get("keyPhrases", [])
        ]
        
        # Extract named entities
        named_entities = [
            entity.get("name", "")
            for entity in data.get("entities", [])
        ]
        
        return VideoInsights(
            video_id=video_id,
            duration_seconds=duration_seconds,
            language=language,
            transcript=transcript,
            ocr_blocks=ocr_blocks,
            key_phrases=key_phrases,
            named_entities=named_entities,
        )
    
    @staticmethod
    def _seconds_to_timestamp(seconds: float) -> str:
        """
        Convert seconds to HH:MM:SS timestamp format.
        
        Args:
            seconds: Time in seconds
            
        Returns:
            Timestamp string in HH:MM:SS format
        """
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    
    async def estimate_processing_time(
        self,
        duration_seconds: int,
    ) -> int:
        """
        Estimate Video Indexer processing time.
        
        As a rule of thumb, Video Indexer takes roughly 1x the video duration.
        
        Args:
            duration_seconds: Video duration in seconds
            
        Returns:
            Estimated processing time in seconds
        """
        # Base estimate: 1x duration
        estimate = duration_seconds
        
        # Add minimum overhead (30 seconds for small videos)
        estimate = max(estimate, 30)
        
        # Add 20% buffer
        estimate = int(estimate * 1.2)
        
        log.info(
            "video_indexer.estimate",
            duration_seconds=duration_seconds,
            estimated_seconds=estimate,
        )
        
        return estimate
    
    async def close(self) -> None:
        """Clean up resources."""
        self._access_token = None
        self._token_expiry = None
        log.info("video_indexer.closed")


# Import timedelta at module level
from datetime import timedelta
