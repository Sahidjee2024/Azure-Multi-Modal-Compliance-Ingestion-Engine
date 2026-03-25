"""
Unit tests for FastAPI API routes.

This module contains smoke tests for the API routes to verify
they import correctly and have the expected endpoints.

Run with:
    uv run pytest tests/unit/test_api.py -v
"""

import pytest


class TestAPIImports:
    """Test that API modules import correctly."""

    def test_server_imports(self):
        """Test that server module imports correctly."""
        from api.server import app, create_app
        assert app is not None
        assert callable(create_app)

    def test_audit_routes_import(self):
        """Test that audit routes import correctly."""
        from api.routes.audit import router
        assert router is not None

    def test_health_routes_import(self):
        """Test that health routes import correctly."""
        from api.routes.health import router
        assert router is not None

    def test_reports_routes_import(self):
        """Test that reports routes import correctly."""
        from api.routes.reports import router
        assert router is not None

    def test_middleware_imports(self):
        """Test that middleware modules import correctly."""
        from api.middleware.rate_limit import limiter, rate_limit_exceeded_handler
        from api.middleware.telemetry import TelemetryMiddleware

        assert limiter is not None
        assert callable(rate_limit_exceeded_handler)
        assert TelemetryMiddleware is not None


class TestFastAPIApp:
    """Tests for the FastAPI application."""

    def test_app_creation(self):
        """Test that app is created with correct properties."""
        from api.server import app

        assert app.title == "Azure Multi-Modal Compliance Ingestion Engine"
        assert app.version == "1.0.0"

    def test_app_has_routes(self):
        """Test that app has expected routes."""
        from api.server import app

        routes = [route.path for route in app.routes]

        assert "/health" in routes
        assert "/ready" in routes
        assert "/audit" in routes
        assert "/audit/{job_id}" in routes
        assert "/audit/estimate" in routes
        assert "/reports/{job_id}/download" in routes

    @pytest.mark.asyncio
    async def test_health_endpoint(self):
        """Test health endpoint returns OK."""
        from api.server import app
        from fastapi.testclient import TestClient

        with TestClient(app) as client:
            response = client.get("/health")
            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"
            assert "version" in data

    @pytest.mark.asyncio
    async def test_root_endpoint(self):
        """Test root endpoint returns API info."""
        from api.server import app
        from fastapi.testclient import TestClient

        with TestClient(app) as client:
            response = client.get("/")
            assert response.status_code == 200
            data = response.json()
            assert "name" in data
            assert "version" in data


class TestWorkers:
    """Tests for Celery workers."""

    def test_celery_app_imports(self):
        """Test that Celery app imports correctly."""
        from workers.celery_app import celery_app
        assert celery_app is not None

    def test_audit_tasks_import(self):
        """Test that audit tasks import correctly."""
        from workers.audit_tasks import run_audit_task, run_batch_audit_task
        assert run_audit_task is not None
        assert run_batch_audit_task is not None

    def test_celery_task_names(self):
        """Test that Celery tasks have correct names."""
        from workers.audit_tasks import run_audit_task, run_batch_audit_task

        assert run_audit_task.name == "workers.audit_tasks.run_audit_task"
        assert run_batch_audit_task.name == "workers.audit_tasks.run_batch_audit_task"


class TestModels:
    """Tests for Pydantic models."""

    def test_audit_request_model(self):
        """Test AuditRequest model."""
        from models.audit import AuditRequest
        from pydantic import HttpUrl

        request = AuditRequest(
            video_url=HttpUrl("https://youtube.com/watch?v=test"),
            compliance_ruleset="default",
        )

        assert request.video_url is not None
        assert request.compliance_ruleset == "default"
        assert request.priority == "normal"

    def test_cost_estimate_model(self):
        """Test CostEstimate model."""
        from models.audit import CostEstimate

        estimate = CostEstimate(
            estimated_usd=0.47,
            estimated_tokens=3500,
            estimated_duration_minutes=5,
            breakdown={"embedding": 0.02, "gpt4o": 0.45},
        )

        assert estimate.estimated_usd == 0.47
        assert estimate.estimated_tokens == 3500
        assert estimate.embedding_cost == 0.02
        assert estimate.gpt4o_cost == 0.45

    def test_violation_report_model(self):
        """Test ViolationReport model."""
        from models.compliance import ViolationReport

        report = ViolationReport(
            segment_id="seg_1",
            timestamp_start="00:00:00",
            timestamp_end="00:00:30",
            violation_detected=True,
            violation_type="Test Violation",
            severity="warning",
            rule_reference="RULE-TEST-001",
            evidence="Test evidence text",
            recommendation="Test recommendation",
        )

        assert report.violation_detected is True
        assert report.severity == "warning"

    def test_compliance_report_model(self):
        """Test ComplianceReport model."""
        from datetime import datetime, timezone

        from models.compliance import ComplianceReport, ViolationReport

        report = ComplianceReport(
            job_id="job_123",
            video_url="https://youtube.com/watch?v=test",
            overall_score=85.5,
            total_segments=20,
            violations=[],
            processing_duration_seconds=120.5,
            created_at=datetime.now(timezone.utc),
            report_version="2024-03-24T10:30:00Z",
        )

        assert report.overall_score == 85.5
        assert report.compliance_status == "partial"
        assert report.violation_count == 0

    def test_video_insights_model(self):
        """Test VideoInsights model."""
        from models.video import OCRBlock, TranscriptSegment, VideoInsights

        insights = VideoInsights(
            video_id="test_video",
            duration_seconds=300,
            language="en",
            transcript=[
                TranscriptSegment(
                    segment_id="seg_1",
                    text="Test transcript",
                    start_time="00:00:00",
                    end_time="00:00:30",
                    confidence=0.95,
                )
            ],
            ocr_blocks=[
                OCRBlock(
                    block_id="ocr_1",
                    text="Test OCR",
                    timestamp="00:00:05",
                    confidence=0.98,
                )
            ],
            key_phrases=["test phrase"],
            named_entities=["Test Entity"],
        )

        assert insights.duration_minutes == 5.0
        assert insights.transcript_count == 1
        assert insights.ocr_count == 1

    def test_compliance_rule_model(self):
        """Test ComplianceRule model."""
        from models.search import ComplianceRule

        rule = ComplianceRule(
            chunk_id="chunk_001",
            rule_text="Test rule text",
            regulation_name="Test Regulation",
            severity="critical",
            category="advertising",
        )

        assert rule.chunk_id == "chunk_001"
        assert rule.severity == "critical"
        assert rule.category == "advertising"


class TestConfig:
    """Tests for configuration modules."""

    def test_settings_import(self):
        """Test that settings module imports correctly."""
        from config.settings import settings
        assert settings is not None

    def test_settings_has_required_fields(self):
        """Test that settings has required fields."""
        from config.settings import settings

        assert hasattr(settings, "APP_ENV")
        assert hasattr(settings, "AZURE_OPENAI_ENDPOINT")
        assert hasattr(settings, "REDIS_URL")

    def test_logging_import(self):
        """Test that logging module imports correctly."""
        from config.logging import setup_logging
        assert callable(setup_logging)


class TestServices:
    """Tests for service clients."""

    def test_blob_storage_import(self):
        """Test that blob storage service imports correctly."""
        from services.blob_storage import BlobStorageService
        assert BlobStorageService is not None

    def test_video_indexer_import(self):
        """Test that video indexer service imports correctly."""
        from services.video_indexer import VideoIndexerService
        assert VideoIndexerService is not None

    def test_ai_search_import(self):
        """Test that AI search service imports correctly."""
        from services.ai_search import AISearchService
        assert AISearchService is not None

    def test_azure_openai_import(self):
        """Test that Azure OpenAI service imports correctly."""
        from services.azure_openai import AzureOpenAIService
        assert AzureOpenAIService is not None

    def test_app_insights_import(self):
        """Test that App Insights service imports correctly."""
        from services.app_insights import AppInsightsService
        assert AppInsightsService is not None

    def test_key_vault_import(self):
        """Test that Key Vault service imports correctly."""
        from services.key_vault import KeyVaultService
        assert KeyVaultService is not None
