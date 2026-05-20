"""Filas Celery (Redis/RabbitMQ) — descomente/configure broker em produção."""

from __future__ import annotations

from asgiref.sync import async_to_sync
from celery import shared_task

from apps.ploomes.historico_contrato_vencimento import run_notificacoes
from apps.ploomes.tasks.sync_tasks import (
    sync_contacts,
    sync_deals,
    sync_full,
    sync_scheduled_integracao_conversys,
)
from core.config.env import get_settings


@shared_task(name="ploomes.celery.sync_deals")
def celery_sync_deals(
    tenant_slug: str | None = None,
    idempotency_key: str | None = None,
    odata_filter: str | None = None,
) -> dict:
    return async_to_sync(sync_deals)(
        tenant_slug,
        idempotency_key=idempotency_key,
        odata_filter=odata_filter,
    )


@shared_task(name="ploomes.celery.sync_contacts")
def celery_sync_contacts(
    tenant_slug: str | None = None,
    idempotency_key: str | None = None,
    odata_filter: str | None = None,
) -> dict:
    return async_to_sync(sync_contacts)(
        tenant_slug,
        idempotency_key=idempotency_key,
        odata_filter=odata_filter,
    )


@shared_task(name="ploomes.celery.sync_full")
def celery_sync_full(
    tenant_slug: str | None = None,
    base_idempotency_key: str | None = None,
    odata_filter: str | None = None,
) -> dict:
    return async_to_sync(sync_full)(
        tenant_slug,
        base_idempotency_key=base_idempotency_key,
        odata_filter=odata_filter,
    )


@shared_task(name="ploomes.celery.integracao_conversys_full")
def celery_integracao_conversys_full(tenant_slug: str | None = None) -> dict:
    """Carga completa Ploomes + gravação Conversys (agendamento horário via Celery Beat)."""
    return async_to_sync(sync_scheduled_integracao_conversys)(tenant_slug)


@shared_task(name="ploomes.celery.aviso_propostas_vencimento")
def celery_aviso_propostas_vencimento() -> dict:
    """Aviso de negócios com término próximo — FinishDate na janela (Postgres + e-mail/Telegram)."""
    return run_notificacoes(get_settings())
