"""
Search-related Pydantic models for the Compliance Engine.

This module defines the data structures for compliance rules and search results
used in the RAG (Retrieval-Augmented Generation) pipeline.

Models:
    ComplianceRule: A chunked compliance rule with embedding
    SearchResult: A search result from Azure AI Search
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ComplianceRule(BaseModel):
    """
    A chunked compliance rule with optional embedding.
    
    This model represents a single chunk of a compliance regulation that has
    been indexed in Azure AI Search for retrieval during compliance auditing.
    
    Attributes:
        chunk_id: Unique identifier for the rule chunk
        rule_text: The actual rule text content
        regulation_name: Name of the source regulation/document
        severity: Default severity level for violations of this rule
        category: Rule category (e.g., "advertising", "privacy", "financial")
        embedding: Optional vector embedding for semantic search
    
    Example:
        >>> rule = ComplianceRule(
        ...     chunk_id="rule_ftc_001",
        ...     rule_text="All sponsored content must be clearly disclosed...",
        ...     regulation_name="FTC Advertising Guidelines",
        ...     severity="critical",
        ...     category="advertising"
        ... )
    """
    
    chunk_id: str = Field(
        ...,
        description="Unique identifier for the rule chunk",
        min_length=1,
    )
    rule_text: str = Field(
        ...,
        description="The actual rule text content",
        min_length=1,
    )
    regulation_name: str = Field(
        ...,
        description="Name of the source regulation/document",
        min_length=1,
    )
    severity: Literal["critical", "warning", "info"] = Field(
        ...,
        description="Default severity level for violations of this rule",
    )
    category: str = Field(
        ...,
        description="Rule category (e.g., 'advertising', 'privacy', 'financial')",
        min_length=1,
    )
    embedding: Optional[list[float]] = Field(
        default=None,
        description="Optional vector embedding for semantic search",
    )
    
    @property
    def embedding_dimension(self) -> Optional[int]:
        """Get the dimension of the embedding vector if present."""
        if self.embedding is None:
            return None
        return len(self.embedding)
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")
    
    def to_search_document(self) -> dict:
        """
        Convert to Azure AI Search document format.
        
        Returns:
            Dictionary formatted for Azure AI Search upload
        """
        doc = {
            "chunk_id": self.chunk_id,
            "rule_text": self.rule_text,
            "regulation_name": self.regulation_name,
            "severity": self.severity,
            "category": self.category,
        }
        if self.embedding is not None:
            doc["embedding"] = self.embedding
        return doc
    
    @classmethod
    def from_search_document(cls, doc: dict) -> "ComplianceRule":
        """
        Create a ComplianceRule from an Azure AI Search document.
        
        Args:
            doc: Dictionary from Azure AI Search
            
        Returns:
            ComplianceRule instance
        """
        return cls(
            chunk_id=doc.get("chunk_id", ""),
            rule_text=doc.get("rule_text", ""),
            regulation_name=doc.get("regulation_name", ""),
            severity=doc.get("severity", "info"),
            category=doc.get("category", "general"),
            embedding=doc.get("embedding"),
        )


class SearchResult(BaseModel):
    """
    A search result from Azure AI Search.
    
    This model represents a single result returned from a hybrid search
    query against the compliance rules index.
    
    Attributes:
        rule: The matched compliance rule
        score: Search relevance score (higher = more relevant)
        highlights: Optional highlighted snippets from the match
        semantic_answer: Optional semantic answer from Azure AI
    
    Example:
        >>> result = SearchResult(
        ...     rule=rule,
        ...     score=0.95,
        ...     highlights=["All <em>sponsored content</em> must..."],
        ... )
    """
    
    rule: ComplianceRule = Field(
        ...,
        description="The matched compliance rule",
    )
    score: float = Field(
        ...,
        description="Search relevance score (higher = more relevant)",
        ge=0.0,
    )
    highlights: list[str] = Field(
        default_factory=list,
        description="Optional highlighted snippets from the match",
    )
    semantic_answer: Optional[str] = Field(
        default=None,
        description="Optional semantic answer from Azure AI",
    )
    
    @property
    def has_highlights(self) -> bool:
        """Check if the result has highlights."""
        return len(self.highlights) > 0
    
    @property
    def has_semantic_answer(self) -> bool:
        """Check if the result has a semantic answer."""
        return self.semantic_answer is not None
    
    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return self.model_dump(mode="json")
    
    def to_compliance_context(self) -> str:
        """
        Format the result as context text for GPT-4o.
        
        Returns:
            Formatted context string for inclusion in prompts
        """
        context_parts = [
            f"Rule: {self.rule.rule_text}",
            f"Source: {self.rule.regulation_name}",
            f"Category: {self.rule.category}",
            f"Severity: {self.rule.severity}",
        ]
        
        if self.highlights:
            context_parts.append(f"Highlights: {'; '.join(self.highlights)}")
        
        if self.semantic_answer:
            context_parts.append(f"Summary: {self.semantic_answer}")
        
        return "\n".join(context_parts)
