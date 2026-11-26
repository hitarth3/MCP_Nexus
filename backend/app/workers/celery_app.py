from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "mcp_nexus_workers",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "periodic-server-health-checks": {
            "task": "app.workers.tasks.health_check_servers",
            "schedule": 60.0,
        },
        "periodic-capability-sync": {
            "task": "app.workers.tasks.sync_server_capabilities",
            "schedule": crontab(minute="*/15"),
        },
        "periodic-analytics-aggregation": {
            "task": "app.workers.tasks.aggregate_analytics",
            "schedule": crontab(minute="*/5"),
        },
        "periodic-rag-vector-sync": {
            "task": "app.workers.tasks.reindex_tool_vectors",
            "schedule": crontab(minute="*/10"),
        },
        "periodic-job-reconciliation": {
            "task": "app.workers.tasks.reconcile_stale_executions",
            "schedule": 120.0,
        },
    },
)
