# QWEN.md — Azure Multi-Modal Compliance Ingestion Engine

## Project Identity

**Name:** Azure Multi-Modal Compliance Ingestion Engine  
**Type:** Production-grade AI pipeline — LangGraph orchestration + Azure services  
**Purpose:** Automated video compliance auditing — ingests YouTube videos, extracts multimodal content (transcripts + OCR), cross-references regulatory rules via RAG, and produces structured JSON violation reports using GPT-4o.

Think of it as an **AI compliance officer that watches videos, cross-references regulations, and files detailed violation reports automatically.**

---

## Architecture Overview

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
  └── Azure Application Insights    → telemetry + alerts

Enhancements (beyond base spec)
  ├── Redis + Celery                 → robust async job queue (replaces FastAPI BackgroundTasks)
  ├── structlog                      → structured JSON logging throughout
  ├── slowapi                        → rate limiting on FastAPI endpoints
  ├── Parallel segment processing    → asyncio.gather on compliance auditor batches
  ├── Rules embedding cache          → skip re-embedding unchanged compliance docs
  ├── Exponential backoff            → tenacity retry on all Azure SDK calls
  ├── Webhook support                → POST to callback URL on job completion
  ├── Cost estimation endpoint       → GET /audit/estimate before committing tokens
  ├── Batch audit mode               → submit multiple URLs in one job
  └── Report versioning              → track compliance score trends per channel/content
```

---

## Project Structure

```
compliance_engine/
├── main.py                          # CLI entry point
├── pyproject.toml                   # uv managed dependencies
├── .env.example                     # all required env vars documented
├── Dockerfile
├── docker-compose.yml               # local dev: app + Redis
├── .github/
│   └── workflows/
│       └── ci.yml                   # lint + test + LangSmith regression
│
├── api/
│   ├── __init__.py
│   ├── server.py                    # FastAPI app factory
│   ├── routes/
│   │   ├── audit.py                 # POST /audit, GET /audit/{job_id}, POST /audit/batch
│   │   ├── health.py                # GET /health, GET /ready
│   │   └── reports.py               # GET /reports/{job_id}/download
│   └── middleware/
│       ├── rate_limit.py            # slowapi integration
│       └── telemetry.py             # App Insights request tracking
│
├── agents/                          # LangGraph nodes
│   ├── __init__.py
│   ├── state.py                     # ComplianceState TypedDict
│   ├── graph.py                     # StateGraph definition + edges
│   ├── video_processor.py           # Node 1
│   ├── rag_workflow.py              # Node 2
│   ├── retrieval_engine.py          # Node 3
│   ├── compliance_auditor.py        # Node 4 (parallel GPT-4o calls)
│   └── error_handler.py             # conditional edge on failures
│
├── services/                        # Azure service clients (thin wrappers)
│   ├── __init__.py
│   ├── blob_storage.py
│   ├── video_indexer.py
│   ├── ai_search.py
│   ├── azure_openai.py
│   ├── key_vault.py
│   └── app_insights.py
│
├── workers/                         # Celery tasks
│   ├── __init__.py
│   ├── celery_app.py
│   └── audit_tasks.py
│
├── models/                          # Pydantic v2 schemas
│   ├── __init__.py
│   ├── audit.py                     # AuditRequest, AuditJob, AuditStatus
│   ├── compliance.py                # ViolationReport, ComplianceReport, Severity
│   ├── video.py                     # VideoInsights, TranscriptSegment, OCRBlock
│   └── search.py                    # ComplianceRule, SearchResult
│
├── config/
│   ├── __init__.py
│   ├── settings.py                  # pydantic-settings BaseSettings
│   └── logging.py                   # structlog configuration
│
├── scripts/
│   ├── index_compliance_rules.py    # one-time: chunk + embed + index rules
│   └── seed_compliance_docs/        # sample regulatory PDFs/txts
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── langsmith_evals/             # LangSmith evaluation datasets
│
└── streamlit_app/
    ├── app.py                       # Streamlit dashboard
    └── components/
        ├── audit_trigger.py
        ├── progress_tracker.py
        ├── violation_timeline.py    # chart: violations by timestamp
        ├── severity_breakdown.py    # pie chart
        └── report_viewer.py
```

---

## Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| Orchestration | LangGraph (StateGraph + checkpointing) | SqliteSaver dev / PostgresSaver prod |
| LLM | Azure OpenAI — GPT-4o | Structured JSON output mode |
| Embeddings | Azure OpenAI — text-embedding-3-small | |
| Video Download | yt-dlp | 720p max, temp dir |
| Video Intelligence | Azure Video Indexer | REST API + polling |
| Vector Database | Azure AI Search | Hybrid search (vector + BM25) |
| Blob Storage | Azure Blob Storage | temp-videos + reports containers |
| Backend API | FastAPI (async) | |
| Job Queue | Redis + Celery | replaces BackgroundTasks |
| Frontend | Streamlit | |
| LLM Tracing | LangSmith | auto-traced via LangGraph |
| Production Monitoring | Azure Application Insights | custom metrics + alerts |
| Secrets Management | Azure Key Vault | runtime secret fetch |
| Structured Output | Pydantic v2 | |
| Structured Logging | structlog | JSON log output |
| Rate Limiting | slowapi | |
| Retry Logic | tenacity | exponential backoff |
| Package Manager | uv | always use uv, never pip directly |
| Deployment | Azure Container Apps + Docker | |
| CI/CD | GitHub Actions | |

---

## Environment Variables (.env)

```env
# Azure OpenAI
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_API_KEY=
AZURE_OPENAI_GPT4O_DEPLOYMENT=gpt-4o
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=text-embedding-3-small
AZURE_OPENAI_API_VERSION=2024-02-01

# Azure Video Indexer
VIDEO_INDEXER_ACCOUNT_ID=
VIDEO_INDEXER_LOCATION=
VIDEO_INDEXER_SUBSCRIPTION_ID=
VIDEO_INDEXER_RESOURCE_GROUP=

# Azure Blob Storage
AZURE_STORAGE_CONNECTION_STRING=
AZURE_STORAGE_TEMP_CONTAINER=temp-videos
AZURE_STORAGE_REPORTS_CONTAINER=reports

# Azure AI Search
AZURE_SEARCH_ENDPOINT=
AZURE_SEARCH_API_KEY=
AZURE_SEARCH_INDEX_NAME=compliance-rules

# Azure Key Vault
AZURE_KEY_VAULT_URL=

# Azure Application Insights
APPLICATIONINSIGHTS_CONNECTION_STRING=

# LangSmith
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=
LANGCHAIN_PROJECT=compliance-engine

# Redis / Celery
REDIS_URL=redis://localhost:6379/0

# App settings
APP_ENV=development
LOG_LEVEL=INFO
MAX_VIDEO_DURATION_MINUTES=60
COMPLIANCE_RULES_CACHE_TTL_HOURS=24
MAX_PARALLEL_SEGMENT_WORKERS=5
WEBHOOK_SECRET=
```

---

## Key Implementation Rules

### Package Management
- Always use `uv add <package>` — never `pip install`
- Python version: 3.11+
- All dependencies locked in `pyproject.toml`

### Async Patterns
- All Azure service clients must be async (`aiohttp` or SDK async clients)
- Use `asyncio.gather` with semaphore-controlled concurrency for parallel GPT-4o calls in the compliance auditor (default: 5 concurrent, configurable via `MAX_PARALLEL_SEGMENT_WORKERS`)
- Video Indexer polling must use async sleep (`asyncio.sleep(30)`) not blocking `time.sleep`

### LangGraph State
```python
class ComplianceState(TypedDict):
    job_id: str
    video_url: str
    video_insights: Optional[VideoInsights]
    compliance_chunks: List[ComplianceRule]
    retrieved_rules: Dict[str, List[ComplianceRule]]   # segment_id → rules
    violation_reports: List[ViolationReport]
    final_report: Optional[ComplianceReport]
    error: Optional[str]
    cost_estimate: Optional[CostEstimate]
    webhook_url: Optional[str]
```

### Error Handling
- Every Azure SDK call wrapped in `tenacity` retry with exponential backoff (max 3 retries)
- LangGraph conditional edge: if `state["error"]` is set, route to `error_handler` node
- Error handler logs to App Insights, saves partial report to Blob, fires webhook with error status

### Pydantic Compliance Output (CRITICAL)
GPT-4o must return ONLY this JSON — validate strictly, retry up to 2 times on malformed output:
```python
class ViolationReport(BaseModel):
    segment_id: str
    timestamp_start: str
    timestamp_end: str
    violation_detected: bool
    violation_type: str
    severity: Literal["critical", "warning", "info"]
    rule_reference: str
    evidence: str
    recommendation: str
```

### Structured Logging
```python
import structlog
log = structlog.get_logger()
log.info("audit.started", job_id=job_id, video_url=url, env=settings.APP_ENV)
```
All log events follow `<domain>.<action>` naming: `audit.started`, `video.uploaded`, `segment.violation_found`, etc.

### Cost Estimation (Enhancement)
Before running a full audit:
- Estimate video duration from yt-dlp metadata
- Project transcript token count (avg 150 words/min × 1.3 token/word)
- Calculate: embedding cost + GPT-4o input/output cost per segment
- Return `CostEstimate` model with `estimated_usd`, `estimated_tokens`, `estimated_duration_minutes`
- Expose as `GET /audit/estimate?video_url=...`

### Compliance Rules Caching (Enhancement)
- On `rag_workflow` node startup: check a Redis key `compliance_rules:last_indexed`
- If cache age < `COMPLIANCE_RULES_CACHE_TTL_HOURS`, skip re-embedding and use existing Azure AI Search index
- Cache invalidation: `POST /admin/rules/reindex` endpoint triggers fresh embed+index cycle

### Webhook Support (Enhancement)
- `AuditRequest` accepts optional `webhook_url: Optional[HttpUrl]`
- On job completion (success or error): POST to `webhook_url` with `ComplianceReport` payload
- Sign payload with HMAC-SHA256 using `WEBHOOK_SECRET` in `X-Compliance-Signature` header

### Batch Audit Mode (Enhancement)
- `POST /audit/batch` accepts `{"video_urls": [...], "compliance_ruleset": "...", "webhook_url": "..."}`
- Creates one Celery task per URL, returns `{"batch_id": "...", "job_ids": [...]}`
- `GET /audit/batch/{batch_id}` returns aggregate status across all jobs

### Report Versioning (Enhancement)
- Each report stored as `reports/{channel_id}/{video_id}/{timestamp}.json`
- `GET /reports/{channel_id}/trend` returns compliance score over time per channel
- Enables tracking whether a content creator improves or worsens compliance over time

---

## LangGraph Graph Definition

```python
graph = StateGraph(ComplianceState)
graph.add_node("video_processor",    video_processor_node)
graph.add_node("rag_workflow",       rag_workflow_node)
graph.add_node("retrieval_engine",   retrieval_engine_node)
graph.add_node("compliance_auditor", compliance_auditor_node)
graph.add_node("error_handler",      error_handler_node)

graph.add_edge(START, "video_processor")
graph.add_conditional_edges("video_processor",    route_on_error, {"ok": "rag_workflow",       "error": "error_handler"})
graph.add_conditional_edges("rag_workflow",        route_on_error, {"ok": "retrieval_engine",   "error": "error_handler"})
graph.add_conditional_edges("retrieval_engine",    route_on_error, {"ok": "compliance_auditor", "error": "error_handler"})
graph.add_edge("compliance_auditor", END)
graph.add_edge("error_handler",      END)

def route_on_error(state: ComplianceState) -> str:
    return "error" if state.get("error") else "ok"
```

---

## Streamlit Dashboard Spec

Pages / sections:
1. **Audit Trigger** — input YouTube URL + ruleset selector + optional webhook URL + cost estimate preview button → Submit
2. **Live Progress** — poll `GET /audit/{job_id}` every 3s, show which LangGraph node is active with animated stepper
3. **Results View:**
   - Compliance score gauge (big number: % clean segments)
   - Violation timeline chart (x=timestamp, y=severity, color by type)
   - Severity breakdown pie chart
   - Full violations table (sortable by severity, timestamp, type)
   - Expandable rows showing evidence + recommendation
4. **Report Download** — JSON button + PDF export via WeasyPrint
5. **Trend View** — line chart of compliance scores per channel over time (report versioning feature)

---

## CI/CD (GitHub Actions)

```yaml
# .github/workflows/ci.yml
jobs:
  lint:        ruff check + mypy
  test:        pytest unit/ + pytest integration/ (with Azure emulator)
  langsmith:   run LangSmith eval datasets on compliance_auditor node
  docker:      build + push to Azure Container Registry
  deploy:      az containerapp update (on main branch only)
```

---

## Azure Application Insights — Custom Metrics

| Metric Name | Description |
|---|---|
| `audit.job.duration_ms` | End-to-end pipeline duration |
| `audit.violations.count` | Violations found per job |
| `audit.compliance.score` | % clean segments (0–100) |
| `audit.tokens.used` | Total GPT-4o tokens consumed |
| `audit.cost.usd` | Estimated dollar cost per audit |
| `video.duration_minutes` | Processed video length |

**Alert Rules:**
- Error rate > 5% over 10 min window → PagerDuty notification
- `audit.job.duration_ms` P95 > 10 minutes → warning alert
- Daily token spend > budget threshold → billing alert

---

## Notes for QWEN Code

- Build incrementally — complete each phase fully before moving to the next
- All service clients in `services/` must be independently testable (dependency injection friendly)
- Never hardcode credentials — always read from `settings.py` which pulls from Key Vault / env vars
- Every new feature must have at minimum a unit test skeleton created alongside it
- Use type hints everywhere — the codebase targets mypy strict mode
- When in doubt about Azure SDK async patterns, prefer the `azure-*-aio` async SDK variants
