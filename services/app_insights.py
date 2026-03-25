"""
Azure Application Insights service for the Compliance Engine.

This module provides telemetry tracking for Application Insights including
custom events, metrics, and exception tracking.

Usage:
    from services import AppInsightsService
    from config import settings
    
    app_insights = AppInsightsService(settings)
    
    # Track a custom event
    app_insights.track_event("audit.started", {"job_id": "123"})
    
    # Track a metric
    app_insights.track_metric("audit.duration_ms", 1500.0)
    
    # Track an exception
    app_insights.track_exception(ValueError("Invalid input"))
"""

import sys
import traceback
from typing import Any, Optional

import structlog
from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    ConsoleMetricExporter,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.semconv.resource import ResourceAttributes

from config.settings import Settings

log = structlog.get_logger(__name__)


class AppInsightsService:
    """
    Service for Azure Application Insights telemetry.
    
    This class provides methods for tracking custom events, metrics,
    and exceptions with Application Insights using OpenTelemetry.
    
    Attributes:
        settings: Application settings instance
        connection_string: App Insights connection string
        is_production: Whether running in production environment
    
    Example:
        >>> service = AppInsightsService(settings)
        >>> service.track_event("audit.completed", {"job_id": "123"})
    """
    
    # Custom metric names
    METRIC_AUDIT_DURATION_MS = "audit.job.duration_ms"
    METRIC_AUDIT_VIOLATIONS_COUNT = "audit.violations.count"
    METRIC_AUDIT_COMPLIANCE_SCORE = "audit.compliance.score"
    METRIC_AUDIT_TOKENS_USED = "audit.tokens.used"
    METRIC_AUDIT_COST_USD = "audit.cost.usd"
    METRIC_VIDEO_DURATION_MINUTES = "video.duration_minutes"
    
    def __init__(self, settings: Settings) -> None:
        """
        Initialize the Application Insights service.
        
        Args:
            settings: Application settings with App Insights connection string
        """
        self.settings = settings
        self.connection_string = settings.APPLICATIONINSIGHTS_CONNECTION_STRING
        self.is_production = settings.is_production
        
        self._tracer_provider: Optional[TracerProvider] = None
        self._meter_provider: Optional[MeterProvider] = None
        self._meter: Optional[metrics.Meter] = None
        
        # Initialize if connection string is available
        if self.connection_string:
            self._initialize()
        else:
            log.warning(
                "app_insights.not_configured",
                message="APPLICATIONINSIGHTS_CONNECTION_STRING not set, "
                "telemetry will not be collected",
            )
    
    def _initialize(self) -> None:
        """Initialize OpenTelemetry providers."""
        # Create resource with service information
        resource = Resource.create(
            attributes={
                ResourceAttributes.SERVICE_NAME: "compliance-engine",
                ResourceAttributes.SERVICE_VERSION: "1.0.0",
                ResourceAttributes.DEPLOYMENT_ENVIRONMENT: self.settings.APP_ENV,
            }
        )
        
        # Configure trace provider
        if self.is_production and self.connection_string:
            # In production, use Azure Monitor exporter
            # Note: azure-monitor-opentelemetry-exporter package required
            try:
                from azure.monitor.opentelemetry import configure_azure_monitor
                
                configure_azure_monitor(
                    connection_string=self.connection_string,
                    resource=resource,
                )
                log.info("app_insights.configured.azure_monitor")
            except ImportError:
                log.warning(
                    "app_insights.azure_monitor.not_available",
                    message="azure-monitor-opentelemetry-exporter not installed, "
                    "using console exporter",
                )
                self._setup_console_exporters(resource)
        else:
            # Development: use console exporters
            self._setup_console_exporters(resource)
    
    def _setup_console_exporters(self, resource: Resource) -> None:
        """Set up console exporters for development."""
        # Trace provider with console exporter
        self._tracer_provider = TracerProvider(resource=resource)
        self._tracer_provider.add_span_processor(
            SimpleSpanProcessor(ConsoleSpanExporter())
        )
        trace.set_tracer_provider(self._tracer_provider)

        # Meter provider with console exporter (using correct API)
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader

        metric_reader = PeriodicExportingMetricReader(ConsoleMetricExporter())
        self._meter_provider = MeterProvider(
            resource=resource,
            metric_readers=[metric_reader],
        )
        metrics.set_meter_provider(self._meter_provider)

        # Get meter
        self._meter = metrics.get_meter("compliance-engine")

        log.info("app_insights.configured.console")
    
    def track_event(
        self,
        name: str,
        properties: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Track a custom event.
        
        Args:
            name: Event name (use dot notation: domain.action)
            properties: Optional event properties
        
        Example:
            >>> track_event("audit.started", {"job_id": "123", "video_url": "..."})
        """
        if not self.connection_string:
            return
        
        log.info(
            f"app_insights.event.{name}",
            **(properties or {}),
        )
        
        # Also record as span event if tracer is available
        if self._tracer_provider:
            tracer = trace.get_tracer(__name__)
            with tracer.start_as_current_span(name) as span:
                if properties:
                    for key, value in properties.items():
                        span.set_attribute(key, str(value))
    
    def track_metric(
        self,
        name: str,
        value: float,
        properties: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Track a custom metric.
        
        Args:
            name: Metric name
            value: Metric value
            properties: Optional additional properties
        
        Example:
            >>> track_metric("audit.duration_ms", 1500.0, {"job_id": "123"})
        """
        if not self.connection_string or not self._meter:
            return
        
        # Log the metric
        log.info(
            "app_insights.metric",
            name=name,
            value=value,
            **(properties or {}),
        )
        
        # Record with OpenTelemetry
        try:
            # Create or get counter/gauge
            # For simplicity, using histogram for all metrics
            histogram = self._meter.create_histogram(
                name=name,
                description=f"Custom metric: {name}",
            )
            histogram.record(value, attributes=properties or {})
        except Exception as e:
            log.warning(
                "app_insights.metric.record_failed",
                name=name,
                error=str(e),
            )
    
    def track_exception(
        self,
        exc: BaseException,
        properties: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Track an exception.
        
        Args:
            exc: Exception instance
            properties: Optional additional properties
        
        Example:
            >>> try:
            ...     risky_operation()
            ... except Exception as e:
            ...     track_exception(e, {"operation": "risky"})
        """
        if not self.connection_string:
            return
        
        # Extract exception details
        exc_type = type(exc).__name__
        exc_message = str(exc)
        exc_traceback = "".join(traceback.format_tb(exc.__traceback__))
        
        # Log the exception
        log.error(
            "app_insights.exception",
            exception_type=exc_type,
            exception_message=exc_message,
            exception_traceback=exc_traceback,
            **(properties or {}),
        )
        
        # Record with OpenTelemetry
        if self._tracer_provider:
            tracer = trace.get_tracer(__name__)
            with tracer.start_as_current_span("exception") as span:
                span.record_exception(exc)
                span.set_attribute("exception.type", exc_type)
                span.set_attribute("exception.message", exc_message)
                if properties:
                    for key, value in properties.items():
                        span.set_attribute(key, str(value))
    
    def track_audit_started(
        self,
        job_id: str,
        video_url: str,
        ruleset: str = "default",
    ) -> None:
        """
        Track audit job start event.
        
        Args:
            job_id: Unique job identifier
            video_url: YouTube URL of the video
            ruleset: Compliance ruleset name
        """
        self.track_event(
            "audit.started",
            properties={
                "job_id": job_id,
                "video_url": video_url[:100] + "..." if len(video_url) > 100 else video_url,
                "ruleset": ruleset,
            },
        )
    
    def track_audit_completed(
        self,
        job_id: str,
        duration_ms: float,
        violations_count: int,
        compliance_score: float,
        tokens_used: int,
        cost_usd: float,
    ) -> None:
        """
        Track audit job completion with all key metrics.
        
        Args:
            job_id: Unique job identifier
            duration_ms: Total processing duration in milliseconds
            violations_count: Number of violations detected
            compliance_score: Overall compliance score (0-100)
            tokens_used: Total LLM tokens consumed
            cost_usd: Estimated cost in USD
        """
        self.track_event(
            "audit.completed",
            properties={
                "job_id": job_id,
                "duration_ms": duration_ms,
                "violations_count": violations_count,
                "compliance_score": compliance_score,
            },
        )
        
        # Track individual metrics
        self.track_metric(self.METRIC_AUDIT_DURATION_MS, duration_ms, {"job_id": job_id})
        self.track_metric(self.METRIC_AUDIT_VIOLATIONS_COUNT, violations_count, {"job_id": job_id})
        self.track_metric(self.METRIC_AUDIT_COMPLIANCE_SCORE, compliance_score, {"job_id": job_id})
        self.track_metric(self.METRIC_AUDIT_TOKENS_USED, tokens_used, {"job_id": job_id})
        self.track_metric(self.METRIC_AUDIT_COST_USD, cost_usd, {"job_id": job_id})
    
    def track_video_processed(
        self,
        video_id: str,
        duration_minutes: float,
        segments_count: int,
    ) -> None:
        """
        Track video processing metrics.
        
        Args:
            video_id: Video identifier
            duration_minutes: Video duration in minutes
            segments_count: Number of transcript segments
        """
        self.track_metric(
            self.METRIC_VIDEO_DURATION_MINUTES,
            duration_minutes,
            {"video_id": video_id},
        )
        
        self.track_event(
            "video.processed",
            properties={
                "video_id": video_id,
                "duration_minutes": duration_minutes,
                "segments_count": segments_count,
            },
        )
    
    def close(self) -> None:
        """Clean up OpenTelemetry providers."""
        if self._meter_provider:
            # Flush pending metrics
            self._meter_provider.shutdown()
            self._meter_provider = None
        
        if self._tracer_provider:
            self._tracer_provider.shutdown()
            self._tracer_provider = None
        
        log.info("app_insights.closed")


# Convenience functions for module-level access
_default_service: Optional[AppInsightsService] = None


def get_service(settings: Settings) -> AppInsightsService:
    """Get or create the default App Insights service instance."""
    global _default_service
    if _default_service is None:
        _default_service = AppInsightsService(settings)
    return _default_service


def track_event(name: str, properties: Optional[dict[str, Any]] = None) -> None:
    """Track a custom event using the default service."""
    from config import settings
    get_service(settings).track_event(name, properties)


def track_metric(name: str, value: float, properties: Optional[dict[str, Any]] = None) -> None:
    """Track a custom metric using the default service."""
    from config import settings
    get_service(settings).track_metric(name, value, properties)


def track_exception(exc: BaseException, properties: Optional[dict[str, Any]] = None) -> None:
    """Track an exception using the default service."""
    from config import settings
    get_service(settings).track_exception(exc, properties)
