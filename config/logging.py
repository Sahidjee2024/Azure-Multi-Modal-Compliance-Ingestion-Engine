"""
Structured logging configuration for the Compliance Engine.

This module configures structlog for structured JSON logging in production
and human-readable console output in development.

Features:
- JSON logging for production (parseable by Application Insights, Datadog, etc.)
- Console rendering for development with colors and formatting
- Automatic binding of common context (app_env, service_name, etc.)
- Integration with Python stdlib logging
- Timestamp, log level, logger name, and message in every log entry

Usage:
    from config.logging import setup_logging, get_logger
    
    # Configure logging at application startup
    setup_logging()
    
    # Get a logger
    log = get_logger(__name__)
    
    # Log with structured data
    log.info("audit.started", job_id=job_id, video_url=url)
    log.error("video.download_failed", error=str(exc), duration=duration)
"""

import logging
import sys
from typing import Any, Optional

import structlog
from structlog.types import EventDict, WrappedLogger

from config.settings import settings


# =============================================================================
# Log event processors
# =============================================================================

def add_app_context(
    logger: WrappedLogger,
    method_name: str,
    event_dict: EventDict,
) -> EventDict:
    """
    Add application context to every log event.
    
    This includes:
    - app_env: Current environment (development/staging/production)
    - service_name: Service identifier
    - app_version: Application version
    
    Args:
        logger: The logger instance
        method_name: The logging method name (info, error, etc.)
        event_dict: The event dictionary to modify
        
    Returns:
        Modified event dictionary with context
    """
    event_dict["app_env"] = settings.APP_ENV
    event_dict["service_name"] = "compliance-engine"
    event_dict["app_version"] = "1.0.0"
    return event_dict


def setup_logging(
    log_level: Optional[str] = None,
    json_logs: Optional[bool] = None,
) -> None:
    """
    Configure structlog and stdlib logging.
    
    This function sets up:
    1. structlog processors chain for formatting log events
    2. stdlib logging handlers (console with appropriate formatter)
    3. Integration between structlog and stdlib logging
    
    Args:
        log_level: Override for log level (defaults to settings.LOG_LEVEL)
        json_logs: Force JSON output (defaults to False for dev, True for prod)
    
    Example:
        >>> setup_logging()  # Uses settings
        >>> setup_logging(log_level="DEBUG")  # Override level
        >>> setup_logging(json_logs=True)  # Force JSON output
    """
    # Determine log level
    level = log_level or settings.LOG_LEVEL
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    
    # Determine JSON output
    if json_logs is None:
        json_logs = settings.is_production
    
    # Configure structlog processors
    processors = [
        # Add context from structlog.contextvars
        structlog.contextvars.merge_contextvars,
        
        # Add standard fields
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        
        # Add application context
        add_app_context,
        
        # Handle exceptions
        structlog.processors.format_exc_info,
        structlog.processors.StackInfoRenderer(),
    ]
    
    if json_logs:
        # Production: JSON output
        processors.append(structlog.processors.JSONRenderer())
    else:
        # Development: Console output with colors
        processors.append(
            structlog.dev.ConsoleRenderer(
                colors=True,
                exception_formatter=structlog.dev.rich_traceback,
            )
        )
    
    # Configure structlog
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Configure stdlib logging
    log_handler = logging.StreamHandler(sys.stdout)
    log_handler.setLevel(numeric_level)
    
    if json_logs:
        # JSON formatter for stdlib logs
        log_handler.setFormatter(
            logging.Formatter(
                '{"timestamp": "%(asctime)s", '
                '"level": "%(levelname)s", '
                '"logger": "%(name)s", '
                '"message": "%(message)s"}'
            )
        )
    else:
        # Console formatter for stdlib logs
        log_handler.setFormatter(
            logging.Formatter(
                "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
    
    # Configure root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)
    
    # Remove existing handlers to avoid duplicates
    root_logger.handlers.clear()
    root_logger.addHandler(log_handler)
    
    # Configure structlog to use stdlib logging
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    
    # Log configuration summary
    log = structlog.get_logger(__name__)
    log.info(
        "logging.configured",
        level=level,
        json_logs=json_logs,
        environment=settings.APP_ENV,
    )


# =============================================================================
# Logger utilities
# =============================================================================

def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """
    Get a configured structlog logger.
    
    This is a convenience wrapper around structlog.get_logger() that
    ensures consistent logger naming throughout the application.
    
    Args:
        name: Logger name (typically __name__ of the module)
        
    Returns:
        A configured structlog BoundLogger
        
    Example:
        >>> log = get_logger(__name__)
        >>> log.info("user.logged_in", user_id=123)
    """
    return structlog.get_logger(name)


def bind_context(**kwargs: Any) -> None:
    """
    Bind context variables to the current context.
    
    These variables will be included in all subsequent log events
    in the current context (e.g., current request, current job).
    
    Args:
        **kwargs: Context variables to bind
        
    Example:
        >>> bind_context(job_id="abc123", user_id=456)
        >>> log.info("processing.started")  # Will include job_id and user_id
    """
    structlog.contextvars.bind_contextvars(**kwargs)


def clear_context() -> None:
    """
    Clear all bound context variables.
    
    Call this at the end of a request/job to prevent context leakage.
    """
    structlog.contextvars.clear_contextvars()


# =============================================================================
# Logging conventions
# =============================================================================
"""
Log Event Naming Convention:
    All log events follow the pattern: <domain>.<action>
    
    Examples:
    - audit.started, audit.completed, audit.failed
    - video.downloaded, video.uploaded, video.processed
    - segment.analyzed, segment.violation_found
    - rag.indexed, rag.searched, rag.cache_hit
    
Context Variables:
    Common context variables to include:
    - job_id: Unique job identifier
    - video_url: Source video URL
    - segment_id: Video segment identifier
    - violation_type: Type of compliance violation
    - severity: Violation severity (critical/warning/info)
    - duration_ms: Operation duration in milliseconds
    - error: Error message (on error logs)

Severity Levels:
    - DEBUG: Detailed technical information for debugging
    - INFO: Normal operational events (audit started, video processed)
    - WARNING: Unexpected but handled events (retry, cache miss)
    - ERROR: Error events that require attention (API failure, validation error)
    - CRITICAL: System-level failures (service unavailable, data corruption)
"""
