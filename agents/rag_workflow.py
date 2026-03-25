"""
RAG Workflow Node for the Compliance Engine.

This LangGraph node handles loading, chunking, embedding, and indexing
compliance rules for retrieval-augmented generation (RAG).

Node Flow:
1. Check Redis cache for existing index
2. Load compliance documents from seed_compliance_docs/
3. Chunk documents with RecursiveCharacterTextSplitter
4. Embed chunks in batches via Azure OpenAI
5. Upload to Azure AI Search index
6. Update Redis cache with timestamp

Usage:
    from agents.rag_workflow import rag_workflow_node

    state = await rag_workflow_node(state)
"""

import asyncio
import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

import redis.asyncio as redis
from langchain_text_splitters import RecursiveCharacterTextSplitter

from agents.state import ComplianceState, add_node_progress
from config.settings import settings
from models.compliance import Severity
from models.search import ComplianceRule
from services.ai_search import AISearchService
from services.app_insights import AppInsightsService
from services.azure_openai import AzureOpenAIService

logger = logging.getLogger(__name__)

# Initialize services
ai_search_service = AISearchService(settings)
openai_service = AzureOpenAIService(settings)
app_insights = AppInsightsService(settings)

# Redis client for caching
redis_client: redis.Redis | None = None


async def get_redis_client() -> redis.Redis:
    """Get or create Redis client."""
    global redis_client
    if redis_client is None:
        redis_client = redis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return redis_client


# =============================================================================
# RAG Workflow Node
# =============================================================================


async def rag_workflow_node(state: ComplianceState) -> ComplianceState:
    """
    Load, chunk, embed, and index compliance rules.

    This is Node 2 in the LangGraph compliance audit pipeline. It prepares
    the compliance rules index used for RAG-based retrieval during audit.

    Args:
        state: Current compliance state

    Returns:
        Updated state with compliance_chunks populated

    Raises:
        Exception: Sets state["error"] on failure
    """
    job_id = state.get("job_id", "unknown")

    logger.info(
        "rag_workflow.started",
        extra={"job_id": job_id},
    )

    # Add progress tracking
    state = add_node_progress(state, "rag_workflow", "running")

    try:
        # Step 1: Check Redis cache
        logger.info("rag_workflow.cache_check_started")
        cache_hit = await _check_compliance_cache()

        if cache_hit:
            logger.info(
                "rag_workflow.cache_hit",
                extra={"job_id": job_id},
            )
            # Skip re-indexing, just ensure index exists
            await ai_search_service.create_or_update_index()
            state = add_node_progress(state, "rag_workflow", "completed")
            return state

        logger.info(
            "rag_workflow.cache_miss",
            extra={"job_id": job_id},
        )

        # Step 2: Load compliance documents
        logger.info("rag_workflow.document_loading_started")
        seed_docs_path = Path(__file__).parent.parent / "scripts" / "seed_compliance_docs"
        documents = await _load_compliance_documents(seed_docs_path)

        logger.info(
            "rag_workflow.document_loading_completed",
            extra={"documents_loaded": len(documents)},
        )

        # Step 3: Chunk documents
        logger.info("rag_workflow.chunking_started")
        chunks = await _chunk_documents(documents)

        logger.info(
            "rag_workflow.chunking_completed",
            extra={"chunks_created": len(chunks)},
        )

        # Step 4: Create or update index
        logger.info("rag_workflow.index_creation_started")
        await ai_search_service.create_or_update_index()

        logger.info("rag_workflow.index_creation_completed")

        # Step 5: Embed and upload in batches
        logger.info("rag_workflow.embedding_started")
        compliance_rules = await _embed_and_upload(chunks)

        logger.info(
            "rag_workflow.embedding_completed",
            extra={"rules_indexed": len(compliance_rules)},
        )

        # Step 6: Update cache
        logger.info("rag_workflow.cache_update_started")
        await _update_compliance_cache()

        # Store chunks in state for logging
        state["compliance_chunks"] = compliance_rules

        # Track metrics
        app_insights.track_metric(
            "compliance.rules_indexed",
            len(compliance_rules),
            properties={"job_id": job_id},
        )

        # Mark node as completed
        state = add_node_progress(state, "rag_workflow", "completed")

        logger.info(
            "rag_workflow.completed",
            extra={
                "job_id": job_id,
                "chunks_indexed": len(compliance_rules),
            },
        )

        return state

    except Exception as e:
        logger.exception(
            "rag_workflow.failed",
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
                "node": "rag_workflow",
            },
        )

        # Mark node as failed
        state = add_node_progress(
            state, "rag_workflow", "failed", error_message=str(e)
        )

        # Set error in state
        state["error"] = f"RAG workflow failed: {str(e)}"

        return state


# =============================================================================
# Helper Functions
# =============================================================================


async def _check_compliance_cache() -> bool:
    """
    Check if compliance rules are cached in Redis.

    Returns:
        True if cache is valid and not expired
    """
    try:
        client = await get_redis_client()
        last_indexed = await client.get("compliance_rules:last_indexed")

        if not last_indexed:
            return False

        # Check if cache is still valid
        last_indexed_dt = datetime.fromisoformat(last_indexed)
        age_hours = (datetime.now(timezone.utc) - last_indexed_dt).total_seconds() / 3600

        if age_hours < settings.COMPLIANCE_RULES_CACHE_TTL_HOURS:
            logger.info(
                "rag_workflow.cache.valid",
                extra={"age_hours": age_hours},
            )
            return True

        logger.info(
            "rag_workflow.cache.expired",
            extra={"age_hours": age_hours},
        )
        return False

    except Exception as e:
        logger.warning(f"Cache check failed: {e}")
        return False


async def _update_compliance_cache() -> None:
    """Update Redis cache with current timestamp."""
    try:
        client = await get_redis_client()
        await client.set(
            "compliance_rules:last_indexed",
            datetime.now(timezone.utc).isoformat(),
        )
        logger.info("rag_workflow.cache.updated")

    except Exception as e:
        logger.warning(f"Cache update failed: {e}")


async def _load_compliance_documents(docs_path: Path) -> list[dict]:
    """
    Load compliance documents from the seed directory.

    Supports .txt and .pdf files.

    Args:
        docs_path: Path to seed_compliance_docs directory

    Returns:
        List of dicts with 'text', 'source', 'category' keys
    """
    documents = []

    if not docs_path.exists():
        raise FileNotFoundError(f"Compliance docs path not found: {docs_path}")

    # Process .txt files
    for txt_file in docs_path.glob("*.txt"):
        try:
            content = txt_file.read_text(encoding="utf-8")
            documents.append({
                "text": content,
                "source": txt_file.name,
                "category": _infer_category(txt_file.name),
            })
            logger.debug(f"Loaded text file: {txt_file.name}")
        except Exception as e:
            logger.warning(f"Failed to load {txt_file.name}: {e}")

    # Process .pdf files (if pypdf is available)
    for pdf_file in docs_path.glob("*.pdf"):
        try:
            content = _extract_pdf_text(pdf_file)
            if content:
                documents.append({
                    "text": content,
                    "source": pdf_file.name,
                    "category": _infer_category(pdf_file.name),
                })
                logger.debug(f"Loaded PDF file: {pdf_file.name}")
        except Exception as e:
            logger.warning(f"Failed to load {pdf_file.name}: {e}")

    logger.info(
        "rag_workflow.documents_loaded",
        extra={"count": len(documents)},
    )

    return documents


def _extract_pdf_text(pdf_path: Path) -> str | None:
    """
    Extract text from a PDF file.

    Args:
        pdf_path: Path to PDF file

    Returns:
        Extracted text or None if extraction fails
    """
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(pdf_path))
        text_parts = []

        for page in reader.pages:
            text_parts.append(page.extract_text())

        return "\n".join(text_parts)

    except ImportError:
        logger.warning("pypdf not installed, skipping PDF extraction")
        return None
    except Exception as e:
        logger.warning(f"PDF extraction failed: {e}")
        return None


def _infer_category(filename: str) -> str:
    """
    Infer compliance category from filename.

    Args:
        filename: Name of the compliance document file

    Returns:
        Category string
    """
    filename_lower = filename.lower()

    if "ftc" in filename_lower or "advertising" in filename_lower:
        return "advertising"
    elif "gdpr" in filename_lower or "privacy" in filename_lower or "consent" in filename_lower:
        return "privacy"
    elif "financial" in filename_lower or "finance" in filename_lower:
        return "financial"
    else:
        return "general"


async def _chunk_documents(documents: list[dict]) -> list[dict]:
    """
    Chunk documents using RecursiveCharacterTextSplitter.

    Args:
        documents: List of document dicts

    Returns:
        List of chunk dicts with metadata
    """
    # Configure text splitter
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=400,  # tokens
        chunk_overlap=50,  # tokens
        length_function=len,  # Approximate token count
        separators=["\n\n", "\n", ". ", " ", ""],
    )

    all_chunks = []

    for doc in documents:
        chunks = text_splitter.split_text(doc["text"])

        for i, chunk in enumerate(chunks):
            all_chunks.append({
                "text": chunk,
                "source": doc["source"],
                "category": doc["category"],
                "chunk_index": i,
                "total_chunks": len(chunks),
            })

    logger.info(
        "rag_workflow.chunks_created",
        extra={"total_chunks": len(all_chunks)},
    )

    return all_chunks


async def _embed_and_upload(chunks: list[dict]) -> list[ComplianceRule]:
    """
    Embed chunks and upload to Azure AI Search.

    Args:
        chunks: List of chunk dicts

    Returns:
        List of ComplianceRule instances
    """
    # Convert chunks to ComplianceRule objects
    compliance_rules = []

    for chunk in chunks:
        # Parse rules from text if they follow the standard format
        rules = _parse_rules_from_chunk(chunk)

        if rules:
            compliance_rules.extend(rules)
        else:
            # Create a single rule from the chunk
            rule = ComplianceRule(
                chunk_id=_generate_chunk_id(chunk),
                rule_text=chunk["text"],
                regulation_name=chunk["source"],
                severity=_infer_severity(chunk["text"]),
                category=chunk["category"],
            )
            compliance_rules.append(rule)

    # Embed in batches
    batch_size = 100
    texts_to_embed = [rule.rule_text for rule in compliance_rules]

    logger.info(
        "rag_workflow.embedding_batches_started",
        extra={"total_texts": len(texts_to_embed), "batch_size": batch_size},
    )

    for i in range(0, len(texts_to_embed), batch_size):
        batch_texts = texts_to_embed[i:i + batch_size]
        embeddings = await openai_service.embed_batch(batch_texts)

        # Assign embeddings to rules
        for j, embedding in enumerate(embeddings):
            rule_idx = i + j
            if rule_idx < len(compliance_rules):
                compliance_rules[rule_idx].embedding = embedding

        logger.debug(
            "rag_workflow.embedding_batch_completed",
            extra={"batch": i // batch_size + 1},
        )

    # Upload to Azure AI Search
    await ai_search_service.upload_rules(compliance_rules)

    return compliance_rules


def _parse_rules_from_chunk(chunk: dict) -> list[ComplianceRule]:
    """
    Parse structured rules from a chunk of text.

    Expected format:
    RULE-XXX-NNN: Rule text
    Severity: level
    Category: category

    Args:
        chunk: Chunk dict with 'text' key

    Returns:
        List of parsed ComplianceRule objects
    """
    rules = []
    text = chunk["text"]

    # Pattern to match rule blocks
    rule_pattern = r"(RULE-\w+-\d+):\s*(.+?)(?:\n\n|\Z)"

    matches = re.findall(rule_pattern, text, re.DOTALL)

    for rule_id, rule_text in matches:
        # Extract severity
        severity_match = re.search(r"Severity:\s*(critical|warning|info)", rule_text, re.IGNORECASE)
        severity = severity_match.group(1).lower() if severity_match else "info"

        # Extract category if present
        category_match = re.search(r"Category:\s*(\w+)", rule_text, re.IGNORECASE)
        category = category_match.group(1) if category_match else chunk.get("category", "general")

        # Clean rule text
        clean_text = re.sub(r"\n?Severity:\s*\w+", "", rule_text, flags=re.IGNORECASE)
        clean_text = re.sub(r"\n?Category:\s*\w+", "", clean_text, flags=re.IGNORECASE)
        clean_text = clean_text.strip()

        rule = ComplianceRule(
            chunk_id=rule_id,
            rule_text=clean_text,
            regulation_name=chunk["source"],
            severity=severity,
            category=category,
        )
        rules.append(rule)

    return rules


def _infer_severity(text: str) -> str:
    """
    Infer severity level from rule text.

    Args:
        text: Rule text

    Returns:
        Severity level string
    """
    text_lower = text.lower()

    # Critical indicators
    critical_keywords = [
        "must", "required", "prohibited", "cannot", "illegal",
        "critical", "mandatory", "shall not",
    ]

    # Warning indicators
    warning_keywords = [
        "should", "recommended", "advisory", "best practice",
        "warning", "caution",
    ]

    for keyword in critical_keywords:
        if keyword in text_lower:
            return "critical"

    for keyword in warning_keywords:
        if keyword in text_lower:
            return "warning"

    return "info"


def _generate_chunk_id(chunk: dict) -> str:
    """
    Generate a unique chunk ID.

    Args:
        chunk: Chunk dict

    Returns:
        Unique chunk ID string
    """
    source = chunk.get("source", "unknown")
    chunk_index = chunk.get("chunk_index", 0)

    # Create hash from source and index
    hash_input = f"{source}:{chunk_index}"
    hash_value = hashlib.md5(hash_input.encode()).hexdigest()[:8]

    return f"chunk_{source.replace('.txt', '').replace('.pdf', '')}_{hash_value}"
