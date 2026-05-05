try:
    from apps.ploomes.tasks import celery_tasks  # noqa: F401 — registra tasks se Celery estiver instalado
except ImportError:
    celery_tasks = None  # type: ignore[misc, assignment]

from apps.ploomes.tasks.sync_tasks import sync_contacts, sync_deals, sync_full

__all__ = ("sync_deals", "sync_contacts", "sync_full")
