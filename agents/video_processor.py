"""
Video Processor Node for the Compliance Engine.

This LangGraph node handles video download, upload to Azure Blob Storage,
submission to Azure Video Indexer, and extraction of video insights.

Node Flow:
1. Validate URL and extract metadata via yt-dlp
2. Check video duration against MAX_VIDEO_DURATION_MINUTES
3. Download video (720p max quality)
4. Upload to Azure Blob Storage
5. Submit to Azure Video Indexer
6. Poll until processing complete
7. Fetch insights (transcript, OCR, key phrases)
8. Cleanup temp files
9. Store insights in state

Usage:
    from agents.video_processor import video_processor_node

    state = await video_processor_node(initial_state)
"""

import asyncio
import logging
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yt_dlp
from langchain_community.utils.user_agent import get_user_agent

from agents.state import ComplianceState, add_node_progress
from config.settings import settings
from models.audit import CostEstimate
from services.app_insights import AppInsightsService
from services.blob_storage import BlobStorageService
from services.video_indexer import VideoIndexerService

logger = logging.getLogger(__name__)

# Initialize services
blob_service = BlobStorageService(settings)
video_indexer_service = VideoIndexerService(settings)
app_insights = AppInsightsService(settings)


# =============================================================================
# Video Processor Node
# =============================================================================


async def video_processor_node(state: ComplianceState) -> ComplianceState:
    """
    Process video: download, upload, index, and extract insights.

    This is Node 1 in the LangGraph compliance audit pipeline. It handles
    all video-related processing before compliance analysis can begin.

    Args:
        state: Current compliance state with video_url and job_id

    Returns:
        Updated state with video_insights populated

    Raises:
        Exception: Sets state["error"] on failure

    Example:
        >>> state: ComplianceState = {
        ...     "job_id": "job_123",
        ...     "video_url": "https://youtube.com/watch?v=xyz",
        ...     ...
        ... }
        >>> result = await video_processor_node(state)
        >>> print(result["video_insights"].duration_seconds)
    """
    job_id = state.get("job_id", "unknown")
    video_url = state.get("video_url", "")

    logger.info(
        "video_processor.started",
        extra={
            "job_id": job_id,
            "video_url": video_url,
        },
    )

    # Add progress tracking
    state = add_node_progress(state, "video_processor", "running")

    temp_dir = None
    temp_video_path = None

    try:
        # Step 1: Extract metadata without downloading
        logger.info("video_processor.metadata_extraction_started")
        metadata = await _extract_video_metadata(video_url)

        # Step 2: Validate video duration
        duration_seconds = metadata.get("duration", 0)
        duration_minutes = duration_seconds / 60

        if duration_minutes > settings.MAX_VIDEO_DURATION_MINUTES:
            raise ValueError(
                f"Video duration ({duration_minutes:.1f} min) exceeds "
                f"maximum allowed ({settings.MAX_VIDEO_DURATION_MINUTES} min)"
            )

        # Extract channel_id and video_id for report versioning
        channel_id = metadata.get("channel_id", "unknown_channel")
        video_id = metadata.get("id", "unknown_video")
        state["channel_id"] = channel_id
        state["video_id"] = video_id

        logger.info(
            "video_processor.metadata_extracted",
            extra={
                "video_id": video_id,
                "channel_id": channel_id,
                "duration_seconds": duration_seconds,
                "title": metadata.get("title", "Unknown"),
            },
        )

        # Step 3: Build cost estimate
        cost_estimate = CostEstimate.from_video_duration(
            duration_minutes=int(duration_minutes) + 1  # Round up
        )
        state["cost_estimate"] = cost_estimate

        logger.info(
            "video_processor.cost_estimate_calculated",
            extra={
                "estimated_usd": cost_estimate.estimated_usd,
                "estimated_tokens": cost_estimate.estimated_tokens,
            },
        )

        # Step 4: Download video
        logger.info("video_processor.download_started")
        temp_dir = tempfile.mkdtemp(prefix=f"compliance_{job_id}_")
        temp_video_path = Path(temp_dir) / f"{video_id}.mp4"

        await _download_video(video_url, temp_video_path)

        logger.info(
            "video_processor.download_completed",
            extra={
                "video_path": str(temp_video_path),
                "file_size_mb": temp_video_path.stat().st_size / (1024 * 1024),
            },
        )

        # Step 5: Upload to Blob Storage
        logger.info("video_processor.blob_upload_started")
        blob_name = f"temp-videos/{job_id}/{video_id}.mp4"
        sas_url = await blob_service.upload_video(temp_video_path, blob_name)

        logger.info(
            "video_processor.blob_upload_completed",
            extra={"blob_name": blob_name},
        )

        # Step 6: Submit to Video Indexer
        logger.info("video_processor.indexer_submission_started")
        indexer_video_id = await video_indexer_service.submit_video(
            sas_url=sas_url,
            video_name=f"{job_id}_{video_id}",
        )

        logger.info(
            "video_processor.indexer_submission_completed",
            extra={"indexer_video_id": indexer_video_id},
        )

        # Step 7: Poll until processed
        logger.info("video_processor.indexer_polling_started")
        await video_indexer_service.poll_until_processed(
            video_id=indexer_video_id,
            timeout_minutes=30,
        )

        logger.info("video_processor.indexer_polling_completed")

        # Step 8: Fetch insights
        logger.info("video_processor.insights_fetch_started")
        video_insights = await video_indexer_service.get_insights(
            video_id=indexer_video_id
        )

        state["video_insights"] = video_insights

        logger.info(
            "video_processor.insights_extracted",
            extra={
                "transcript_segments": len(video_insights.transcript),
                "ocr_blocks": len(video_insights.ocr_blocks),
                "key_phrases": len(video_insights.key_phrases),
                "language": video_insights.language,
            },
        )

        # Step 9: Cleanup temp files
        logger.info("video_processor.cleanup_started")
        await _cleanup_temp_files(temp_video_path, temp_dir)

        # Delete from blob storage as well (no longer needed after indexing)
        await blob_service.delete_blob(blob_name, settings.AZURE_STORAGE_TEMP_CONTAINER)

        logger.info("video_processor.cleanup_completed")

        # Track metrics
        app_insights.track_metric(
            "video.duration_minutes",
            duration_minutes,
            properties={
                "job_id": job_id,
                "video_id": video_id,
            },
        )
        app_insights.track_metric(
            "video.segments_count",
            len(video_insights.transcript),
            properties={"job_id": job_id},
        )

        # Mark node as completed
        state = add_node_progress(state, "video_processor", "completed")

        logger.info(
            "video_processor.completed",
            extra={
                "job_id": job_id,
                "duration_seconds": duration_seconds,
                "segments": len(video_insights.transcript),
            },
        )

        return state

    except Exception as e:
        logger.exception(
            "video_processor.failed",
            extra={
                "job_id": job_id,
                "error": str(e),
            },
        )

        # Track exception
        app_insights.track_exception(
            e,
            properties={
                "job_id": job_id,
                "node": "video_processor",
            },
        )

        # Mark node as failed
        state = add_node_progress(
            state, "video_processor", "failed", error_message=str(e)
        )

        # Set error in state
        state["error"] = f"Video processor failed: {str(e)}"

        # Cleanup on error
        if temp_video_path and temp_video_path.exists():
            try:
                temp_video_path.unlink()
            except Exception:
                pass

        if temp_dir and Path(temp_dir).exists():
            try:
                Path(temp_dir).rmdir()
            except Exception:
                pass

        return state


# =============================================================================
# Helper Functions
# =============================================================================


async def _extract_video_metadata(video_url: str) -> dict:
    """
    Extract video metadata without downloading.

    Uses yt-dlp to fetch video information including duration,
    title, channel, and video ID.

    Args:
        video_url: YouTube URL to extract metadata from

    Returns:
        Dictionary with video metadata

    Raises:
        Exception: If metadata extraction fails
    """

    def _extract() -> dict:
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "user_agent": get_user_agent(),
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=False)
                return {
                    "id": info.get("id", ""),
                    "title": info.get("title", ""),
                    "channel": info.get("channel", ""),
                    "channel_id": info.get("channel_id", ""),
                    "duration": info.get("duration", 0),
                    "upload_date": info.get("upload_date", ""),
                    "view_count": info.get("view_count", 0),
                }
        except yt_dlp.utils.DownloadError as e:
            raise Exception(f"Failed to extract video metadata: {e}")

    # Run in executor to avoid blocking
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _extract)


async def _download_video(video_url: str, output_path: Path) -> None:
    """
    Download video from YouTube.

    Downloads video at 720p max quality with best audio.

    Args:
        video_url: YouTube URL to download
        output_path: Local path to save video

    Raises:
        Exception: If download fails
    """

    def _download() -> None:
        ydl_opts = {
            "format": "bestvideo[height<=720]+bestaudio/best[height<=720]",
            "outtmpl": str(output_path),
            "quiet": True,
            "no_warnings": True,
            "user_agent": get_user_agent(),
            "merge_output_format": "mp4",
        }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([video_url])
        except yt_dlp.utils.DownloadError as e:
            raise Exception(f"Failed to download video: {e}")

    # Run in executor to avoid blocking
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _download)


async def _cleanup_temp_files(video_path: Path | None, temp_dir: str | None) -> None:
    """
    Clean up temporary video files.

    Args:
        video_path: Path to video file to delete
        temp_dir: Path to temp directory to remove
    """
    try:
        if video_path and video_path.exists():
            video_path.unlink()
            logger.debug(f"Deleted temp video file: {video_path}")

        if temp_dir and Path(temp_dir).exists():
            Path(temp_dir).rmdir()
            logger.debug(f"Deleted temp directory: {temp_dir}")

    except Exception as e:
        logger.warning(f"Cleanup failed: {e}")
