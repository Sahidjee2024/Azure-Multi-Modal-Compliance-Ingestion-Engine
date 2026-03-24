"""
Configuration settings for the Azure Multi-Modal Compliance Ingestion Engine.

This module provides a centralized configuration management system using pydantic-settings.
It reads environment variables from .env file and optionally fetches secrets from
Azure Key Vault at runtime.

Usage:
    from config.settings import settings
    
    # Access settings
    if settings.is_production:
        log.info("Running in production mode")
    
    # Access Azure OpenAI settings
    client = AzureOpenAIClient(
        endpoint=settings.AZURE_OPENAI_ENDPOINT,
        api_key=settings.AZURE_OPENAI_API_KEY,
    )
"""

import asyncio
import logging
from functools import cached_property
from typing import Any, ClassVar, Optional

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    """
    Application settings loaded from environment variables.
    
    This class defines all configuration parameters for the compliance engine,
    including Azure service credentials, application settings, and feature flags.
    
    Attributes:
        APP_ENV: Environment name (development, staging, production)
        LOG_LEVEL: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        MAX_VIDEO_DURATION_MINUTES: Maximum allowed video duration
        COMPLIANCE_RULES_CACHE_TTL_HOURS: Cache TTL for compliance rules
        MAX_PARALLEL_SEGMENT_WORKERS: Max concurrent GPT-4o calls
        WEBHOOK_SECRET: Secret key for HMAC webhook signatures
    
    Azure OpenAI:
        AZURE_OPENAI_ENDPOINT: Azure OpenAI service endpoint
        AZURE_OPENAI_API_KEY: API key for Azure OpenAI
        AZURE_OPENAI_GPT4O_DEPLOYMENT: GPT-4o deployment name
        AZURE_OPENAI_EMBEDDING_DEPLOYMENT: Embedding model deployment name
        AZURE_OPENAI_API_VERSION: API version for Azure OpenAI
    
    Azure Video Indexer:
        VIDEO_INDEXER_ACCOUNT_ID: Video Indexer account ID
        VIDEO_INDEXER_LOCATION: Video Indexer location
        VIDEO_INDEXER_SUBSCRIPTION_ID: Azure subscription ID
        VIDEO_INDEXER_RESOURCE_GROUP: Azure resource group name
    
    Azure Blob Storage:
        AZURE_STORAGE_CONNECTION_STRING: Storage account connection string
        AZURE_STORAGE_TEMP_CONTAINER: Container for temporary video files
        AZURE_STORAGE_REPORTS_CONTAINER: Container for final reports
    
    Azure AI Search:
        AZURE_SEARCH_ENDPOINT: Azure AI Search service endpoint
        AZURE_SEARCH_API_KEY: Admin API key for Azure AI Search
        AZURE_SEARCH_INDEX_NAME: Name of the compliance rules index
    
    Azure Key Vault:
        AZURE_KEY_VAULT_URL: Key Vault URL (optional)
    
    Azure Application Insights:
        APPLICATIONINSIGHTS_CONNECTION_STRING: App Insights connection string
    
    LangSmith:
        LANGCHAIN_TRACING_V2: Enable LangSmith tracing
        LANGCHAIN_API_KEY: LangSmith API key
        LANGCHAIN_PROJECT: LangSmith project name
    
    Redis / Celery:
        REDIS_URL: Redis connection URL for Celery broker
    """
    
    # -------------------------------------------------------------------------
    # Application Settings
    # -------------------------------------------------------------------------
    APP_ENV: str = Field(
        default="development",
        description="Environment name: development, staging, production",
    )
    LOG_LEVEL: str = Field(
        default="INFO",
        description="Logging level: DEBUG, INFO, WARNING, ERROR, CRITICAL",
    )
    MAX_VIDEO_DURATION_MINUTES: int = Field(
        default=60,
        ge=1,
        le=180,
        description="Maximum allowed video duration in minutes (1-180)",
    )
    COMPLIANCE_RULES_CACHE_TTL_HOURS: int = Field(
        default=24,
        ge=1,
        le=168,
        description="Cache TTL for compliance rules embedding in hours",
    )
    MAX_PARALLEL_SEGMENT_WORKERS: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum concurrent GPT-4o calls for segment processing",
    )
    WEBHOOK_SECRET: str = Field(
        default="",
        description="Secret key for HMAC signing webhook payloads",
    )
    
    # -------------------------------------------------------------------------
    # Azure OpenAI Settings
    # -------------------------------------------------------------------------
    AZURE_OPENAI_ENDPOINT: str = Field(
        default="",
        description="Azure OpenAI service endpoint",
    )
    AZURE_OPENAI_API_KEY: str = Field(
        default="",
        description="API key for Azure OpenAI",
    )
    AZURE_OPENAI_GPT4O_DEPLOYMENT: str = Field(
        default="gpt-4o",
        description="GPT-4o deployment name",
    )
    AZURE_OPENAI_EMBEDDING_DEPLOYMENT: str = Field(
        default="text-embedding-3-small",
        description="Embedding model deployment name",
    )
    AZURE_OPENAI_API_VERSION: str = Field(
        default="2024-02-01",
        description="API version for Azure OpenAI",
    )
    
    # -------------------------------------------------------------------------
    # Azure Video Indexer Settings
    # -------------------------------------------------------------------------
    VIDEO_INDEXER_ACCOUNT_ID: str = Field(
        default="",
        description="Video Indexer account ID",
    )
    VIDEO_INDEXER_LOCATION: str = Field(
        default="",
        description="Video Indexer location",
    )
    VIDEO_INDEXER_SUBSCRIPTION_ID: str = Field(
        default="",
        description="Azure subscription ID",
    )
    VIDEO_INDEXER_RESOURCE_GROUP: str = Field(
        default="",
        description="Azure resource group name",
    )
    
    # -------------------------------------------------------------------------
    # Azure Blob Storage Settings
    # -------------------------------------------------------------------------
    AZURE_STORAGE_CONNECTION_STRING: str = Field(
        default="",
        description="Storage account connection string",
    )
    AZURE_STORAGE_TEMP_CONTAINER: str = Field(
        default="temp-videos",
        description="Container for temporary video files",
    )
    AZURE_STORAGE_REPORTS_CONTAINER: str = Field(
        default="reports",
        description="Container for final reports",
    )
    
    # -------------------------------------------------------------------------
    # Azure AI Search Settings
    # -------------------------------------------------------------------------
    AZURE_SEARCH_ENDPOINT: str = Field(
        default="",
        description="Azure AI Search service endpoint",
    )
    AZURE_SEARCH_API_KEY: str = Field(
        default="",
        description="Admin API key for Azure AI Search",
    )
    AZURE_SEARCH_INDEX_NAME: str = Field(
        default="compliance-rules",
        description="Name of the compliance rules index",
    )
    
    # -------------------------------------------------------------------------
    # Azure Key Vault Settings
    # -------------------------------------------------------------------------
    AZURE_KEY_VAULT_URL: Optional[str] = Field(
        default=None,
        description="Key Vault URL (optional)",
    )
    
    # -------------------------------------------------------------------------
    # Azure Application Insights Settings
    # -------------------------------------------------------------------------
    APPLICATIONINSIGHTS_CONNECTION_STRING: Optional[str] = Field(
        default=None,
        description="App Insights connection string",
    )
    
    # -------------------------------------------------------------------------
    # LangSmith Settings
    # -------------------------------------------------------------------------
    LANGCHAIN_TRACING_V2: bool = Field(
        default=True,
        description="Enable LangSmith tracing",
    )
    LANGCHAIN_API_KEY: str = Field(
        default="",
        description="LangSmith API key",
    )
    LANGCHAIN_PROJECT: str = Field(
        default="compliance-engine",
        description="LangSmith project name",
    )
    
    # -------------------------------------------------------------------------
    # Redis / Celery Settings
    # -------------------------------------------------------------------------
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL for Celery broker",
    )
    
    # -------------------------------------------------------------------------
    # Optional Celery Settings
    # -------------------------------------------------------------------------
    CELERY_BROKER_URL: Optional[str] = Field(
        default=None,
        description="Celery broker URL (defaults to REDIS_URL)",
    )
    CELERY_RESULT_BACKEND: Optional[str] = Field(
        default=None,
        description="Celery result backend (defaults to REDIS_URL)",
    )
    
    # -------------------------------------------------------------------------
    # Optional Rate Limiting Settings
    # -------------------------------------------------------------------------
    RATE_LIMIT_DEFAULT: str = Field(
        default="60/minute",
        description="Default rate limit",
    )
    RATE_LIMIT_AUDIT: str = Field(
        default="5/minute",
        description="Rate limit for audit endpoint",
    )
    
    # -------------------------------------------------------------------------
    # Optional Database Settings
    # -------------------------------------------------------------------------
    DATABASE_URL: Optional[str] = Field(
        default=None,
        description="PostgreSQL database URL for production checkpointing",
    )
    
    # -------------------------------------------------------------------------
    # Class configuration
    # -------------------------------------------------------------------------
    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        protected_namespaces=(),
    )
    
    # -------------------------------------------------------------------------
    # Validators
    # -------------------------------------------------------------------------
    @field_validator("LOG_LEVEL")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate that LOG_LEVEL is a valid logging level."""
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if v.upper() not in valid_levels:
            raise ValueError(
                f"Invalid LOG_LEVEL: {v}. Must be one of {valid_levels}"
            )
        return v.upper()
    
    @field_validator("MAX_VIDEO_DURATION_MINUTES")
    @classmethod
    def validate_max_video_duration(cls, v: int) -> int:
        """Validate that MAX_VIDEO_DURATION_MINUTES is between 1 and 180."""
        if not 1 <= v <= 180:
            raise ValueError(
                "MAX_VIDEO_DURATION_MINUTES must be between 1 and 180"
            )
        return v
    
    @field_validator("MAX_PARALLEL_SEGMENT_WORKERS")
    @classmethod
    def validate_max_parallel_workers(cls, v: int) -> int:
        """Validate that MAX_PARALLEL_SEGMENT_WORKERS is between 1 and 20."""
        if not 1 <= v <= 20:
            raise ValueError(
                "MAX_PARALLEL_SEGMENT_WORKERS must be between 1 and 20"
            )
        return v
    
    # -------------------------------------------------------------------------
    # Model validators
    # -------------------------------------------------------------------------
    @model_validator(mode="after")
    def validate_required_azure_settings(self) -> "Settings":
        """Validate that required Azure settings are provided."""
        required_settings = [
            "AZURE_OPENAI_ENDPOINT",
            "AZURE_OPENAI_API_KEY",
            "VIDEO_INDEXER_ACCOUNT_ID",
            "AZURE_STORAGE_CONNECTION_STRING",
            "AZURE_SEARCH_ENDPOINT",
            "AZURE_SEARCH_API_KEY",
            "REDIS_URL",
        ]
        
        missing = []
        for setting in required_settings:
            if not getattr(self, setting):
                missing.append(setting)
        
        if missing and not self.AZURE_KEY_VAULT_URL:
            logger.warning(
                "Missing required Azure settings and no Key Vault URL provided. "
                "Set AZURE_KEY_VAULT_URL to fetch secrets from Key Vault at runtime."
            )
        
        return self
    
    # -------------------------------------------------------------------------
    # Properties
    # -------------------------------------------------------------------------
    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.APP_ENV.lower() == "production"
    
    @property
    def is_development(self) -> bool:
        """Check if running in development environment."""
        return self.APP_ENV.lower() == "development"
    
    @property
    def is_staging(self) -> bool:
        """Check if running in staging environment."""
        return self.APP_ENV.lower() == "staging"
    
    @property
    def celery_broker_url(self) -> str:
        """Get Celery broker URL (defaults to REDIS_URL)."""
        return self.CELERY_BROKER_URL or self.REDIS_URL
    
    @property
    def celery_result_backend(self) -> str:
        """Get Celery result backend (defaults to REDIS_URL)."""
        return self.CELERY_RESULT_BACKEND or self.REDIS_URL
    
    @property
    def use_key_vault(self) -> bool:
        """Check if Azure Key Vault is configured."""
        return bool(self.AZURE_KEY_VAULT_URL)
    
    @cached_property
    def _key_vault_secrets(self) -> dict[str, str]:
        """
        Fetch secrets from Azure Key Vault if configured.
        
        This is cached to avoid repeated Key Vault calls.
        Returns an empty dict if Key Vault is not configured or fetch fails.
        """
        if not self.AZURE_KEY_VAULT_URL:
            return {}
        
        try:
            from services.key_vault import KeyVaultService
            
            key_vault = KeyVaultService(self)
            
            # Define secrets to fetch from Key Vault
            secret_names = [
                "AZURE-OPENAI-ENDPOINT",
                "AZURE-OPENAI-API-KEY",
                "VIDEO-INDEXER-ACCOUNT-ID",
                "VIDEO-INDEXER-LOCATION",
                "VIDEO-INDEXER-SUBSCRIPTION-ID",
                "AZURE-STORAGE-CONNECTION-STRING",
                "AZURE-SEARCH-API-KEY",
                "APPLICATIONINSIGHTS-CONNECTION-STRING",
                "LANGCHAIN-API-KEY",
                "WEBHOOK-SECRET",
            ]
            
            secrets = asyncio.run(
                key_vault.get_secrets_batch(secret_names)
            )
            
            # Map Key Vault secret names to environment variable names
            secret_mapping = {
                "AZURE-OPENAI-ENDPOINT": "AZURE_OPENAI_ENDPOINT",
                "AZURE-OPENAI-API-KEY": "AZURE_OPENAI_API_KEY",
                "VIDEO-INDEXER-ACCOUNT-ID": "VIDEO_INDEXER_ACCOUNT_ID",
                "VIDEO-INDEXER-LOCATION": "VIDEO_INDEXER_LOCATION",
                "VIDEO-INDEXER-SUBSCRIPTION-ID": "VIDEO_INDEXER_SUBSCRIPTION_ID",
                "AZURE-STORAGE-CONNECTION-STRING": "AZURE_STORAGE_CONNECTION_STRING",
                "AZURE-SEARCH-API-KEY": "AZURE_SEARCH_API_KEY",
                "APPLICATIONINSIGHTS-CONNECTION-STRING": "APPLICATIONINSIGHTS_CONNECTION_STRING",
                "LANGCHAIN-API-KEY": "LANGCHAIN_API_KEY",
                "WEBHOOK-SECRET": "WEBHOOK_SECRET",
            }
            
            return {
                secret_mapping[k]: v
                for k, v in secrets.items()
                if k in secret_mapping
            }
            
        except Exception as e:
            logger.error(f"Failed to fetch secrets from Key Vault: {e}")
            return {}
    
    def get_secret(self, name: str) -> Optional[str]:
        """
        Get a secret value from Key Vault cache or environment.
        
        Args:
            name: The environment variable name to fetch.
            
        Returns:
            The secret value if found, None otherwise.
        """
        if self.use_key_vault:
            return self._key_vault_secrets.get(name)
        return None
    
    # -------------------------------------------------------------------------
    # Model post-init
    # -------------------------------------------------------------------------
    def model_post_init(self, __context: Any) -> None:
        """
        Initialize settings after model validation.
        
        Fetches secrets from Azure Key Vault if configured and overlays them
        onto the settings instance.
        """
        if self.use_key_vault:
            logger.info(
                "Azure Key Vault configured, fetching secrets...",
                extra={"key_vault_url": self.AZURE_KEY_VAULT_URL},
            )
            
            # Access the cached secrets to trigger fetch
            _ = self._key_vault_secrets
            logger.info("Successfully fetched secrets from Key Vault")


# =============================================================================
# Singleton instance
# =============================================================================
settings = Settings()
