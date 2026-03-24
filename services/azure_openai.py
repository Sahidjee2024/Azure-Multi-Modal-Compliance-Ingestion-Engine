"""
Azure OpenAI service for the Compliance Engine.

This module provides async operations for text embeddings and GPT-4o
compliance analysis with structured JSON output.

Usage:
    from services import AzureOpenAIService
    from config import settings
    
    openai = AzureOpenAIService(settings)
    
    # Get embeddings
    embedding = await openai.embed("text to embed")
    
    # Analyze a segment for compliance violations
    violation = await openai.audit_segment(segment_text, rules)
"""

import asyncio
import json
from typing import Any, Optional

import structlog
from azure.ai.inference.aio import ChatCompletionsClient, EmbeddingsClient
from azure.ai.inference.models import EmbeddingItem
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import AzureError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings
from models.compliance import ComplianceReport, ViolationReport
from models.search import ComplianceRule

log = structlog.get_logger(__name__)


# System prompt for GPT-4o compliance analysis
COMPLIANCE_AUDIT_SYSTEM_PROMPT = """
You are an expert compliance auditor analyzing video content for regulatory violations.

Your task is to analyze a video segment transcript and determine if it violates any
of the provided compliance rules. You must return your analysis in strict JSON format.

## Output Format

Return a JSON object with these exact fields:
{
    "segment_id": "string - ID of the segment being analyzed",
    "timestamp_start": "string - start timestamp in HH:MM:SS format",
    "timestamp_end": "string - end timestamp in HH:MM:SS format",
    "violation_detected": boolean,
    "violation_type": "string - type of violation or 'None' if no violation",
    "severity": "string - one of: critical, warning, info, or 'none' if no violation",
    "rule_reference": "string - ID of the violated rule or 'N/A' if no violation",
    "evidence": "string - specific text from the segment that violates the rule",
    "recommendation": "string - specific action to remediate the violation"
}

## Analysis Guidelines

1. **Violation Detection**: Only flag a violation if the segment clearly violates
   a specific rule. When in doubt, prefer no violation.

2. **Severity Levels**:
   - critical: Legal/regulatory risk, potential fines, mandatory disclosure violations
   - warning: Best practice violations, unclear disclosures, minor compliance gaps
   - info: Informational notices, suggestions for improvement
   - none: No violation detected

3. **Evidence**: Quote the exact text from the segment that constitutes the violation.
   Be specific and precise.

4. **Recommendations**: Provide actionable, specific remediation steps.

## Rules to Check

{rules_context}

## Important

- Return ONLY valid JSON. No markdown, no explanations.
- If no violation is detected, set violation_detected to false and use "none" for severity.
- Be conservative in flagging violations - only flag clear violations.
"""


class AzureOpenAIService:
    """
    Async service for Azure OpenAI operations.
    
    This class provides methods for text embeddings and GPT-4o compliance
    analysis with structured JSON output.
    
    Attributes:
        settings: Application settings instance
        endpoint: Azure OpenAI endpoint
        gpt4o_deployment: GPT-4o deployment name
        embedding_deployment: Embedding model deployment name
    
    Example:
        >>> service = AzureOpenAIService(settings)
        >>> embedding = await service.embed("text to embed")
    """
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Azure OpenAI service.
        
        Args:
            settings: Application settings with Azure credentials
        """
        self.settings = settings
        self.endpoint = settings.AZURE_OPENAI_ENDPOINT
        self.api_key = settings.AZURE_OPENAI_API_KEY
        self.gpt4o_deployment = settings.AZURE_OPENAI_GPT4O_DEPLOYMENT
        self.embedding_deployment = settings.AZURE_OPENAI_EMBEDDING_DEPLOYMENT
        self.api_version = settings.AZURE_OPENAI_API_VERSION
        
        self._chat_client: Optional[ChatCompletionsClient] = None
        self._embeddings_client: Optional[EmbeddingsClient] = None
        
        log.info(
            "azure_openai.initialized",
            endpoint=self.endpoint,
            gpt4o_deployment=self.gpt4o_deployment,
            embedding_deployment=self.embedding_deployment,
        )
    
    @property
    def credential(self) -> AzureKeyCredential:
        """Get Azure OpenAI credentials."""
        return AzureKeyCredential(self.api_key)
    
    async def get_chat_client(self) -> ChatCompletionsClient:
        """Get or create the ChatCompletionsClient."""
        if self._chat_client is None:
            self._chat_client = ChatCompletionsClient(
                endpoint=self.endpoint,
                credential=self.credential,
                model=self.gpt4o_deployment,
                api_version=self.api_version,
            )
        return self._chat_client
    
    async def get_embeddings_client(self) -> EmbeddingsClient:
        """Get or create the EmbeddingsClient."""
        if self._embeddings_client is None:
            self._embeddings_client = EmbeddingsClient(
                endpoint=self.endpoint,
                credential=self.credential,
                model=self.embedding_deployment,
                api_version=self.api_version,
            )
        return self._embeddings_client
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def embed(self, text: str) -> list[float]:
        """
        Get embedding vector for a single text.
        
        Args:
            text: Text to embed
            
        Returns:
            Embedding vector as list of floats
            
        Raises:
            AzureError: If embedding fails after retries
        """
        client = await self.get_embeddings_client()
        
        log.debug(
            "azure_openai.embed.started",
            text_length=len(text),
        )
        
        try:
            response = await client.embed(
                input=[text],
                model=self.embedding_deployment,
            )
            
            if response.data and len(response.data) > 0:
                embedding = response.data[0].embedding
                log.debug(
                    "azure_openai.embed.completed",
                    dimension=len(embedding),
                )
                return embedding
            
            raise ValueError("No embedding returned from Azure OpenAI")
            
        finally:
            await client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def embed_batch(
        self,
        texts: list[str],
        batch_size: int = 100,
    ) -> list[list[float]]:
        """
        Get embedding vectors for multiple texts.
        
        Args:
            texts: List of texts to embed
            batch_size: Number of texts to process per batch
            
        Returns:
            List of embedding vectors
            
        Raises:
            AzureError: If embedding fails after retries
        """
        client = await self.get_embeddings_client()
        
        log.info(
            "azure_openai.embed_batch.started",
            text_count=len(texts),
            batch_size=batch_size,
        )
        
        all_embeddings: list[list[float]] = []
        
        try:
            # Process in batches
            for i in range(0, len(texts), batch_size):
                batch = texts[i:i + batch_size]
                
                response = await client.embed(
                    input=batch,
                    model=self.embedding_deployment,
                )
                
                # Extract embeddings in order
                batch_embeddings = [item.embedding for item in response.data]
                all_embeddings.extend(batch_embeddings)
                
                log.debug(
                    "azure_openai.embed_batch.batch_completed",
                    processed=i + len(batch),
                    total=len(texts),
                )
            
            log.info(
                "azure_openai.embed_batch.completed",
                embedding_count=len(all_embeddings),
            )
            
            return all_embeddings
            
        finally:
            await client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def audit_segment(
        self,
        segment_text: str,
        rules: list[ComplianceRule],
        segment_id: str = "",
        timestamp_start: str = "00:00:00",
        timestamp_end: str = "00:00:30",
    ) -> ViolationReport:
        """
        Analyze a video segment for compliance violations using GPT-4o.
        
        Args:
            segment_text: Transcript text of the segment
            rules: List of applicable compliance rules
            segment_id: Segment identifier
            timestamp_start: Segment start timestamp
            timestamp_end: Segment end timestamp
            
        Returns:
            ViolationReport instance
            
        Raises:
            AzureError: If analysis fails after retries
            ValueError: If response cannot be parsed
        """
        client = await self.get_chat_client()
        
        log.info(
            "azure_openai.audit_segment.started",
            segment_id=segment_id,
            rules_count=len(rules),
            text_length=len(segment_text),
        )
        
        # Build rules context
        rules_context = "\n\n".join(
            f"RULE: {rule.rule_text}\n"
            f"Source: {rule.regulation_name}\n"
            f"Category: {rule.category}\n"
            f"Default Severity: {rule.severity}"
            for rule in rules[:10]  # Limit to top 10 rules
        )
        
        system_prompt = COMPLIANCE_AUDIT_SYSTEM_PROMPT.format(
            rules_context=rules_context
        )
        
        user_prompt = (
            f"Analyze this video segment for compliance violations:\n\n"
            f"Segment ID: {segment_id}\n"
            f"Timestamp: {timestamp_start} - {timestamp_end}\n\n"
            f"Segment Transcript:\n{segment_text}\n\n"
            f"Return your analysis as JSON."
        )
        
        try:
            # Call GPT-4o with JSON output mode
            response = await client.complete(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                model=self.gpt4o_deployment,
                temperature=0.1,  # Low temperature for consistency
                max_tokens=1000,
                response_format={"type": "json_object"},
            )
            
            # Parse response
            content = response.choices[0].message.content
            if not content:
                raise ValueError("Empty response from GPT-4o")
            
            # Parse JSON and validate with Pydantic
            try:
                data = json.loads(content)
                violation_report = ViolationReport(**data)
            except json.JSONDecodeError as e:
                log.error(
                    "azure_openai.audit_segment.invalid_json",
                    error=str(e),
                    content=content[:200],
                )
                raise ValueError(f"Invalid JSON from GPT-4o: {e}")
            except Exception as e:
                log.error(
                    "azure_openai.audit_segment.validation_failed",
                    error=str(e),
                    data=data,
                )
                raise ValueError(f"ViolationReport validation failed: {e}")
            
            log.info(
                "azure_openai.audit_segment.completed",
                segment_id=segment_id,
                violation_detected=violation_report.violation_detected,
                severity=violation_report.severity,
            )
            
            return violation_report
            
        finally:
            await client.close()
    
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(AzureError),
        reraise=True,
    )
    async def summarize_violations(
        self,
        violations: list[ViolationReport],
    ) -> str:
        """
        Generate an executive summary of all violations.
        
        Args:
            violations: List of violation reports to summarize
            
        Returns:
            Summary text string
            
        Raises:
            AzureError: If summarization fails after retries
        """
        client = await self.get_chat_client()
        
        log.info(
            "azure_openai.summarize.started",
            violation_count=len(violations),
        )
        
        if not violations:
            return "No compliance violations detected. The video is fully compliant."
        
        # Build violations summary
        violations_text = "\n\n".join(
            f"- [{v.severity.upper()}] {v.violation_type}: {v.evidence[:100]}..."
            for v in violations
            if v.violation_detected
        )
        
        system_prompt = """
You are a compliance reporting assistant. Summarize the violations found in a video
audit and provide clear, actionable recommendations.

Your summary should:
1. State the overall compliance posture
2. Highlight the most critical issues
3. Provide prioritized remediation steps
4. Be concise but comprehensive (3-5 sentences)
"""
        
        user_prompt = (
            f"Summarize these compliance violations and provide recommendations:\n\n"
            f"{violations_text}\n\n"
            f"Provide a concise executive summary."
        )
        
        try:
            response = await client.complete(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                model=self.gpt4o_deployment,
                temperature=0.3,
                max_tokens=500,
            )
            
            summary = response.choices[0].message.content or ""
            
            log.info(
                "azure_openai.summarize.completed",
                summary_length=len(summary),
            )
            
            return summary
            
        finally:
            await client.close()
    
    async def estimate_tokens(self, text: str) -> int:
        """
        Estimate the number of tokens in a text.
        
        Uses a simple approximation: ~4 characters per token for English text.
        
        Args:
            text: Text to estimate tokens for
            
        Returns:
            Estimated token count
        """
        # Simple approximation: 4 characters per token
        return len(text) // 4
    
    async def close(self) -> None:
        """Close all clients."""
        if self._chat_client:
            await self._chat_client.close()
            self._chat_client = None
        
        if self._embeddings_client:
            await self._embeddings_client.close()
            self._embeddings_client = None
        
        log.info("azure_openai.closed")
