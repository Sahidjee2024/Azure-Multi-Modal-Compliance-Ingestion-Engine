"""
Azure Blob Storage service for the Compliance Engine.

This module provides async operations for uploading and retrieving videos
and compliance reports from Azure Blob Storage.

Usage:
    from services import BlobStorageService
    from config import settings
    
    storage = BlobStorageService(settings)
    
    # Upload a video
    sas_url = await storage.upload_video(
        local_path=Path("/tmp/video.mp4"),
        blob_name="videos/abc123.mp4"
    )
    
    # Upload a report
    await storage.upload_report(report, "reports/job_123.json")
"""

import json
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Optional

import structlog
from azure.core.exceptions import AzureError, ResourceExistsError
from azure.storage.blob.aio import (
    BlobServiceClient,
    ContainerClient,
)
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings
from models.compliance import ComplianceReport

log = structlog.get_logger(__name__)


class BlobStorageService:
    """
    Async service for Azure Blob Storage operations.
    
    This class provides methods for uploading and downloading blobs,
    with automatic retry logic and structured logging.
    
    Attributes:
        settings: Application settings instance
        temp_container: Container name for temporary video files
        reports_container: Container name for compliance reports
    
    Example:
        >>> service = BlobStorageService(settings)
        >>> await service.upload_video(video_path, "video.mp4")
    """
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Blob Storage service.
        
        Args:
            settings: Application settings with Azure credentials
        """
        self.settings = settings
        self.temp_container = settings.AZURE_STORAGE_TEMP_CONTAINER
        self.reports_container = settings.AZURE_STORAGE_REPORTS_CONTAINER
        self.connection_string = settings.AZURE_STORAGE_CONNECTION_STRING
        
        self._blob_service_client: Optional[BlobServiceClient] = None
        
        log.info(
            "blob_storage.initialized",
            temp_container=self.temp_container,
            reports_container=self.reports_container,
        )
    
    @property
    async def blob_service_client(self) -> BlobServiceClient:
        """Get or create the BlobServiceClient."""
        if self._blob_service_client is None:
            self._blob_service_client = BlobServiceClient.from_connection_string(
                self.connection_string
            )
        return self._blob_service_client
    
    async def get_container_client(
        self,
        container_name: str,
    ) -> ContainerClient:
        """
        Get a container client for the specified container.
        
        Args:
            container_name: Name of the container
            
        Returns:
            ContainerClient instance
        """
        client = await self.blob_service_client
        return client.get_container_client(container_name)
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def upload_video(
        self,
        local_path: Path,
        blob_name: str,
    ) -> str:
        """
        Upload a video file to blob storage and return a SAS URL.
        
        Args:
            local_path: Path to the local video file
            blob_name: Name for the blob in storage
            
        Returns:
            SAS URL for accessing the uploaded video
            
        Raises:
            AzureError: If the upload fails after retries
        """
        container_client = await self.get_container_client(self.temp_container)
        
        log.info(
            "blob_storage.upload.started",
            container=self.temp_container,
            blob_name=blob_name,
            file_size=local_path.stat().st_size if local_path.exists() else 0,
        )
        
        try:
            # Read and upload the file
            async with local_path.open("rb") as f:
                await container_client.upload_blob(
                    name=blob_name,
                    data=f,
                    overwrite=True,
                )
            
            # Generate SAS URL (valid for 24 hours)
            from azure.storage.blob import generate_blob_sas, BlobSasPermissions
            
            sas_token = generate_blob_sas(
                account_name=self._extract_account_name(),
                container_name=self.temp_container,
                blob_name=blob_name,
                account_key=self._extract_account_key(),
                permission=BlobSasPermissions(read=True),
                expiry=datetime.now(timezone.utc) + timedelta(hours=24),
            )
            
            sas_url = (
                f"https://{self._extract_account_name()}.blob.core.windows.net/"
                f"{self.temp_container}/{blob_name}?{sas_token}"
            )
            
            log.info(
                "blob_storage.upload.completed",
                container=self.temp_container,
                blob_name=blob_name,
                sas_url=sas_url,
            )
            
            return sas_url
            
        except AzureError as e:
            log.error(
                "blob_storage.upload.failed",
                container=self.temp_container,
                blob_name=blob_name,
                error=str(e),
            )
            raise
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def upload_report(
        self,
        report: ComplianceReport,
        path: str,
    ) -> str:
        """
        Upload a compliance report to blob storage.
        
        Args:
            report: ComplianceReport instance to upload
            path: Blob path (e.g., "channel_id/video_id/timestamp.json")
            
        Returns:
            URL of the uploaded report
            
        Raises:
            AzureError: If the upload fails after retries
        """
        container_client = await self.get_container_client(self.reports_container)
        
        log.info(
            "blob_storage.upload_report.started",
            container=self.reports_container,
            path=path,
            job_id=report.job_id,
        )
        
        try:
            # Serialize report to JSON
            report_data = json.dumps(
                report.to_dict(),
                indent=2,
                default=str,
            ).encode("utf-8")
            
            # Upload the report
            await container_client.upload_blob(
                name=path,
                data=BytesIO(report_data),
                overwrite=True,
                content_settings={"content_type": "application/json"},
            )
            
            report_url = (
                f"https://{self._extract_account_name()}.blob.core.windows.net/"
                f"{self.reports_container}/{path}"
            )
            
            log.info(
                "blob_storage.upload_report.completed",
                container=self.reports_container,
                path=path,
                report_url=report_url,
            )
            
            return report_url
            
        except AzureError as e:
            log.error(
                "blob_storage.upload_report.failed",
                container=self.reports_container,
                path=path,
                job_id=report.job_id,
                error=str(e),
            )
            raise
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def delete_blob(
        self,
        blob_name: str,
        container: Optional[str] = None,
    ) -> None:
        """
        Delete a blob from storage.
        
        Args:
            blob_name: Name of the blob to delete
            container: Container name (defaults to temp container)
            
        Raises:
            AzureError: If the deletion fails after retries
        """
        container_name = container or self.temp_container
        container_client = await self.get_container_client(container_name)
        
        log.info(
            "blob_storage.delete.started",
            container=container_name,
            blob_name=blob_name,
        )
        
        try:
            await container_client.delete_blob(blob_name)
            
            log.info(
                "blob_storage.delete.completed",
                container=container_name,
                blob_name=blob_name,
            )
            
        except AzureError as e:
            log.error(
                "blob_storage.delete.failed",
                container=container_name,
                blob_name=blob_name,
                error=str(e),
            )
            raise
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def get_report(self, path: str) -> ComplianceReport:
        """
        Download and parse a compliance report from blob storage.
        
        Args:
            path: Blob path to the report
            
        Returns:
            Parsed ComplianceReport instance
            
        Raises:
            AzureError: If the download fails after retries
            ValueError: If the report JSON is invalid
        """
        container_client = await self.get_container_client(self.reports_container)
        
        log.info(
            "blob_storage.download_report.started",
            container=self.reports_container,
            path=path,
        )
        
        try:
            # Download the blob
            downloader = await container_client.download_blob(path)
            content = await downloader.readall()
            
            # Parse JSON
            report_data = json.loads(content.decode("utf-8"))
            report = ComplianceReport(**report_data)
            
            log.info(
                "blob_storage.download_report.completed",
                container=self.reports_container,
                path=path,
                job_id=report.job_id,
            )
            
            return report
            
        except AzureError as e:
            log.error(
                "blob_storage.download_report.failed",
                container=self.reports_container,
                path=path,
                error=str(e),
            )
            raise
        except json.JSONDecodeError as e:
            log.error(
                "blob_storage.download_report.invalid_json",
                container=self.reports_container,
                path=path,
                error=str(e),
            )
            raise ValueError(f"Invalid report JSON: {e}")
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def list_reports_for_channel(
        self,
        channel_id: str,
    ) -> list[str]:
        """
        List all reports for a specific channel.
        
        Args:
            channel_id: Channel identifier
            
        Returns:
            List of blob paths for reports
            
        Raises:
            AzureError: If the list operation fails after retries
        """
        container_client = await self.get_container_client(self.reports_container)
        
        log.info(
            "blob_storage.list_reports.started",
            container=self.reports_container,
            channel_id=channel_id,
        )
        
        try:
            blobs = []
            prefix = f"{channel_id}/"
            
            async for blob in container_client.list_blobs(name_starts_with=prefix):
                blobs.append(blob.name)
            
            log.info(
                "blob_storage.list_reports.completed",
                container=self.reports_container,
                channel_id=channel_id,
                count=len(blobs),
            )
            
            return blobs
            
        except AzureError as e:
            log.error(
                "blob_storage.list_reports.failed",
                container=self.reports_container,
                channel_id=channel_id,
                error=str(e),
            )
            raise
    
    def _extract_account_name(self) -> str:
        """
        Extract storage account name from connection string.
        
        Returns:
            Storage account name
        """
        # Connection string format: DefaultEndpointsProtocol=...;AccountName=xxx;...
        parts = self.connection_string.split(";")
        for part in parts:
            if part.startswith("AccountName="):
                return part.split("=", 1)[1]
        raise ValueError("Could not extract account name from connection string")
    
    def _extract_account_key(self) -> str:
        """
        Extract storage account key from connection string.
        
        Returns:
            Storage account key
        """
        # Connection string format: ...;AccountKey=xxx;...
        parts = self.connection_string.split(";")
        for part in parts:
            if part.startswith("AccountKey="):
                return part.split("=", 1)[1]
        raise ValueError("Could not extract account key from connection string")
    
    async def close(self) -> None:
        """Close the blob service client connection."""
        if self._blob_service_client:
            await self._blob_service_client.close()
            self._blob_service_client = None
            log.info("blob_storage.closed")
