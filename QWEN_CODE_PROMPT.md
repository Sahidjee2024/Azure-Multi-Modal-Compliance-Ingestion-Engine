# QWEN_CODE_PROMPT.md
# Azure Multi-Modal Compliance Ingestion Engine
# ─────────────────────────────────────────────
# USAGE: Paste each PART sequentially into QWEN Code.
# Start a new session with Part 1. Resume subsequent parts by pasting
# the context reminder block at the top of each part first.
# ─────────────────────────────────────────────────────────────────────

═══════════════════════════════════════════════════════════════════════
PART 1 OF 4 — Project Scaffold, Config, Models & Azure Service Clients
═══════════════════════════════════════════════════════════════════════

## Context
You are building the **Azure Multi-Modal Compliance Ingestion Engine** — a
production-grade AI pipeline that:
- Downloads YouTube videos via yt-dlp
- Extracts transcripts + OCR via Azure Video Indexer
- Retrieves compliance rules via RAG on Azure AI Search
- Detects violations using GPT-4o (Azure OpenAI)
- Orchestrates the entire flow with LangGraph
- Exposes results via FastAPI + Celery + Redis job queue
- Monitors everything with LangSmith + Azure Application Insights

Read QWEN.md fully before writing any code.

---

## Part 1 Tasks

### 1.1 — Project Scaffold

Create the full directory structure as defined in QWEN.md. Create all
`__init__.py` files and empty placeholder modules. Create:

```
compliance_engine/
├── main.py
├── pyproject.toml
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── api/routes/ api/middleware/
├── agents/
├── services/
├── workers/
├── models/
├── config/
├── scripts/seeds/
├── tests/unit/ tests/integration/ tests/langsmith_evals/
└── streamlit_app/components/
```

**pyproject.toml** — configure with `uv`, Python 3.11+. Include ALL dependencies:
```
fastapi uvicorn[standard] pydantic pydantic-settings pydantic[email]
langchain langgraph langchain-openai langchain-community langsmith
azure-storage-blob azure-search-documents azure-identity
azure-keyvault-secrets azure-ai-videoindexer
opentelemetry-sdk azure-monitor-opentelemetry
celery[redis] redis
yt-dlp tenacity structlog slowapi
streamlit plotly weasyprint
httpx aiohttp
pytest pytest-asyncio pytest-mock ruff mypy
```

---

### 1.2 — Configuration (config/)

**config/settings.py** — `pydantic-settings` BaseSettings class that:
- Reads all vars from `.env` (see QWEN.md env section for full list)
- Has a `@property` for `is_production` → `APP_ENV == "production"`
- Has a `@validator` on `MAX_VIDEO_DURATION_MINUTES` (must be 1–180)
- Fetches secrets from Azure Key Vault at runtime if `AZURE_KEY_VAULT_URL` is set
  (use a `model_post_init` hook that calls the Key Vault client to overlay secrets)
- Exports a module-level `settings = Settings()` singleton

**config/logging.py** — structlog configuration:
- JSON renderer in production, ConsoleRenderer in development
- Bind `app_env`, `service_name="compliance-engine"` to every log event
- Configure stdlib `logging` to route through structlog processors

---

### 1.3 — Pydantic Models (models/)

Create all models with full type annotations and docstrings:

**models/compliance.py**
```python
class Severity(str, Enum): critical / warning / info
class ViolationReport(BaseModel):   # full spec from QWEN.md
class ComplianceReport(BaseModel):
    job_id: str
    video_url: str
    overall_score: float            # 0.0–100.0, % of clean segments
    total_segments: int
    violations: List[ViolationReport]
    violations_by_severity: Dict[Severity, int]
    most_violated_rules: List[str]
    recommendations_summary: str
    processing_duration_seconds: float
    created_at: datetime
    report_version: str             # ISO timestamp for versioning
```

**models/audit.py**
```python
class AuditRequest(BaseModel):
    video_url: HttpUrl
    compliance_ruleset: str = "default"
    webhook_url: Optional[HttpUrl] = None
    priority: Literal["low", "normal", "high"] = "normal"

class BatchAuditRequest(BaseModel):
    video_urls: List[HttpUrl]       # max 10
    compliance_ruleset: str
    webhook_url: Optional[HttpUrl] = None

class AuditStatus(str, Enum):
    queued / processing / completed / failed / partial

class AuditJob(BaseModel):
    job_id: str
    status: AuditStatus
    current_node: Optional[str]     # active LangGraph node name
    progress_pct: float             # 0–100
    created_at: datetime
    completed_at: Optional[datetime]
    report: Optional[ComplianceReport]
    error_message: Optional[str]
    cost_estimate: Optional[CostEstimate]

class CostEstimate(BaseModel):
    estimated_usd: float
    estimated_tokens: int
    estimated_duration_minutes: int
    breakdown: Dict[str, float]     # e.g. {"embedding": 0.02, "gpt4o": 0.45}
```

**models/video.py**
```python
class TranscriptSegment(BaseModel):
    segment_id: str
    text: str
    start_time: str                 # "HH:MM:SS"
    end_time: str
    confidence: float

class OCRBlock(BaseModel):
    block_id: str
    text: str
    timestamp: str
    confidence: float

class VideoInsights(BaseModel):
    video_id: str
    duration_seconds: int
    language: str
    transcript: List[TranscriptSegment]
    ocr_blocks: List[OCRBlock]
    key_phrases: List[str]
    named_entities: List[str]
```

**models/search.py**
```python
class ComplianceRule(BaseModel):
    chunk_id: str
    rule_text: str
    regulation_name: str
    severity: Severity
    category: str                   # e.g. "advertising", "privacy", "financial"
    embedding: Optional[List[float]] = None
```

---

### 1.4 — Azure Service Clients (services/)

Each client class:
- Takes `settings: Settings` in `__init__`
- All methods are `async`
- Every Azure SDK call wrapped in `@retry` from `tenacity`:
  ```python
  @retry(
      stop=stop_after_attempt(3),
      wait=wait_exponential(multiplier=1, min=2, max=30),
      reraise=True
  )
  ```
- Log every call start/end/error with structlog

**services/blob_storage.py** — `BlobStorageService`
```
async def upload_video(local_path: Path, blob_name: str) -> str  # returns SAS URL
async def upload_report(report: ComplianceReport, path: str) -> str
async def delete_blob(blob_name: str, container: str) -> None
async def get_report(path: str) -> ComplianceReport
async def list_reports_for_channel(channel_id: str) -> List[str]
```

**services/video_indexer.py** — `VideoIndexerService`
```
async def submit_video(sas_url: str, video_name: str) -> str          # returns indexer_video_id
async def poll_until_processed(video_id: str, timeout_minutes: int = 30) -> None
async def get_insights(video_id: str) -> VideoInsights
async def estimate_processing_time(duration_seconds: int) -> int      # estimated seconds
```
Implement the polling with `asyncio.sleep(30)` and a timeout guard.
Parse the Video Indexer insights JSON into clean `VideoInsights` model.

**services/ai_search.py** — `AISearchService`
```
async def create_or_update_index() -> None
async def upload_rules(rules: List[ComplianceRule]) -> None
async def hybrid_search(query: str, top_k: int = 5) -> List[ComplianceRule]
async def count_documents() -> int
```
Hybrid search must use both vector and BM25 keyword search simultaneously.

**services/azure_openai.py** — `AzureOpenAIService`
```
async def embed(text: str) -> List[float]
async def embed_batch(texts: List[str]) -> List[List[float]]
async def audit_segment(segment_text: str, rules: List[ComplianceRule]) -> ViolationReport
async def summarize_violations(violations: List[ViolationReport]) -> str
async def estimate_tokens(text: str) -> int
```
`audit_segment` must use GPT-4o with `response_format={"type": "json_object"}`.
Include the full system prompt from QWEN.md. Validate response with Pydantic — retry up to 2x.

**services/key_vault.py** — `KeyVaultService`
```
async def get_secret(name: str) -> str
async def get_secrets_batch(names: List[str]) -> Dict[str, str]
```

**services/app_insights.py** — `AppInsightsService`
```
def track_event(name: str, properties: Dict) -> None
def track_metric(name: str, value: float, properties: Dict = None) -> None
def track_exception(exc: Exception, properties: Dict = None) -> None
```
Use the `azure-monitor-opentelemetry` SDK. All methods sync (fire-and-forget).

---

### 1.5 — Verification

After creating all files, confirm:
- `uv sync` installs without errors (create pyproject.toml first)
- All models import cleanly: `python -c "from models import *"`
- All service client files are syntactically valid
- `.env.example` documents every variable from QWEN.md

---

═══════════════════════════════════════════════════════════════════════
PART 2 OF 4 — LangGraph Agents, Workers & FastAPI Backend
═══════════════════════════════════════════════════════════════════════

## Context Reminder (paste this at the start of a new session)
> We are building the Azure Multi-Modal Compliance Ingestion Engine.
> Part 1 is complete: project scaffold, config, all Pydantic models,
> and all 5 Azure service clients (BlobStorage, VideoIndexer, AISearch,
> AzureOpenAI, AppInsights) are implemented.
> Now building Part 2: LangGraph agents, Celery workers, FastAPI API.
> Read QWEN.md before continuing.

---

## Part 2 Tasks

### 2.1 — LangGraph State & Graph (agents/)

**agents/state.py**
Implement `ComplianceState` TypedDict exactly as defined in QWEN.md.
Add a `NodeProgress` TypedDict:
```python
class NodeProgress(TypedDict):
    node_name: str
    started_at: str
    completed_at: Optional[str]
    status: Literal["running", "completed", "failed"]
```
Add `node_progress: List[NodeProgress]` to `ComplianceState`.

**agents/graph.py**
- Define `route_on_error(state) -> str` router function
- Build the full `StateGraph` with conditional edges on every node (see QWEN.md graph definition)
- Add `SqliteSaver` checkpointing when `APP_ENV != "production"`, else `PostgresSaver`
- Export `compliance_graph = graph.compile(checkpointer=...)`
- Export `async def run_audit(job_id: str, request: AuditRequest) -> ComplianceReport`
  which invokes the graph with a config thread_id=job_id for checkpointing

---

### 2.2 — Node 1: Video Processor (agents/video_processor.py)

```python
async def video_processor_node(state: ComplianceState) -> ComplianceState:
```

Steps:
1. **Validate URL** — use yt-dlp `extract_info` (no download) to get video metadata
   - Check duration ≤ `MAX_VIDEO_DURATION_MINUTES` — raise if exceeded
   - Extract `channel_id`, `video_id`, `duration` for report versioning
   - Build `CostEstimate` and store in state
2. **Download video** — yt-dlp with `format="bestvideo[height<=720]+bestaudio/best[height<=720]"`
   - Save to `tempfile.mkdtemp()` / `{video_id}.mp4`
3. **Upload to Blob** — `BlobStorageService.upload_video()` → SAS URL
4. **Submit to Video Indexer** — `VideoIndexerService.submit_video(sas_url)`
5. **Poll until processed** — `VideoIndexerService.poll_until_processed(video_id)`
6. **Fetch insights** — `VideoIndexerService.get_insights(video_id)` → store in `state["video_insights"]`
7. **Cleanup** — delete temp file + temp blob
8. Log metrics: `video.duration_minutes`, `video.segments_count`
9. On any exception: set `state["error"] = str(exc)` and return state

---

### 2.3 — Node 2: RAG Workflow (agents/rag_workflow.py)

```python
async def rag_workflow_node(state: ComplianceState) -> ComplianceState:
```

Steps:
1. **Check Redis cache** — key `compliance_rules:last_indexed`
   - If cached and age < `COMPLIANCE_RULES_CACHE_TTL_HOURS`: log cache hit, return state unchanged
   - If stale or missing: proceed with indexing
2. **Load compliance documents** from `scripts/seed_compliance_docs/`
   - Support `.txt` and `.pdf` (use `pypdf` for PDF text extraction)
3. **Chunk** — split at 400 tokens with 50-token overlap using LangChain `RecursiveCharacterTextSplitter`
4. **Embed in batches** — `AzureOpenAIService.embed_batch()` with batch size 100
5. **Index** — `AISearchService.upload_rules(rules)` 
6. **Update cache** — set Redis key with current timestamp
7. Store loaded `compliance_chunks` count in state for logging
8. On exception: set `state["error"]`

---

### 2.4 — Node 3: Retrieval Engine (agents/retrieval_engine.py)

```python
async def retrieval_engine_node(state: ComplianceState) -> ComplianceState:
```

Steps:
1. Combine transcript segments + OCR blocks into a unified list of `ContentSegment`
   (each with `segment_id`, `text`, `start_time`, `end_time`, `source: Literal["transcript","ocr"]`)
2. **Sliding window** — group segments into overlapping windows of 3 (step=2)
   to avoid missing violations that span chunk boundaries
3. For each window:
   - Formulate a compliance query from the combined text
   - Call `AISearchService.hybrid_search(query, top_k=5)`
   - Store result in `state["retrieved_rules"][window_id]`
4. Use `asyncio.gather` with a `Semaphore(10)` for concurrent search calls
5. Log: total windows processed, avg rules retrieved per window

---

### 2.5 — Node 4: Compliance Auditor (agents/compliance_auditor.py)

```python
async def compliance_auditor_node(state: ComplianceState) -> ComplianceState:
```

Steps:
1. Build a list of `(window_id, segment_text, rules)` audit tasks from `state["retrieved_rules"]`
2. **Parallel GPT-4o calls** — `asyncio.gather` with `Semaphore(MAX_PARALLEL_SEGMENT_WORKERS)`
   - Each task calls `AzureOpenAIService.audit_segment(text, rules)`
   - Collect `ViolationReport` results
3. Aggregate into `ComplianceReport`:
   - `overall_score` = (segments with `violation_detected=False` / total) × 100
   - `violations_by_severity` = Counter on severity
   - `most_violated_rules` = top 3 rule_references by frequency
   - `recommendations_summary` = call `AzureOpenAIService.summarize_violations(violations)`
4. Track App Insights metrics: `audit.violations.count`, `audit.compliance.score`, `audit.tokens.used`
5. Save report to Blob: `BlobStorageService.upload_report(report, f"{channel_id}/{video_id}/{timestamp}.json")`
6. Fire webhook if `state["webhook_url"]` is set (HMAC-signed POST, async, non-blocking)

---

### 2.6 — Error Handler Node (agents/error_handler.py)

```python
async def error_handler_node(state: ComplianceState) -> ComplianceState:
```

- Log error with full structlog context (job_id, failed_node, error message)
- Track `AppInsightsService.track_exception`
- Build a partial `ComplianceReport` with `overall_score=0`, violations=[], error note in summary
- Upload partial report to Blob
- Fire webhook with `status="failed"` if webhook_url set
- Clear `state["error"]` so graph can reach END cleanly

---

### 2.7 — Celery Workers (workers/)

**workers/celery_app.py**
```python
celery_app = Celery(
    "compliance_engine",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)
celery_app.conf.task_routes = {
    "workers.audit_tasks.run_audit_task": {"queue": "audits"},
    "workers.audit_tasks.run_batch_audit_task": {"queue": "batch"},
}
```

**workers/audit_tasks.py**
```python
@celery_app.task(bind=True, max_retries=2, name="workers.audit_tasks.run_audit_task")
def run_audit_task(self, job_id: str, request_dict: dict) -> dict:
    # Convert to async: asyncio.run(run_audit(job_id, AuditRequest(**request_dict)))
    # Store job status updates in Redis (key: job:{job_id}) at each stage
    # Return serialized ComplianceReport dict

@celery_app.task(bind=True, name="workers.audit_tasks.run_batch_audit_task")
def run_batch_audit_task(self, batch_id: str, job_ids: List[str], requests: List[dict]) -> dict:
    # Dispatch individual run_audit_task for each job_id
    # Store batch status in Redis (key: batch:{batch_id})
```

Job status stored in Redis as JSON: `{status, current_node, progress_pct, error, report_json}`
Update Redis key at every LangGraph node transition.

---

### 2.8 — FastAPI Backend (api/)

**api/server.py** — app factory:
- CORS middleware (allow origins from settings)
- Mount rate limiter (slowapi, 60 req/min default, 5 req/min on POST /audit)
- Include routers: audit, health, reports
- Startup event: verify Redis connection, verify Azure AI Search index exists
- Exception handler for `RateLimitExceeded` → 429 response

**api/routes/audit.py**
```
POST /audit              → validate AuditRequest → enqueue run_audit_task → return {job_id, status: "queued"}
GET  /audit/{job_id}     → read Redis job:{job_id} → return AuditJob
GET  /audit/estimate     → ?video_url=... → yt-dlp metadata → CostEstimate (no job created)
POST /audit/batch        → validate BatchAuditRequest (max 10 URLs) → enqueue all → return {batch_id, job_ids}
GET  /audit/batch/{id}   → aggregate status of all jobs in batch
```

**api/routes/health.py**
```
GET /health   → {"status": "ok", "version": "1.0.0"}
GET /ready    → check Redis ping + Azure Search reachable → 200 or 503
```

**api/routes/reports.py**
```
GET /reports/{job_id}/download          → fetch JSON from Blob → return as file
GET /reports/{channel_id}/trend         → list report versions → compliance score over time
```

**api/middleware/rate_limit.py** — slowapi `Limiter` using client IP as key  
**api/middleware/telemetry.py** — App Insights request tracking middleware (log every request: method, path, status_code, duration_ms)

---

### 2.9 — CLI Entry Point (main.py)

```python
# uv run main.py --url <youtube_url> [--ruleset default] [--estimate-only]
```

- Parse args with `argparse`
- `--estimate-only`: fetch metadata → print `CostEstimate`, exit
- Otherwise: generate `job_id` (uuid4), call `asyncio.run(run_audit(job_id, request))`
- Print progress to console (poll node_progress from state)
- Print final compliance score + violation count on completion
- Save report to `./reports/{job_id}.json` locally

---

### 2.10 — Verification

- `uv run main.py --help` works
- `uv run uvicorn api.server:app --reload` starts without import errors
- `uv run celery -A workers.celery_app worker` starts
- All agents import cleanly
- Run `pytest tests/unit/` — all tests pass (write basic smoke tests for each agent node)

---

═══════════════════════════════════════════════════════════════════════
PART 3 OF 4 — Streamlit Dashboard, Scripts & Observability
═══════════════════════════════════════════════════════════════════════

## Context Reminder (paste this at the start of a new session)
> We are building the Azure Multi-Modal Compliance Ingestion Engine.
> Parts 1 & 2 are complete: scaffold, config, all models, all Azure service
> clients, all 4 LangGraph agent nodes + error handler, Celery workers,
> and the full FastAPI backend (audit, health, reports routes) are done.
> Now building Part 3: Streamlit dashboard, compliance indexing script,
> observability setup, and integration tests.
> Read QWEN.md before continuing.

---

## Part 3 Tasks

### 3.1 — Compliance Rules Indexing Script (scripts/)

**scripts/index_compliance_rules.py**
A standalone CLI script (run once at setup, or on demand):
```
uv run scripts/index_compliance_rules.py [--force-reindex]
```
Steps:
1. Load all files from `scripts/seed_compliance_docs/`
2. Support `.txt`, `.pdf` (pypdf), `.md`
3. Chunk with `RecursiveCharacterTextSplitter` (400 tokens / 50 overlap)
4. Display progress bar (use `rich` or `tqdm`)
5. Embed in batches of 100 via `AzureOpenAIService.embed_batch()`
6. `--force-reindex`: delete and recreate the Azure AI Search index before uploading
7. Print summary: "Indexed N chunks from M documents in Xs. Est. cost: $X.XX"
8. Update Redis cache key `compliance_rules:last_indexed`

**scripts/seed_compliance_docs/**
Create 3 realistic sample compliance documents as `.txt` files:
- `ftc_advertising_guidelines.txt` — 10–15 rules about advertising claims, endorsements, disclosures
- `gdpr_video_consent.txt` — 8–10 rules about recording consent, data subject rights
- `financial_promotions_standard.txt` — 10 rules about financial product promotions, risk warnings
Each rule in format: `RULE-{ID}: {rule_text}. Severity: {critical|warning|info}. Category: {category}.`

---

### 3.2 — Streamlit Dashboard (streamlit_app/)

**streamlit_app/app.py** — main entrypoint
```
uv run streamlit run streamlit_app/app.py
```
Sidebar navigation with 4 pages:
- 🎯 New Audit
- 📊 Results
- 📈 Trend Analysis
- ⚙️ Settings

---

**streamlit_app/components/audit_trigger.py** — "New Audit" page
- URL input (text_input with YouTube URL validation)
- Ruleset selector (selectbox: default / advertising / financial / privacy / custom)
- Optional webhook URL input (collapsed expander)
- **[Estimate Cost]** button:
  - Calls `GET /audit/estimate?video_url=...`
  - Shows CostEstimate in a `st.metric` row: Est. Cost / Est. Tokens / Est. Duration
- **[Start Audit]** button:
  - POST to `/audit` → store `job_id` in `st.session_state`
  - Switch to Results page
- Batch mode toggle (expander): text_area for multiple URLs, one per line

---

**streamlit_app/components/progress_tracker.py** — live progress panel
- Auto-polls `GET /audit/{job_id}` every 3 seconds with `st.empty()` + `time.sleep`
- Animated stepper showing 4 nodes: Video Processor → RAG Workflow → Retrieval Engine → Compliance Auditor
  - Each step: ⏳ pending / 🔄 running (spinner) / ✅ done / ❌ failed
- Overall `st.progress(progress_pct / 100)` bar
- Live log area: show current node name + elapsed time
- When completed: render `report_viewer` component

---

**streamlit_app/components/violation_timeline.py** — timeline chart
Build a Plotly scatter/bar chart:
- X-axis: video timestamp (seconds)
- Y-axis: violation severity (critical=3, warning=2, info=1)
- Color: violation type
- Hover tooltip: segment_id, evidence (truncated), recommendation
- If no violations: show a green "All Clear ✅" banner

---

**streamlit_app/components/severity_breakdown.py** — severity pie chart
Build a Plotly donut chart:
- Segments: Critical / Warning / Info / Clean
- Color scheme: red / amber / blue / green
- Center label: overall compliance score (e.g. "87% Clean")
- Below chart: `st.metric` row for each severity count

---

**streamlit_app/components/report_viewer.py** — full results page
Layout:
1. **Header** — video URL, audit date, job_id, processing duration
2. **Score card** — big `st.metric` for compliance score + delta vs previous audit (if available)
3. **Charts row** — `st.columns(2)`: [timeline chart] [severity donut]
4. **Violations table** — `st.dataframe` with columns:
   Timestamp | Severity | Type | Rule Reference | Evidence | Recommendation
   - Sorted by severity (critical first)
   - Color-coded severity badge (use `st.markdown` with inline HTML)
5. **Expandable section** per violation: full evidence + recommendation text
6. **Download buttons** row:
   - [⬇ Download JSON] — `st.download_button` with raw report JSON
   - [⬇ Download PDF] — call WeasyPrint to render HTML → PDF, then `st.download_button`
7. **Recommendations Summary** — `st.info` box with GPT-4o summary text

**PDF generation** — create a clean HTML template in `streamlit_app/report_template.html`
with Jinja2 rendering, then WeasyPrint to bytes.

---

**streamlit_app/components/trend_view.py** — trend analysis page
- Channel ID input → calls `GET /reports/{channel_id}/trend`
- Plotly line chart: x=audit_date, y=compliance_score
- Color band: green (>90%) / amber (70–90%) / red (<70%)
- Table: list of all audits for channel with score, top violation type

---

### 3.3 — Observability Setup

**Full LangSmith integration in agents/graph.py:**
- Set `LANGCHAIN_TRACING_V2=true` via settings
- Tag every graph run with metadata: `job_id`, `video_url`, `compliance_ruleset`
- Add LangSmith `RunTree` context for the entire `run_audit` call

**App Insights instrumentation:**
- In `api/middleware/telemetry.py`: log every HTTP request as App Insights `Request` telemetry
- In each agent node: log node start/end events via `AppInsightsService.track_event`
- In `compliance_auditor.py`: log all 6 custom metrics from QWEN.md
- In `workers/audit_tasks.py`: log Celery task start/end/failure events

---

### 3.4 — Integration Tests (tests/integration/)

Write integration tests for each of the following (use `pytest-asyncio`, mock Azure SDK calls):

**tests/integration/test_video_processor.py**
- Mock `yt-dlp` metadata fetch
- Mock `BlobStorageService.upload_video` → return fake SAS URL
- Mock `VideoIndexerService.poll_until_processed`
- Mock `VideoIndexerService.get_insights` → return fixture `VideoInsights`
- Assert state has `video_insights` populated and no error

**tests/integration/test_retrieval_engine.py**
- Mock `AISearchService.hybrid_search` → return 3 fake rules per query
- Input state with 5 transcript segments
- Assert `retrieved_rules` has keys for all windows

**tests/integration/test_compliance_auditor.py**
- Mock `AzureOpenAIService.audit_segment` → return violation fixture
- Assert `ComplianceReport` aggregation is correct
- Test edge case: 0 violations → score = 100.0
- Test edge case: all violations critical → score = 0.0

**tests/integration/test_full_graph.py**
- Wire all mocked services together
- Run `compliance_graph.invoke(initial_state)`
- Assert final state has `final_report` populated and `error` is None

---

### 3.5 — Verification

- `uv run streamlit run streamlit_app/app.py` opens without errors
- `uv run scripts/index_compliance_rules.py --help` works
- `pytest tests/integration/ -v` → all tests pass
- Streamlit pages all render without exceptions in dry-run mode

---

═══════════════════════════════════════════════════════════════════════
PART 4 OF 4 — Docker, CI/CD, Enhancements & Final Polish
═══════════════════════════════════════════════════════════════════════

## Context Reminder (paste this at the start of a new session)
> We are building the Azure Multi-Modal Compliance Ingestion Engine.
> Parts 1–3 are complete:
>   - Full project scaffold, config, Pydantic models, Azure service clients
>   - All LangGraph agent nodes, Celery workers, FastAPI backend
>   - Streamlit dashboard (5 pages/components), indexing script, integration tests
> Now building Part 4: Docker setup, CI/CD, enhancements, and final polish.
> Read QWEN.md before continuing.

---

## Part 4 Tasks

### 4.1 — Docker Setup

**Dockerfile** (multi-stage):
```dockerfile
# Stage 1: builder — install uv, sync deps
FROM python:3.11-slim AS builder
RUN pip install uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# Stage 2: runtime
FROM python:3.11-slim AS runtime
COPY --from=builder /app/.venv /app/.venv
COPY . /app
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONPATH=/app
EXPOSE 8000
CMD ["uvicorn", "api.server:app", "--host", "0.0.0.0", "--port", "8000"]
```

**docker-compose.yml** — local dev stack:
```yaml
services:
  api:
    build: .
    ports: ["8000:8000"]
    env_file: .env
    depends_on: [redis]

  worker:
    build: .
    command: celery -A workers.celery_app worker -Q audits,batch --concurrency=4
    env_file: .env
    depends_on: [redis]

  streamlit:
    build: .
    command: streamlit run streamlit_app/app.py --server.port 8501
    ports: ["8501:8501"]
    env_file: .env

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
```

Add a `docker-compose.override.yml` for dev hot-reload (mount source as volume).

---

### 4.2 — GitHub Actions CI/CD (.github/workflows/ci.yml)

Four jobs:

**lint:**
```yaml
- ruff check . --select E,F,I
- mypy . --ignore-missing-imports
```

**test:**
```yaml
- uv sync --dev
- pytest tests/unit/ tests/integration/ -v --tb=short --cov=. --cov-report=xml
- Upload coverage to Codecov
```

**langsmith-eval:**
```yaml
- Run only on main branch
- uv run python tests/langsmith_evals/run_evals.py
- Assert compliance detection F1 score > 0.85
```

**docker-deploy:**
```yaml
- Triggered only on: push to main + all tests pass
- az acr build → push image to Azure Container Registry
- az containerapp update → rolling deploy
```

Add `AZURE_CREDENTIALS`, `LANGCHAIN_API_KEY`, `ACR_NAME` as GitHub secrets.

---

### 4.3 — LangSmith Evaluation Suite (tests/langsmith_evals/)

**tests/langsmith_evals/run_evals.py**
Create a LangSmith evaluation dataset with 5 annotated test cases:

```python
test_cases = [
    {
        "video_id": "test_001",
        "transcript": "Our product guarantees you'll lose 10 pounds in 7 days or your money back!",
        "expected_violation": True,
        "expected_severity": "critical",
        "expected_category": "advertising"
    },
    {
        "video_id": "test_002",
        "transcript": "Check out this amazing new gadget — link in description.",
        "expected_violation": False,
    },
    # ... 3 more cases covering financial, privacy, and brand safety
]
```

Evaluator functions:
- `violation_detection_accuracy`: precision/recall on `violation_detected`
- `severity_accuracy`: exact match on severity for true positives
- `rule_reference_relevance`: LLM-graded (0–1) relevance of cited rule to evidence

Run with `langsmith.evaluate()` and assert overall F1 > 0.85.

---

### 4.4 — Enhancement: Webhook Firing (complete implementation)

In `agents/compliance_auditor.py`, implement the webhook firing function:

```python
async def fire_webhook(url: str, report: ComplianceReport, secret: str) -> None:
    payload = report.model_dump_json()
    signature = hmac.new(
        secret.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.post(
            url,
            content=payload,
            headers={
                "Content-Type": "application/json",
                "X-Compliance-Signature": f"sha256={signature}",
                "X-Job-Id": report.job_id,
            }
        )
```
Non-blocking: wrap in `asyncio.create_task()` — don't await directly in the node.
Log success/failure without raising (webhook failure must not fail the audit).

---

### 4.5 — Enhancement: Cost Tracking

In `api/routes/audit.py`, after each completed job:
- Read `report.estimated_tokens` from state
- Call `AppInsightsService.track_metric("audit.cost.usd", estimated_cost)`
- Accumulate daily spend in Redis: `INCRBYFLOAT daily_spend:{date} {cost}`
- In `GET /health/costs` endpoint: return today's spend + estimated monthly projection

---

### 4.6 — Enhancement: Report PDF Export

In `streamlit_app/app.py` and `api/routes/reports.py`:
Create `streamlit_app/utils/pdf_export.py`:
```python
def generate_pdf_report(report: ComplianceReport) -> bytes:
    # Load report_template.html (Jinja2)
    # Render with report data
    # WeasyPrint HTML → bytes
    # Return PDF bytes
```

`streamlit_app/report_template.html` — professional HTML template:
- Company logo placeholder
- Audit summary header (job_id, date, score)
- Violations table with color-coded severity
- Charts embedded as base64 PNG (use kaleido to export Plotly → PNG)
- Recommendations section
- Styled with embedded CSS (no external dependencies — WeasyPrint compatible)

---

### 4.7 — README.md

Write a comprehensive `README.md`:

**Sections:**
1. **Overview** — 3-sentence project description with architecture diagram (ASCII)
2. **Quick Start** — 5 commands to get running locally with Docker Compose
3. **Prerequisites** — all Azure services to provision, with links to Azure portal
4. **Environment Setup** — copy `.env.example`, fill in each variable (explain what each is)
5. **Index Compliance Rules** — `uv run scripts/index_compliance_rules.py`
6. **Running an Audit** — CLI example + API example (curl)
7. **Streamlit Dashboard** — screenshot description + how to open
8. **Project Structure** — directory tree with one-line description per folder
9. **Architecture Deep Dive** — LangGraph flow explanation, each node's responsibilities
10. **Enhancements** — list all 9 enhancements with 1-line descriptions
11. **CI/CD** — GitHub Actions jobs + required secrets
12. **Observability** — LangSmith dashboard link pattern + App Insights metrics list
13. **Contributing** — ruff / mypy / pytest requirements for PRs

---

### 4.8 — Final Polish & Consistency Pass

Do a full-codebase review:

1. **Import consistency** — ensure all modules use absolute imports from `compliance_engine` root
2. **Type hints** — every function has full parameter + return type annotations
3. **Docstrings** — every class and public method has a one-line docstring
4. **Error messages** — all raised exceptions include context (job_id, node name, operation)
5. **structlog** — every module has `log = structlog.get_logger()` at top, all log events follow `domain.action` pattern
6. **Settings access** — no module imports `os.environ` directly; all config via `settings` singleton
7. **Test coverage** — verify `pytest tests/unit/ tests/integration/` passes with > 70% coverage
8. **Ruff** — `ruff check . --fix` passes with zero errors
9. **Mypy** — `mypy . --ignore-missing-imports` passes with zero errors
10. **docker-compose up** — all 4 services start and `/health` returns 200

---

### 4.9 — Final Verification Checklist

Confirm each item works end-to-end:

```
[ ] uv sync                           → installs cleanly
[ ] uv run main.py --help             → shows help
[ ] uv run main.py --url <url> --estimate-only  → prints CostEstimate
[ ] docker-compose up                 → all 4 services healthy
[ ] curl POST /audit                  → returns job_id
[ ] curl GET /audit/{job_id}          → returns AuditJob with status
[ ] curl GET /health                  → {"status": "ok"}
[ ] curl GET /ready                   → 200 (Redis + AI Search reachable)
[ ] uv run streamlit run streamlit_app/app.py → dashboard opens on :8501
[ ] scripts/index_compliance_rules.py → indexes without error
[ ] pytest tests/ -v                  → all tests pass
[ ] ruff check .                      → zero errors
[ ] mypy .                            → zero errors
[ ] GitHub Actions push               → all 4 jobs green
```

If any item fails, fix it before considering Part 4 complete.
