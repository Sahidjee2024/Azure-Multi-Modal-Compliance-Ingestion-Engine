"""
Celery application configuration for the Compliance Engine.

This module sets up the Celery app with Redis broker/backend and configures
task routing for different audit task types.

Usage:
    # Start worker
    uv run celery -A workers.celery_app worker -l info -Q audits

    # Or in code
    from workers.celery_app import celery_app
    from workers.audit_tasks import run_audit_task

    result = run_audit_task.delay(job_id, request_dict)
"""

import logging

from celery import Celery
from celery.schedules import crontab

from config.settings import settings

logger = logging.getLogger(__name__)

# Create Celery app
celery_app = Celery(
    "compliance_engine",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

# Configure Celery
celery_app.conf.update(
    # Task routing
    task_routes={
        "workers.audit_tasks.run_audit_task": {"queue": "audits"},
        "workers.audit_tasks.run_batch_audit_task": {"queue": "batch"},
    },
    # Worker settings
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=100,
    # Task settings
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_track_started=True,
    task_send_sent_event=True,
    # Result settings
    result_expires=3600,  # 1 hour
    result_extended=True,  # Store task name and args
    # Serialization
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Timezone
    timezone="UTC",
    enable_utc=True,
    # Monitoring
    worker_send_task_events=True,
    task_send_sent_event=True,
    # Rate limiting
    task_default_rate_limit="10/m",
    # Retries
    task_default_retry_delay=60,
    task_max_retries=3,
    # Batches
    task_acks_on_failure_or_timeout=True,
)

# Optional: Configure periodic tasks (if needed)
celery_app.conf.beat_schedule = {
    # Example: Clean up old job statuses every hour
    # "cleanup-old-jobs": {
    #     "task": "workers.audit_tasks.cleanup_old_jobs",
    #     "schedule": crontab(minute=0, hour="*"),
    # },
}

logger.info(
    "celery.configured",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)
