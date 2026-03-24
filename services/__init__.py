"""
Azure service clients for the Compliance Engine.

This module exports all service classes for use throughout the application.

Usage:
    from services import (
        BlobStorageService,
        VideoIndexerService,
        AISearchService,
        AzureOpenAIService,
        KeyVaultService,
        AppInsightsService,
    )
"""

from services.ai_search import AISearchService
from services.app_insights import (
    AppInsightsService,
    get_service,
    track_event,
    track_exception,
    track_metric,
)
from services.azure_openai import AzureOpenAIService
from services.blob_storage import BlobStorageService
from services.key_vault import KeyVaultService
from services.video_indexer import VideoIndexerService

__all__ = [
    # Azure services
    "BlobStorageService",
    "VideoIndexerService",
    "AISearchService",
    "AzureOpenAIService",
    "KeyVaultService",
    "AppInsightsService",
    # Convenience functions
    "get_service",
    "track_event",
    "track_metric",
    "track_exception",
]
