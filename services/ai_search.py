"""
Azure AI Search service for the Compliance Engine.

This module provides async operations for creating indexes, uploading
compliance rules, and performing hybrid search (vector + BM25).

Usage:
    from services import AISearchService
    from config import settings
    
    search = AISearchService(settings)
    
    # Create or update the index
    await search.create_or_update_index()
    
    # Upload compliance rules
    await search.upload_rules(rules)
    
    # Perform hybrid search
    results = await search.hybrid_search("advertising disclosure requirements")
"""

from typing import Any, Optional

import structlog
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import AzureError, ResourceExistsError
from azure.search.documents.aio import SearchClient
from azure.search.documents.indexes.aio import SearchIndexClient as IndexAdminClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    HnswParameters,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchAlgorithmKind,
    VectorSearchAlgorithmMetric,
    VectorSearchProfile,
)
from azure.search.documents.models import (
    QueryAnswerType,
    QueryCaptionType,
    QueryType,
    VectorizedQuery,
)
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings
from models.search import ComplianceRule, SearchResult

log = structlog.get_logger(__name__)


class AISearchService:
    """
    Async service for Azure AI Search operations.
    
    This class provides methods for managing the compliance rules index
    and performing hybrid search queries.
    
    Attributes:
        settings: Application settings instance
        endpoint: Azure AI Search service endpoint
        index_name: Name of the search index
    
    Example:
        >>> service = AISearchService(settings)
        >>> results = await service.hybrid_search("disclosure requirements")
    """
    
    # Index schema constants
    INDEX_NAME = "compliance-rules"
    VECTOR_DIMENSION = 1536  # text-embedding-3-small dimension
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Azure AI Search service.
        
        Args:
            settings: Application settings with Azure credentials
        """
        self.settings = settings
        self.endpoint = settings.AZURE_SEARCH_ENDPOINT
        self.api_key = settings.AZURE_SEARCH_API_KEY
        self.index_name = settings.AZURE_SEARCH_INDEX_NAME
        
        self._search_client: Optional[SearchClient] = None
        self._admin_client: Optional[IndexAdminClient] = None
        
        log.info(
            "ai_search.initialized",
            endpoint=self.endpoint,
            index_name=self.index_name,
        )
    
    @property
    def credential(self) -> AzureKeyCredential:
        """Get Azure AI Search credentials."""
        return AzureKeyCredential(self.api_key)
    
    async def get_search_client(self) -> SearchClient:
        """Get or create the SearchClient."""
        if self._search_client is None:
            self._search_client = SearchClient(
                endpoint=self.endpoint,
                index_name=self.index_name,
                credential=self.credential,
            )
        return self._search_client
    
    async def get_admin_client(self) -> IndexAdminClient:
        """Get or create the IndexAdminClient."""
        if self._admin_client is None:
            self._admin_client = IndexAdminClient(
                endpoint=self.endpoint,
                credential=self.credential,
            )
        return self._admin_client
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def create_or_update_index(self) -> None:
        """
        Create or update the compliance rules index.
        
        This method creates the index with the full schema including:
        - Searchable fields (rule_text, regulation_name, category)
        - Filterable fields (severity, chunk_id)
        - Vector field (embedding) for semantic search
        - Semantic search configuration
        
        Raises:
            AzureError: If index creation fails after retries
        """
        admin_client = await self.get_admin_client()
        
        log.info(
            "ai_search.index.creating",
            index_name=self.index_name,
        )
        
        # Define fields
        fields = [
            SimpleField(
                name="chunk_id",
                type=SearchFieldDataType.String,
                key=True,
                filterable=True,
            ),
            SearchableField(
                name="rule_text",
                type=SearchFieldDataType.String,
                searchable=True,
                filterable=False,
            ),
            SearchableField(
                name="regulation_name",
                type=SearchFieldDataType.String,
                searchable=True,
                filterable=True,
            ),
            SimpleField(
                name="severity",
                type=SearchFieldDataType.String,
                filterable=True,
                facetable=True,
            ),
            SearchableField(
                name="category",
                type=SearchFieldDataType.String,
                searchable=True,
                filterable=True,
                facetable=True,
            ),
            SearchField(
                name="embedding",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=self.VECTOR_DIMENSION,
                vector_search_profile_name="myHnswProfile",
            ),
        ]
        
        # Configure vector search
        vector_search = VectorSearch(
            algorithms=[
                HnswAlgorithmConfiguration(
                    name="myHnsw",
                    kind=VectorSearchAlgorithmKind.HNSW,
                    parameters=HnswParameters(
                        m=4,
                        ef_construction=400,
                        ef_search=500,
                        metric=VectorSearchAlgorithmMetric.COSINE,
                    ),
                ),
            ],
            profiles=[
                VectorSearchProfile(
                    name="myHnswProfile",
                    algorithm_configuration_name="myHnsw",
                ),
            ],
        )
        
        # Configure semantic search
        semantic_search = SemanticSearch(
            configurations=[
                SemanticConfiguration(
                    name="mySemanticConfig",
                    prioritized_fields=SemanticPrioritizedFields(
                        title_field=SemanticField(field_name="regulation_name"),
                        content_fields=[
                            SemanticField(field_name="rule_text"),
                        ],
                    ),
                ),
            ],
        )
        
        # Create index definition
        index = SearchIndex(
            name=self.index_name,
            fields=fields,
            vector_search=vector_search,
            semantic_search=semantic_search,
        )
        
        try:
            await admin_client.create_or_update_index(index)
            log.info(
                "ai_search.index.created",
                index_name=self.index_name,
            )
        except ResourceExistsError:
            log.info(
                "ai_search.index.exists",
                index_name=self.index_name,
            )
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def upload_rules(self, rules: list[ComplianceRule]) -> None:
        """
        Upload compliance rules to the search index.
        
        Args:
            rules: List of ComplianceRule instances to upload
            
        Raises:
            AzureError: If upload fails after retries
        """
        search_client = await self.get_search_client()
        
        log.info(
            "ai_search.upload.started",
            rule_count=len(rules),
        )
        
        try:
            # Convert rules to documents
            documents = [rule.to_search_document() for rule in rules]
            
            # Upload in batches of 1000 (Azure AI Search limit)
            batch_size = 1000
            for i in range(0, len(documents), batch_size):
                batch = documents[i:i + batch_size]
                await search_client.upload_documents(documents=batch)
                
                log.info(
                    "ai_search.upload.batch_completed",
                    uploaded=i + len(batch),
                    total=len(documents),
                )
            
            log.info(
                "ai_search.upload.completed",
                rule_count=len(rules),
            )
            
        finally:
            await search_client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
        vector_embedding: Optional[list[float]] = None,
    ) -> list[SearchResult]:
        """
        Perform hybrid search combining vector and BM25 keyword search.
        
        Args:
            query: Search query text
            top_k: Number of results to return
            vector_embedding: Optional pre-computed vector embedding
            
        Returns:
            List of SearchResult instances
            
        Raises:
            AzureError: If search fails after retries
        """
        search_client = await self.get_search_client()
        
        log.info(
            "ai_search.search.started",
            query=query[:50] + "..." if len(query) > 50 else query,
            top_k=top_k,
        )
        
        try:
            # Build vector query if embedding provided
            vector_queries = []
            if vector_embedding:
                vector_queries.append(
                    VectorizedQuery(
                        vector=vector_embedding,
                        k_nearest_neighbors=top_k,
                        fields="embedding",
                    )
                )
            
            # Execute hybrid search
            results = await search_client.search(
                search_text=query,
                vector_queries=vector_queries if vector_queries else None,
                top=top_k,
                query_type=QueryType.SEMANTIC if vector_embedding else QueryType.FULL,
                query_answer=QueryAnswerType.EXTRACTIVE if vector_embedding else None,
                query_caption=QueryCaptionType.EXTRACTIVE if vector_embedding else None,
                select=["chunk_id", "rule_text", "regulation_name", "severity", "category"],
            )
            
            # Parse results
            search_results = []
            async for result in results:
                # Extract highlights
                highlights = []
                if "@search.highlights" in result:
                    highlights = result["@search.highlights"].get("rule_text", [])
                
                # Extract semantic answer
                semantic_answer = None
                if "@search.answers" in result:
                    answers = result["@search.answers"]
                    if answers:
                        semantic_answer = answers[0].get("text")
                
                # Build ComplianceRule
                rule = ComplianceRule(
                    chunk_id=result.get("chunk_id", ""),
                    rule_text=result.get("rule_text", ""),
                    regulation_name=result.get("regulation_name", ""),
                    severity=result.get("severity", "info"),
                    category=result.get("category", "general"),
                )
                
                # Build SearchResult
                search_result = SearchResult(
                    rule=rule,
                    score=result.get("@search.score", 0.0),
                    highlights=highlights,
                    semantic_answer=semantic_answer,
                )
                
                search_results.append(search_result)
            
            log.info(
                "ai_search.search.completed",
                result_count=len(search_results),
            )
            
            return search_results
            
        finally:
            await search_client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def count_documents(self) -> int:
        """
        Get the count of documents in the index.
        
        Returns:
            Number of documents in the index
            
        Raises:
            AzureError: If count fails after retries
        """
        search_client = await self.get_search_client()
        
        log.info("ai_search.count.fetching")
        
        try:
            count = await search_client.get_document_count()
            
            log.info(
                "ai_search.count.completed",
                document_count=count,
            )
            
            return count
            
        finally:
            await search_client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def delete_index(self) -> None:
        """
        Delete the search index.
        
        Use with caution - this will remove all indexed rules.
        
        Raises:
            AzureError: If deletion fails after retries
        """
        admin_client = await self.get_admin_client()
        
        log.warning(
            "ai_search.index.deleting",
            index_name=self.index_name,
        )
        
        try:
            await admin_client.delete_index(self.index_name)
            
            log.info(
                "ai_search.index.deleted",
                index_name=self.index_name,
            )
            
        except AzureError as e:
            log.error(
                "ai_search.index.delete_failed",
                index_name=self.index_name,
                error=str(e),
            )
            raise
    
    async def close(self) -> None:
        """Close all search clients."""
        if self._search_client:
            await self._search_client.close()
            self._search_client = None
        
        if self._admin_client:
            await self._admin_client.close()
            self._admin_client = None
        
        log.info("ai_search.closed")
