# Azure Multi-Modal Compliance Ingestion Engine

A production-grade AI pipeline for automated video compliance auditing using LangGraph orchestration and Azure services.

## Overview

This engine ingests YouTube videos, extracts multi-modal content (transcripts + OCR), cross-references regulatory rules via RAG (Retrieval-Augmented Generation), and produces structured JSON violation reports using GPT-4o.

Think of it as an **AI compliance officer that watches videos, cross-references regulations, and files detailed violation reports automatically.**

## Features

- **Video Processing**: Download YouTube videos via yt-dlp, extract transcripts and OCR via Azure Video Indexer
- **RAG Pipeline**: Chunk and embed compliance rules into Azure AI Search for hybrid retrieval
- **Compliance Analysis**: GPT-4o structured JSON analysis per video segment
- **LangGraph Orchestration**: Robust stateful workflow with checkpointing
- **FastAPI Backend**: REST API with rate limiting and async job queue
- **Celery Workers**: Background task processing with Redis
- **Streamlit Dashboard**: Interactive UI for audit triggering and results viewing
- **Application Insights**: Production monitoring with custom metrics and alerts

## Architecture

```
Entry Points
  ├── CLI (main.py)                  → uv run main.py --url <youtube_url>
  └── FastAPI (api/)                 → POST /audit | GET /audit/{job_id}

LangGraph Orchestration
  ├── Node 1: video_processor        → yt-dlp download → Blob upload → Video Indexer
  ├── Node 2: rag_workflow           → Chunk + embed compliance rules → Azure AI Search
  ├── Node 3: retrieval_engine       → Hybrid vector+BM25 retrieval per segment
  └── Node 4: compliance_auditor     → GPT-4o structured JSON per segment → final report

Azure Infrastructure
  ├── Azure Blob Storage             → temp video files + final JSON reports
  ├── Azure Video Indexer            → transcripts + OCR + key phrases
  ├── Azure AI Search                → compliance rules vector index
  ├── Azure OpenAI                   → GPT-4o (reasoning) + text-embedding-3-small
  ├── Azure Key Vault                → secrets at runtime
  └── Azure Application Insights     → telemetry + alerts
```

## Installation

### Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) package manager
- Azure subscription with the following services:
  - Azure OpenAI (GPT-4o and text-embedding-3-small)
  - Azure Video Indexer
  - Azure Blob Storage
  - Azure AI Search
  - Azure Key Vault (optional)
  - Azure Application Insights (optional)

### Setup

1. Clone the repository:
   ```bash
   cd compliance_engine
   ```

2. Install dependencies with uv:
   ```bash
   uv sync
   ```

3. Copy the environment template and fill in your credentials:
   ```bash
   cp .env.example .env
   ```

4. Run the compliance rules indexing script (one-time setup):
   ```bash
   uv run scripts/index_compliance_rules.py
   ```

## Usage

### CLI

```bash
# Run a single audit
uv run main.py --url https://youtube.com/watch?v=xyz

# Get cost estimate only
uv run main.py --url https://youtube.com/watch?v=xyz --estimate-only
```

### FastAPI

```bash
# Start the API server
uv run uvicorn api.server:app --reload

# Submit an audit job
curl -X POST http://localhost:8000/audit \
  -H "Content-Type: application/json" \
  -d '{"video_url": "https://youtube.com/watch?v=xyz"}'

# Check job status
curl http://localhost:8000/audit/{job_id}
```

### Streamlit Dashboard

```bash
# Start the dashboard
uv run streamlit run streamlit_app/app.py
```

### Docker Compose (Local Development)

```bash
# Start all services (app, worker, redis, streamlit)
docker-compose up -d

# View logs
docker-compose logs -f app
```

## Configuration

See `.env.example` for all available configuration options:

| Variable | Description | Default |
|----------|-------------|---------|
| `APP_ENV` | Environment (development/production) | `development` |
| `LOG_LEVEL` | Logging level | `INFO` |
| `MAX_VIDEO_DURATION_MINUTES` | Max video duration | `60` |
| `MAX_PARALLEL_SEGMENT_WORKERS` | Concurrent GPT-4o calls | `5` |

## Project Structure

```
compliance_engine/
├── main.py                          # CLI entry point
├── pyproject.toml                   # Dependencies
├── .env.example                     # Environment template
├── Dockerfile
├── docker-compose.yml
├── api/                             # FastAPI backend
│   ├── server.py
│   ├── routes/
│   └── middleware/
├── agents/                          # LangGraph nodes
│   ├── state.py
│   ├── graph.py
│   ├── video_processor.py
│   ├── rag_workflow.py
│   ├── retrieval_engine.py
│   └── compliance_auditor.py
├── services/                        # Azure service clients
│   ├── blob_storage.py
│   ├── video_indexer.py
│   ├── ai_search.py
│   ├── azure_openai.py
│   ├── key_vault.py
│   └── app_insights.py
├── workers/                         # Celery tasks
│   ├── celery_app.py
│   └── audit_tasks.py
├── models/                          # Pydantic schemas
│   ├── audit.py
│   ├── compliance.py
│   ├── video.py
│   └── search.py
├── config/                          # Configuration
│   ├── settings.py
│   └── logging.py
├── scripts/                         # Utility scripts
│   └── index_compliance_rules.py
├── tests/                           # Test suites
│   ├── unit/
│   ├── integration/
│   └── langsmith_evals/
└── streamlit_app/                   # Dashboard
    ├── app.py
    └── components/
```

## Testing

```bash
# Run unit tests
uv run pytest tests/unit/

# Run integration tests (requires Azure emulator)
uv run pytest tests/integration/

# Run with coverage
uv run pytest --cov=compliance_engine
```

## License

MIT License
