# Azure Multi-Modal Compliance Ingestion Engine

[![CI/CD Pipeline](https://github.com/your-org/compliance-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/your-org/compliance-engine/actions/workflows/ci.yml)
[![Codecov](https://codecov.io/gh/your-org/compliance-engine/branch/main/graph/badge.svg)](https://codecov.io/gh/your-org/compliance-engine)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

## Overview

**Automated video compliance auditing powered by LangGraph and Azure AI.**

This engine ingests YouTube videos, extracts multi-modal content (transcripts + OCR), cross-references regulatory rules via RAG (Retrieval-Augmented Generation), and produces structured JSON violation reports using GPT-4o.

Think of it as an **AI compliance officer that watches videos, cross-references regulations, and files detailed violation reports automatically.**

### Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                         Entry Points                                     │
│  ┌──────────────────┐              ┌────────────────────────────────┐   │
│  │  CLI (main.py)   │              │  FastAPI API                   │   │
│  │  uv run main.py  │              │  POST /audit                   │   │
│  └──────────────────┘              │  GET /audit/{job_id}           │   │
│                                    └────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                     LangGraph Orchestration                              │
│                                                                          │
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────┐    ┌──────────┐  │
│  │   Node 1:   │───▶│   Node 2:   │───▶│   Node 3:   │───▶│  Node 4: │  │
│  │   Video     │    │   RAG       │    │ Retrieval   │    │Compliance│  │
│  │  Processor  │    │  Workflow   │    │   Engine    │    │ Auditor  │  │
│  └─────────────┘    └─────────────┘    └─────────────┘    └──────────┘  │
│       │                  │                  │                  │         │
│       ▼                  ▼                  ▼                  ▼         │
│  - yt-dlp download   - Chunk rules    - Hybrid search   - GPT-4o analysis│
│  - Blob upload       - Embed rules    - Vector + BM25   - Aggregation    │
│  - Video Indexer     - AI Search      - Per segment     - Report gen     │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                     Azure Infrastructure                                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌────────────┐   │
│  │ Blob Storage │  │Video Indexer │  │  AI Search   │  │ Azure      │   │
│  │  (videos +   │  │ (transcripts │  │ (compliance  │  │ OpenAI     │   │
│  │   reports)   │  │  + OCR)      │  │   rules)     │  │ (GPT-4o)   │   │
│  └──────────────┘  └──────────────┘  └──────────────┘  └────────────┘   │
│                                                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌────────────┐   │
│  │   Key Vault  │  │App Insights  │  │    Redis     │  │  Celery    │   │
│  │   (secrets)  │  │ (monitoring) │  │    (cache)   │  │  (queue)   │   │
│  └──────────────┘  └──────────────┘  └──────────────┘  └────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         Output                                           │
│  ┌──────────────────┐              ┌────────────────────────────────┐   │
│  │  Streamlit       │              │  JSON/PDF Reports              │   │
│  │  Dashboard       │              │  - Violation details           │   │
│  │  - Live progress │              │  - Compliance score            │   │
│  │  - Results view  │              │  - Recommendations             │   │
│  └──────────────────┘              └────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
```

## Quick Start

Get running locally in 5 commands:

```bash
# 1. Clone the repository
git clone https://github.com/your-org/compliance-engine.git
cd compliance-engine

# 2. Install dependencies with uv
uv sync

# 3. Copy environment template and configure
cp .env.example .env
# Edit .env with your Azure credentials

# 4. Index compliance rules (one-time setup)
uv run scripts/index_compliance_rules.py

# 5. Start all services with Docker Compose
docker-compose up -d
```

Access the services:
- **FastAPI:** http://localhost:8000
- **Streamlit Dashboard:** http://localhost:8501
- **API Docs:** http://localhost:8000/docs

## Prerequisites

### Azure Services

You'll need an Azure subscription with the following services provisioned:

| Service | Purpose | SKU Recommendation |
|---------|---------|-------------------|
| **Azure OpenAI** | GPT-4o reasoning + embeddings | Global Standard, GPT-4o + text-embedding-3-small |
| **Azure Video Indexer** | Video transcript + OCR extraction | Free tier (up to 600 minutes/month) |
| **Azure Blob Storage** | Temporary video files + report storage | Standard LRS |
| **Azure AI Search** | Compliance rules vector index | Basic tier (15GB storage) |
| **Azure Key Vault** (optional) | Secret management at runtime | Standard |
| **Azure Application Insights** (optional) | Production monitoring | Pay-per-node |

### Provisioning Links

- [Azure OpenAI Studio](https://oai.azure.com/)
- [Video Indexer Portal](https://www.videoindexer.ai/)
- [Azure Storage Explorer](https://azure.microsoft.com/en-us/products/storage/storage-explorer/)
- [Azure AI Search](https://portal.azure.com/#create/Microsoft.Search)

### Local Dependencies

- **Python 3.11+** - [Download](https://www.python.org/downloads/)
- **uv** - Fast Python package manager - [Install](https://github.com/astral-sh/uv)
- **Docker Desktop** - For local development stack - [Download](https://www.docker.com/products/docker-desktop/)
- **FFmpeg** - Required for yt-dlp video processing

## Environment Setup

### 1. Copy Environment Template

```bash
cp .env.example .env
```

### 2. Configure Environment Variables

Edit `.env` and fill in your credentials:

```bash
# Azure OpenAI
AZURE_OPENAI_ENDPOINT=https://your-resource.openai.azure.com/
AZURE_OPENAI_API_KEY=your-api-key
AZURE_OPENAI_GPT4O_DEPLOYMENT=gpt-4o
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-small
AZURE_OPENAI_API_VERSION=2024-02-01

# Azure Video Indexer
VIDEO_INDEXER_ACCOUNT_ID=your-account-id
VIDEO_INDEXER_LOCATION=your-location
VIDEO_INDEXER_SUBSCRIPTION_ID=your-subscription-id
VIDEO_INDEXER_RESOURCE_GROUP=your-resource-group

# Azure Blob Storage
AZURE_STORAGE_CONNECTION_STRING=DefaultEndpointsProtocol=https;...
AZURE_STORAGE_TEMP_CONTAINER=temp-videos
AZURE_STORAGE_REPORTS_CONTAINER=reports

# Azure AI Search
AZURE_SEARCH_ENDPOINT=https://your-search.search.windows.net
AZURE_SEARCH_API_KEY=your-admin-key
AZURE_SEARCH_INDEX_NAME=compliance-rules

# Azure Key Vault (optional)
AZURE_KEY_VAULT_URL=https://your-vault.vault.azure.net/

# Azure Application Insights (optional)
APPLICATIONINSIGHTS_CONNECTION_STRING=InstrumentationKey=...

# LangSmith (for LLM tracing)
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=your-langsmith-key
LANGCHAIN_PROJECT=compliance-engine

# Redis / Celery
REDIS_URL=redis://localhost:6379/0

# App settings
APP_ENV=development
LOG_LEVEL=INFO
MAX_VIDEO_DURATION_MINUTES=60
COMPLIANCE_RULES_CACHE_TTL_HOURS=24
MAX_PARALLEL_SEGMENT_WORKERS=5
WEBHOOK_SECRET=your-webhook-secret-key
```

### Variable Descriptions

| Variable | Description | Required |
|----------|-------------|----------|
| `AZURE_OPENAI_ENDPOINT` | Azure OpenAI service endpoint | ✅ |
| `AZURE_OPENAI_API_KEY` | API key for Azure OpenAI | ✅ |
| `VIDEO_INDEXER_ACCOUNT_ID` | Video Indexer account ID | ✅ |
| `AZURE_STORAGE_CONNECTION_STRING` | Storage account connection string | ✅ |
| `AZURE_SEARCH_ENDPOINT` | Azure AI Search endpoint | ✅ |
| `AZURE_SEARCH_API_KEY` | Azure AI Search admin key | ✅ |
| `REDIS_URL` | Redis connection URL | ✅ |
| `LANGCHAIN_API_KEY` | LangSmith API key for tracing | ❌ |
| `APPLICATIONINSIGHTS_CONNECTION_STRING` | App Insights connection string | ❌ |
| `AZURE_KEY_VAULT_URL` | Key Vault URL (if using) | ❌ |

## Usage

### Index Compliance Rules (One-Time Setup)

Before running audits, index your compliance documents:

```bash
# Index default compliance docs
uv run scripts/index_compliance_rules.py

# Force reindex (delete and recreate index)
uv run scripts/index_compliance_rules.py --force-reindex
```

This loads documents from `scripts/seed_compliance_docs/`, chunks them, embeds with Azure OpenAI, and uploads to Azure AI Search.

### CLI Usage

```bash
# Run a single audit
uv run main.py --url https://youtube.com/watch?v=xyz123

# Get cost estimate only (no audit)
uv run main.py --url https://youtube.com/watch?v=xyz123 --estimate-only

# Specify compliance ruleset
uv run main.py --url https://youtube.com/watch?v=xyz123 --ruleset financial
```

### FastAPI Usage

```bash
# Start the API server
uv run uvicorn api.server:app --reload --port 8000
```

```bash
# Submit an audit job
curl -X POST http://localhost:8000/audit \
  -H "Content-Type: application/json" \
  -d '{
    "video_url": "https://youtube.com/watch?v=xyz123",
    "compliance_ruleset": "default",
    "priority": "normal"
  }'

# Response: {"job_id": "job_abc123", "status": "queued"}

# Check job status
curl http://localhost:8000/audit/job_abc123

# Get cost estimate
curl "http://localhost:8000/audit/estimate?video_url=https://youtube.com/watch?v=xyz123"

# Download report (when completed)
curl http://localhost:8000/reports/job_abc123/download
```

### Batch Audit Mode

```bash
# Submit multiple videos in one request
curl -X POST http://localhost:8000/audit/batch \
  -H "Content-Type: application/json" \
  -d '{
    "video_urls": [
      "https://youtube.com/watch?v=abc",
      "https://youtube.com/watch?v=def",
      "https://youtube.com/watch?v=ghi"
    ],
    "compliance_ruleset": "financial"
  }'

# Response: {"batch_id": "batch_xyz", "job_ids": ["job_1", "job_2", "job_3"]}

# Check batch status
curl http://localhost:8000/audit/batch/batch_xyz
```

### Streamlit Dashboard

```bash
# Start the dashboard
uv run streamlit run streamlit_app/app.py --server.port 8501
```

Open http://localhost:8501 in your browser.

**Dashboard Features:**
- 🎯 **New Audit** - Submit YouTube URLs with cost estimate preview
- 📊 **Results View** - Live progress tracking with violation timeline
- 📈 **Trend Analysis** - Compliance score trends per channel over time
- ⚙️ **Settings** - Configure rulesets and webhooks

### Docker Compose (Local Development)

```bash
# Start all services (app, worker, redis, streamlit)
docker-compose up -d

# View logs
docker-compose logs -f app
docker-compose logs -f worker

# Stop all services
docker-compose down

# Rebuild and restart
docker-compose up -d --build
```

## Project Structure

```
compliance-engine/
├── main.py                          # CLI entry point
├── pyproject.toml                   # Dependencies (uv managed)
├── .env.example                     # Environment template
├── Dockerfile                       # Multi-stage production build
├── docker-compose.yml               # Local dev stack
├── README.md                        # This file
├── QWEN.md                          # Architecture specification
│
├── api/                             # FastAPI backend
│   ├── server.py                    # App factory
│   ├── routes/
│   │   ├── audit.py                 # POST /audit, GET /audit/{job_id}
│   │   ├── health.py                # GET /health, GET /ready
│   │   └── reports.py               # GET /reports/{job_id}/download
│   └── middleware/
│       ├── rate_limit.py            # slowapi integration
│       └── telemetry.py             # App Insights request tracking
│
├── agents/                          # LangGraph nodes
│   ├── state.py                     # ComplianceState TypedDict
│   ├── graph.py                     # StateGraph + checkpointing
│   ├── video_processor.py           # Node 1: Download + Video Indexer
│   ├── rag_workflow.py              # Node 2: Chunk + embed rules
│   ├── retrieval_engine.py          # Node 3: Hybrid search
│   ├── compliance_auditor.py        # Node 4: GPT-4o analysis
│   └── error_handler.py             # Error handling node
│
├── services/                        # Azure service clients
│   ├── blob_storage.py              # Azure Blob Storage
│   ├── video_indexer.py             # Azure Video Indexer
│   ├── ai_search.py                 # Azure AI Search
│   ├── azure_openai.py              # Azure OpenAI (GPT-4o + embeddings)
│   ├── key_vault.py                 # Azure Key Vault
│   └── app_insights.py              # Azure Application Insights
│
├── workers/                         # Celery tasks
│   ├── celery_app.py                # Celery app configuration
│   └── audit_tasks.py               # run_audit_task, run_batch_audit_task
│
├── models/                          # Pydantic v2 schemas
│   ├── audit.py                     # AuditRequest, AuditJob, CostEstimate
│   ├── compliance.py                # ViolationReport, ComplianceReport
│   ├── video.py                     # VideoInsights, TranscriptSegment
│   └── search.py                    # ComplianceRule, SearchResult
│
├── config/                          # Configuration
│   ├── settings.py                  # pydantic-settings BaseSettings
│   └── logging.py                   # structlog configuration
│
├── scripts/                         # Utility scripts
│   ├── index_compliance_rules.py    # One-time rules indexing
│   └── seed_compliance_docs/        # Sample regulatory documents
│
├── tests/                           # Test suites
│   ├── unit/                        # Unit tests
│   ├── integration/                 # Integration tests
│   └── langsmith_evals/             # LangSmith evaluation datasets
│
└── streamlit_app/                   # Dashboard
    ├── app.py                       # Main entry point
    ├── report_template.html         # PDF report template
    ├── components/
    │   ├── audit_trigger.py         # URL input + cost estimate
    │   ├── progress_tracker.py      # Live progress stepper
    │   ├── violation_timeline.py    # Timeline chart
    │   ├── severity_breakdown.py    # Pie chart
    │   ├── report_viewer.py         # Full results view
    │   └── trend_view.py            # Trend analysis
    └── utils/
        └── pdf_export.py            # PDF generation utility
```

## Architecture Deep Dive

### LangGraph Pipeline Flow

The compliance audit pipeline consists of 4 main nodes orchestrated by LangGraph:

#### Node 1: Video Processor
- **Input:** YouTube URL
- **Process:**
  1. Validate URL and extract metadata via yt-dlp
  2. Check video duration against `MAX_VIDEO_DURATION_MINUTES`
  3. Download video (720p max) to temp directory
  4. Upload to Azure Blob Storage
  5. Submit to Azure Video Indexer for processing
  6. Poll until Video Indexer completes (async, 30s intervals)
  7. Extract transcript + OCR + key phrases
  8. Clean up temp files
- **Output:** `VideoInsights` model with transcript segments

#### Node 2: RAG Workflow
- **Input:** Compliance ruleset name
- **Process:**
  1. Check Redis cache for recent indexing (`compliance_rules:last_indexed`)
  2. If stale: load documents from `scripts/seed_compliance_docs/`
  3. Chunk at 400 tokens with 50-token overlap
  4. Embed in batches of 100 via Azure OpenAI
  5. Upload to Azure AI Search index
  6. Update Redis cache timestamp
- **Output:** `compliance_chunks` count

#### Node 3: Retrieval Engine
- **Input:** `VideoInsights` transcript segments
- **Process:**
  1. Combine transcript + OCR into unified segments
  2. Create overlapping windows (3 segments, step=2)
  3. For each window: hybrid search (vector + BM25) against compliance rules
  4. Parallel search with semaphore (max 10 concurrent)
- **Output:** `retrieved_rules` dict: `window_id → List[ComplianceRule]`

#### Node 4: Compliance Auditor
- **Input:** Retrieved rules per window
- **Process:**
  1. Build audit tasks from windows
  2. Parallel GPT-4o calls with `asyncio.gather` + semaphore
  3. Each call: `audit_segment(text, rules) → ViolationReport`
  4. Aggregate into `ComplianceReport`:
     - `overall_score` = % clean segments
     - `violations_by_severity` = Counter
     - `most_violated_rules` = top 3 by frequency
  5. Generate recommendations summary via GPT-4o
  6. Track App Insights metrics
  7. Upload report to Blob Storage
  8. Fire webhook if configured
- **Output:** `ComplianceReport` saved to state

### Error Handling

- Every Azure SDK call wrapped in `tenacity` retry (3 attempts, exponential backoff)
- LangGraph conditional edges route to `error_handler` node on failure
- Error handler:
  - Logs to App Insights with full context
  - Saves partial report to Blob
  - Fires webhook with error status
  - Clears error so graph reaches END cleanly

## Enhancements

This implementation includes 9 production-grade enhancements beyond the base spec:

| Enhancement | Description |
|-------------|-------------|
| **Redis + Celery** | Robust async job queue replacing FastAPI BackgroundTasks |
| **Parallel Segment Processing** | `asyncio.gather` with semaphore-controlled concurrency (default: 5 workers) |
| **Rules Embedding Cache** | Skip re-embedding if cache age < `COMPLIANCE_RULES_CACHE_TTL_HOURS` |
| **Exponential Backoff** | `tenacity` retry on all Azure SDK calls (max 3 retries) |
| **Webhook Support** | HMAC-SHA256 signed POST to callback URL on job completion |
| **Cost Estimation** | `GET /audit/estimate` endpoint + cost tracking in App Insights |
| **Batch Audit Mode** | `POST /audit/batch` for up to 10 URLs in one request |
| **Report Versioning** | Reports stored as `reports/{channel_id}/{video_id}/{timestamp}.json` |
| **Daily Cost Tracking** | Redis `INCRBYFLOAT daily_spend:{date}` + `GET /health/costs` endpoint |

## CI/CD

### GitHub Actions Workflow

The CI/CD pipeline (`.github/workflows/ci.yml`) includes 5 jobs:

1. **lint** - `ruff check` + `mypy` type checking
2. **test** - `pytest` unit + integration tests with coverage upload to Codecov
3. **langsmith-eval** - LangSmith evaluation suite (main branch only, asserts F1 > 0.85)
4. **docker** - Build + push to Azure Container Registry
5. **deploy** - Deploy to Azure Container Apps (main branch only)

### Required GitHub Secrets

| Secret | Description |
|--------|-------------|
| `AZURE_CLIENT_ID` | Azure AD app client ID (OIDC auth) |
| `AZURE_TENANT_ID` | Azure AD tenant ID |
| `AZURE_SUBSCRIPTION_ID` | Azure subscription ID |
| `ACR_NAME` | Azure Container Registry name |
| `ACR_USERNAME` | ACR admin username |
| `ACR_PASSWORD` | ACR admin password |
| `LANGCHAIN_API_KEY` | LangSmith API key |
| `CODECOV_TOKEN` | Codecov upload token (optional) |
| `SLACK_WEBHOOK_URL` | Slack notification webhook (optional) |

### Running Locally

```bash
# Lint
uv run ruff check . --fix
uv run mypy . --ignore-missing-imports

# Test
uv run pytest tests/unit/ -v
uv run pytest tests/integration/ -v

# Coverage
uv run pytest --cov=compliance_engine --cov-report=html
```

## Observability

### LangSmith Tracing

All LangGraph runs are automatically traced to LangSmith when `LANGCHAIN_TRACING_V2=true`.

- **Project:** `compliance-engine`
- **Dashboard:** https://smith.langchain.com
- **Traced:** Every node invocation, LLM call, token usage

### Azure Application Insights

Custom metrics tracked:

| Metric Name | Description |
|-------------|-------------|
| `audit.job.duration_ms` | End-to-end pipeline duration |
| `audit.violations.count` | Violations found per job |
| `audit.compliance.score` | % clean segments (0–100) |
| `audit.tokens.used` | Total GPT-4o tokens consumed |
| `audit.cost.usd` | Estimated dollar cost per audit |
| `video.duration_minutes` | Processed video length |

### Alert Rules (Recommended)

Configure in Azure Monitor:

- **Error rate > 5%** over 10 min → PagerDuty notification
- **P95 duration > 10 minutes** → Warning alert
- **Daily token spend > budget** → Billing alert

## Testing

```bash
# Run unit tests
uv run pytest tests/unit/ -v

# Run integration tests (requires Redis + mocked Azure)
uv run pytest tests/integration/ -v

# Run with coverage
uv run pytest --cov=compliance_engine --cov-report=html --cov-report=term-missing

# Run LangSmith evaluations
uv run python tests/langsmith_evals/run_evals.py
```

### Test Structure

- **unit/** - Isolated unit tests for each module
- **integration/** - Integration tests with mocked Azure SDK calls
- **langsmith_evals/** - LangSmith evaluation datasets for compliance detection accuracy

## Contributing

### PR Requirements

1. **Linting:** `ruff check . --fix` passes with zero errors
2. **Type Checking:** `mypy . --ignore-missing-imports` passes with zero errors
3. **Tests:** All existing tests pass + new tests for new features
4. **Coverage:** Minimum 70% code coverage maintained

### Development Setup

```bash
# Install dev dependencies
uv sync --dev

# Run in development mode
uv run uvicorn api.server:app --reload

# Run Celery worker
uv run celery -A workers.celery_app worker --loglevel=debug

# Run Streamlit
uv run streamlit run streamlit_app/app.py
```

## Verification Checklist

After setup, run the automated verification script to ensure all components are working:

```bash
# Run full verification suite
uv run scripts/verify_installation.py

# Skip Docker checks (if Docker not available)
uv run scripts/verify_installation.py --skip-docker

# Skip Azure service checks (if no Azure credentials configured)
uv run scripts/verify_installation.py --skip-azure

# Save report to JSON
uv run scripts/verify_installation.py --output verification_report.json
```

### Manual Verification Checklist

Run through these checks to confirm everything is working end-to-end:

```bash
# ✓ Dependency Installation
[ ] uv sync                          → installs cleanly without errors

# ✓ CLI Entry Point
[ ] uv run main.py --help            → shows help with --url option
[ ] uv run main.py --url <url> --estimate-only  → prints CostEstimate

# ✓ Docker Compose
[ ] docker-compose up                → all 4 services healthy (app, worker, redis, streamlit)

# ✓ API Endpoints
[ ] curl POST /audit                 → returns job_id
[ ] curl GET /audit/{job_id}         → returns AuditJob with status
[ ] curl GET /health                 → {"status": "ok"}
[ ] curl GET /ready                  → 200 (Redis + AI Search reachable)

# ✓ Streamlit Dashboard
[ ] uv run streamlit run streamlit_app/app.py  → dashboard opens on :8501

# ✓ Compliance Rules Indexing
[ ] uv run scripts/index_compliance_rules.py  → indexes without error

# ✓ Tests
[ ] pytest tests/ -v                 → all tests pass

# ✓ Code Quality
[ ] ruff check .                     → zero errors
[ ] mypy .                           → zero errors

# ✓ CI/CD
[ ] GitHub Actions push              → all 4 jobs green (lint, test, langsmith, docker)
```

## Troubleshooting

### Common Issues

**Video Indexer timeout:**
- Ensure video is < 60 minutes (`MAX_VIDEO_DURATION_MINUTES`)
- Check Video Indexer account region matches `VIDEO_INDEXER_LOCATION`

**Azure AI Search indexing fails:**
- Verify `AZURE_SEARCH_API_KEY` is admin key (not query key)
- Check index name matches `AZURE_SEARCH_INDEX_NAME`

**Celery tasks not processing:**
- Ensure Redis is running: `docker-compose ps`
- Check `REDIS_URL` in `.env` matches Docker Compose service name

**LangSmith tracing not working:**
- Verify `LANGCHAIN_API_KEY` is set
- Check `LANGCHAIN_TRACING_V2=true` in `.env`

**Verification script fails:**
- Check that all dependencies are installed: `uv sync --dev`
- Ensure `.env` file exists with required variables
- For Docker failures: `docker-compose down && docker-compose up -d`

## License

MIT License - see [LICENSE](LICENSE) for details.

## Support

- **Issues:** https://github.com/your-org/compliance-engine/issues
- **Discussions:** https://github.com/your-org/compliance-engine/discussions
- **Documentation:** https://your-org.github.io/compliance-engine/

---

**Built with ❤️ using LangGraph, Azure AI, and FastAPI**
