"""
Azure Key Vault service for the Compliance Engine.

This module provides async operations for fetching secrets from
Azure Key Vault at runtime.

Usage:
    from services import KeyVaultService
    from config import settings
    
    vault = KeyVaultService(settings)
    
    # Get a single secret
    api_key = await vault.get_secret("AZURE-OPENAI-API-KEY")
    
    # Get multiple secrets in batch
    secrets = await vault.get_secrets_batch([
        "AZURE-OPENAI-API-KEY",
        "AZURE-STORAGE-CONNECTION-STRING",
    ])
"""

from typing import Optional

import structlog
from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.identity.aio import DefaultAzureCredential
from azure.keyvault.secrets.aio import SecretClient
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings

log = structlog.get_logger(__name__)


class KeyVaultService:
    """
    Async service for Azure Key Vault operations.
    
    This class provides methods for fetching secrets from Key Vault
    with automatic retry logic and structured logging.
    
    Attributes:
        settings: Application settings instance
        vault_url: Azure Key Vault URL
    
    Example:
        >>> service = KeyVaultService(settings)
        >>> secret = await service.get_secret("MY-SECRET")
    """
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Key Vault service.
        
        Args:
            settings: Application settings with Key Vault URL
        """
        self.settings = settings
        self.vault_url = settings.AZURE_KEY_VAULT_URL
        
        if not self.vault_url:
            raise ValueError("AZURE_KEY_VAULT_URL must be set to use Key Vault")
        
        self._credential: Optional[DefaultAzureCredential] = None
        self._client: Optional[SecretClient] = None
        
        log.info(
            "key_vault.initialized",
            vault_url=self.vault_url,
        )
    
    async def get_credential(self) -> DefaultAzureCredential:
        """Get or create the Azure credential."""
        if self._credential is None:
            self._credential = DefaultAzureCredential()
        return self._credential
    
    async def get_client(self) -> SecretClient:
        """Get or create the SecretClient."""
        if self._client is None:
            credential = await self.get_credential()
            self._client = SecretClient(
                vault_url=self.vault_url,
                credential=credential,
            )
        return self._client
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def get_secret(self, name: str) -> str:
        """
        Get a secret from Key Vault.
        
        Args:
            name: Name of the secret
            
        Returns:
            Secret value as string
            
        Raises:
            ResourceNotFoundError: If the secret doesn't exist
            AzureError: If the request fails after retries
        """
        client = await self.get_client()
        
        log.info(
            "key_vault.get_secret.started",
            secret_name=name,
        )
        
        try:
            secret = await client.get_secret(name)
            
            if secret.value is None:
                raise ResourceNotFoundError(f"Secret '{name}' has no value")
            
            log.info(
                "key_vault.get_secret.completed",
                secret_name=name,
            )
            
            return secret.value
            
        except ResourceNotFoundError:
            log.warning(
                "key_vault.get_secret.not_found",
                secret_name=name,
            )
            raise
        except AzureError as e:
            log.error(
                "key_vault.get_secret.failed",
                secret_name=name,
                error=str(e),
            )
            raise
        finally:
            await client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def get_secrets_batch(
        self,
        names: list[str],
    ) -> dict[str, str]:
        """
        Get multiple secrets from Key Vault in a batch.
        
        Args:
            names: List of secret names to fetch
            
        Returns:
            Dictionary mapping secret names to values
            
        Raises:
            AzureError: If the batch request fails after retries
        """
        client = await self.get_client()
        
        log.info(
            "key_vault.get_secrets_batch.started",
            secret_count=len(names),
        )
        
        secrets: dict[str, str] = {}
        failed: list[str] = []
        
        try:
            # Fetch secrets concurrently
            import asyncio
            
            async def fetch_secret(name: str) -> tuple[str, Optional[str]]:
                try:
                    secret = await client.get_secret(name)
                    return (name, secret.value)
                except ResourceNotFoundError:
                    log.warning(
                        "key_vault.get_secrets_batch.not_found",
                        secret_name=name,
                    )
                    return (name, None)
                except AzureError as e:
                    log.error(
                        "key_vault.get_secrets_batch.failed",
                        secret_name=name,
                        error=str(e),
                    )
                    failed.append(name)
                    return (name, None)
            
            results = await asyncio.gather(*[fetch_secret(name) for name in names])
            
            # Collect successful results
            for name, value in results:
                if value is not None:
                    secrets[name] = value
            
            log.info(
                "key_vault.get_secrets_batch.completed",
                fetched=len(secrets),
                failed=len(failed),
            )
            
            if failed:
                log.warning(
                    "key_vault.get_secrets_batch.partial_failure",
                    failed_secrets=failed,
                )
            
            return secrets
            
        finally:
            await client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def list_secrets(self) -> list[str]:
        """
        List all secret names in the Key Vault.
        
        Returns:
            List of secret names
            
        Raises:
            AzureError: If the list operation fails after retries
        """
        client = await self.get_client()
        
        log.info("key_vault.list_secrets.started")
        
        try:
            secret_names = []
            
            async for secret_properties in client.list_properties_of_secrets():
                secret_names.append(secret_properties.name)
            
            log.info(
                "key_vault.list_secrets.completed",
                secret_count=len(secret_names),
            )
            
            return secret_names
            
        finally:
            await client.close()
    
    async def close(self) -> None:
        """Close the Key Vault client."""
        if self._client:
            await self._client.close()
            self._client = None
        
        if self._credential:
            await self._credential.close()
            self._credential = None
        
        log.info("key_vault.closed")
