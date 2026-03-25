"""
Compliance Rules Indexing Script.

This script loads compliance documents from the seed_compliance_docs directory,
chunks them, embeds them using Azure OpenAI, and uploads them to Azure AI Search.

Usage:
    uv run scripts/index_compliance_rules.py [--force-reindex]

Arguments:
    --force-reindex: Delete and recreate the Azure AI Search index before uploading

The script:
1. Loads all .txt, .pdf, and .md files from scripts/seed_compliance_docs/
2. Chunks documents with RecursiveCharacterTextSplitter (400 tokens, 50 overlap)
3. Embeds chunks in batches of 100 via Azure OpenAI
4. Uploads to Azure AI Search index
5. Updates Redis cache key compliance_rules:last_indexed
"""

import argparse
import hashlib
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import structlog
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table

from config.settings import settings
from models.search import ComplianceRule
from services.ai_search import AISearchService
from services.azure_openai import AzureOpenAIService

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL),
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)
log = structlog.get_logger(__name__)

console = Console()

# Constants
SEED_DOCS_DIR = Path(__file__).parent / "seed_compliance_docs"
CHUNK_SIZE = 400  # tokens
CHUNK_OVERLAP = 50  # tokens
EMBEDDING_BATCH_SIZE = 100
REDIS_CACHE_KEY = "compliance_rules:last_indexed"


def load_text_file(file_path: Path) -> str:
    """Load a text file and return its content."""
    log.info("loading.text_file", file_path=str(file_path))
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def load_pdf_file(file_path: Path) -> str:
    """Load a PDF file and extract text."""
    log.info("loading.pdf.file", file_path=str(file_path))
    text_parts = []
    try:
        reader = PdfReader(str(file_path))
        for page_num, page in enumerate(reader.pages):
            text = page.extract_text()
            if text:
                text_parts.append(f"[Page {page_num + 1}]\n{text}")
        return "\n\n".join(text_parts)
    except Exception as e:
        log.error("pdf.load.failed", file_path=str(file_path), error=str(e))
        raise


def load_markdown_file(file_path: Path) -> str:
    """Load a markdown file."""
    log.info("loading.markdown.file", file_path=str(file_path))
    return load_text_file(file_path)


def load_document(file_path: Path) -> Optional[str]:
    """Load a document based on its extension."""
    suffix = file_path.suffix.lower()

    if suffix == ".txt":
        return load_text_file(file_path)
    elif suffix == ".pdf":
        return load_pdf_file(file_path)
    elif suffix in [".md", ".markdown"]:
        return load_markdown_file(file_path)
    else:
        log.warning("unsupported.file.type", file_path=str(file_path), suffix=suffix)
        return None


def parse_rule_from_line(line: str, source_file: str) -> Optional[ComplianceRule]:
    """
    Parse a rule from a formatted line.

    Expected format:
    RULE-{ID}: {rule_text}. Severity: {critical|warning|info}. Category: {category}.

    Returns:
        ComplianceRule or None if parsing fails
    """
    line = line.strip()
    if not line or not line.startswith("RULE-"):
        return None

    try:
        # Extract rule ID
        id_end = line.find(":")
        if id_end == -1:
            return None

        rule_id = line[0:id_end].strip()
        rest = line[id_end + 1:].strip()

        # Extract severity
        severity = "info"
        severity_marker = rest.rfind("Severity:")
        if severity_marker != -1:
            severity_text = rest[severity_marker + 9:].strip()
            severity_end = severity_text.find(".")
            if severity_end != -1:
                severity = severity_text[0:severity_end].strip().lower()
                rest = rest[0:severity_marker].strip()
                if rest.endswith("."):
                    rest = rest[:-1].strip()

        # Extract category
        category = "general"
        category_marker = rest.rfind("Category:")
        if category_marker != -1:
            category_text = rest[category_marker + 9:].strip()
            category_end = category_text.find(".")
            if category_end != -1:
                category = category_text[0:category_end].strip().lower()
                rest = rest[0:category_marker].strip()
                if rest.endswith("."):
                    rest = rest[:-1].strip()

        # Generate chunk ID
        chunk_id = f"{source_file}_{rule_id}"

        return ComplianceRule(
            chunk_id=chunk_id,
            rule_text=rest,
            regulation_name=source_file.replace("_", " ").title(),
            severity=severity,  # type: ignore[arg-type]
            category=category,
        )

    except Exception as e:
        log.warning("rule.parse.failed", line=line[:50], error=str(e))
        return None


def chunk_document(
    text: str,
    source_file: str,
    chunk_size: int = CHUNK_SIZE,
    chunk_overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """
    Chunk a document using LangChain's RecursiveCharacterTextSplitter.

    Args:
        text: Document text to chunk
        source_file: Source filename for metadata
        chunk_size: Target chunk size in tokens
        chunk_overlap: Overlap between chunks in tokens

    Returns:
        List of text chunks
    """
    splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        model_name="gpt-4o",
    )

    chunks = splitter.split_text(text)

    log.info(
        "document.chunked",
        source_file=source_file,
        original_length=len(text),
        chunk_count=len(chunks),
        avg_chunk_size=sum(len(c) for c in chunks) // max(len(chunks), 1),
    )

    return chunks


def generate_chunk_id(chunk_text: str, source_file: str, index: int) -> str:
    """Generate a unique chunk ID based on content hash."""
    hash_input = f"{source_file}:{index}:{chunk_text[:100]}"
    hash_value = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()[:12]
    return f"chunk_{source_file}_{hash_value}"


async def index_rules(
    rules: list[ComplianceRule],
    openai_service: AzureOpenAIService,
    search_service: AISearchService,
    force_reindex: bool = False,
) -> None:
    """
    Index compliance rules to Azure AI Search.

    Args:
        rules: List of ComplianceRule instances
        openai_service: Azure OpenAI service for embeddings
        search_service: Azure AI Search service
        force_reindex: If True, delete and recreate index first
    """
    if not rules:
        log.warning("no.rules.to.index")
        console.print("[yellow]No rules to index.[/yellow]")
        return

    console.print(f"\n[bold blue]Indexing {len(rules)} compliance rules...[/bold blue]\n")

    # Create or update index
    if force_reindex:
        console.print("[yellow]Force reindex: Deleting existing index...[/yellow]")
        log.info("index.deleting.for.reindex")
        await search_service.delete_index()

    await search_service.create_or_update_index()
    console.print("[green]✓ Index created/verified[/green]")

    # Embed in batches
    console.print("\nEmbedding rules...")
    all_rules_with_embeddings = []

    with Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        embed_task = progress.add_task(
            f"Embedding {len(rules)} rules",
            total=len(rules),
        )

        for i in range(0, len(rules), EMBEDDING_BATCH_SIZE):
            batch = rules[i:i + EMBEDDING_BATCH_SIZE]
            batch_texts = [rule.rule_text for rule in batch]

            # Get embeddings
            embeddings = await openai_service.embed_batch(batch_texts)

            # Attach embeddings to rules
            for rule, embedding in zip(batch, embeddings):
                rule.embedding = embedding
                all_rules_with_embeddings.append(rule)

            progress.advance(embed_task, len(batch))

    console.print("[green]✓ Embedding completed[/green]")

    # Upload to Azure AI Search
    console.print("\nUploading to Azure AI Search...")
    await search_service.upload_rules(all_rules_with_embeddings)
    console.print("[green]✓ Upload completed[/green]")

    # Update Redis cache
    try:
        import redis.asyncio as redis

        redis_client = redis.from_url(settings.REDIS_URL)
        await redis_client.set(
            REDIS_CACHE_KEY,
            datetime.now(timezone.utc).isoformat(),
        )
        await redis_client.close()
        console.print("[green]✓ Redis cache updated[/green]")
    except Exception as e:
        log.warning("redis.cache.update.failed", error=str(e))
        console.print(f"[yellow]⚠ Redis cache update skipped: {e}[/yellow]")


async def run_indexing(force_reindex: bool = False) -> dict:
    """
    Run the full indexing pipeline.

    Args:
        force_reindex: If True, delete and recreate index first

    Returns:
        Summary statistics dict
    """
    start_time = time.time()

    log.info("indexing.started", force_reindex=force_reindex)
    console.print("\n[bold cyan]Compliance Rules Indexing Pipeline[/bold cyan]\n")

    # Initialize services
    openai_service = AzureOpenAIService(settings)
    search_service = AISearchService(settings)

    try:
        # Load documents
        console.print(f"Loading documents from {SEED_DOCS_DIR}...")
        if not SEED_DOCS_DIR.exists():
            raise FileNotFoundError(f"Seed docs directory not found: {SEED_DOCS_DIR}")

        supported_extensions = [".txt", ".pdf", ".md", ".markdown"]
        doc_files = [
            f for f in SEED_DOCS_DIR.iterdir()
            if f.suffix.lower() in supported_extensions
        ]

        if not doc_files:
            raise ValueError(f"No supported documents found in {SEED_DOCS_DIR}")

        console.print(f"Found {len(doc_files)} document(s)\n")

        # Parse rules from documents
        all_rules = []
        rules_by_source = {}

        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            load_task = progress.add_task("Loading documents", total=len(doc_files))

            for doc_file in doc_files:
                source_name = doc_file.stem
                content = load_document(doc_file)

                if content:
                    # Try to parse structured rules first
                    rules = []
                    for line in content.split("\n"):
                        rule = parse_rule_from_line(line, source_name)
                        if rule:
                            rules.append(rule)

                    # If no structured rules found, chunk the document
                    if not rules:
                        chunks = chunk_document(content, source_name)
                        for idx, chunk in enumerate(chunks):
                            chunk_id = generate_chunk_id(chunk, source_name, idx)
                            rule = ComplianceRule(
                                chunk_id=chunk_id,
                                rule_text=chunk,
                                regulation_name=source_name.replace("_", " ").title(),
                                severity="info",
                                category="general",
                            )
                            rules.append(rule)

                    all_rules.extend(rules)
                    rules_by_source[source_name] = len(rules)
                    progress.advance(load_task)

        # Display summary table
        table = Table(title="Documents Loaded")
        table.add_column("Source", style="cyan")
        table.add_column("Rules/Chunks", justify="right", style="green")

        for source, count in sorted(rules_by_source.items()):
            table.add_row(source.replace("_", " ").title(), str(count))

        table.add_row(
            "Total",
            str(len(all_rules)),
            style="bold",
        )
        console.print(table)

        # Index rules
        await index_rules(all_rules, openai_service, search_service, force_reindex)

        # Get final count
        count = await search_service.count_documents()

        elapsed = time.time() - start_time

        # Estimate cost
        embedding_cost = len(all_rules) * 0.0001  # Approximate cost per embedding
        console.print(
            f"\n[bold green]✓ Indexing completed successfully![/bold green]\n"
            f"• Indexed [green]{len(all_rules)}[/green] chunks from "
            f"[green]{len(doc_files)}[/green] documents in "
            f"[green]{elapsed:.1f}s[/green]\n"
            f"• Total documents in index: [green]{count}[/green]\n"
            f"• Estimated embedding cost: [green]${embedding_cost:.4f}[/green]"
        )

        summary = {
            "documents_processed": len(doc_files),
            "rules_indexed": len(all_rules),
            "total_in_index": count,
            "duration_seconds": elapsed,
            "estimated_cost_usd": embedding_cost,
        }

        log.info("indexing.completed", **summary)
        return summary

    finally:
        await openai_service.close()
        await search_service.close()


def main() -> int:
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description="Index compliance rules to Azure AI Search",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run scripts/index_compliance_rules.py
  uv run scripts/index_compliance_rules.py --force-reindex
        """,
    )

    parser.add_argument(
        "--force-reindex",
        action="store_true",
        help="Delete and recreate the Azure AI Search index before uploading",
    )

    args = parser.parse_args()

    try:
        import asyncio
        asyncio.run(run_indexing(force_reindex=args.force_reindex))
        return 0
    except KeyboardInterrupt:
        console.print("\n[yellow]Indexing cancelled by user[/yellow]")
        return 1
    except Exception as e:
        console.print(f"\n[bold red]Error: {e}[/bold red]")
        logger.exception("Indexing failed")
        return 1


if __name__ == "__main__":
    sys.exit(main())
