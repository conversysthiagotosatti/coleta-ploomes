"""Tasks assíncronos: sync por recurso, paralelismo controlado e batch."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable
from typing import Any

from asgiref.sync import sync_to_async

from core.config.env import get_settings
from core.observability.metrics import inc_integration_counter

from apps.ploomes.clients.ploomes_client import PloomesAPIError, summarize_ploomes_error_body
from apps.ploomes.repositories.sync_repository import SyncConflictError, SyncRepository
from apps.ploomes.repositories.tenant_resolver import TenantResolutionError, resolve_tenant
from apps.ploomes.services.ploomes_service import PloomesIntegrationService

log = logging.getLogger("ploomes.tasks")


async def _guard_semaphore(sem: asyncio.Semaphore, coro: Awaitable[Any]) -> Any:
    async with sem:
        return await coro


async def sync_deals(
    tenant_slug: str | None = None,
    *,
    idempotency_key: str | None = None,
    odata_filter: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await _sync_resource(
        "deals",
        tenant_slug,
        idempotency_key=idempotency_key,
        odata_filter=odata_filter,
        extra_params=extra_params,
    )


async def sync_contacts(
    tenant_slug: str | None = None,
    *,
    idempotency_key: str | None = None,
    odata_filter: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await _sync_resource(
        "contacts",
        tenant_slug,
        idempotency_key=idempotency_key,
        odata_filter=odata_filter,
        extra_params=extra_params,
    )


async def sync_activities(
    tenant_slug: str | None = None,
    *,
    idempotency_key: str | None = None,
    odata_filter: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await _sync_resource(
        "activities",
        tenant_slug,
        idempotency_key=idempotency_key,
        odata_filter=odata_filter,
        extra_params=extra_params,
        fetch_kind="activities",
    )


async def _sync_resource(
    resource: str,
    tenant_slug: str | None,
    *,
    idempotency_key: str | None,
    odata_filter: str | None,
    extra_params: dict[str, Any] | None,
    fetch_kind: str | None = None,
) -> dict[str, Any]:
    env = get_settings()
    key = idempotency_key or str(uuid.uuid4())
    repo = SyncRepository()

    try:
        tenant = await sync_to_async(resolve_tenant)(tenant_slug)
    except TenantResolutionError as exc:
        inc_integration_counter(tenant=tenant_slug or env.default_tenant_slug, resource=resource, outcome="tenant_error")
        return {"ok": False, "error": str(exc), "idempotency_key": key}

    try:
        run, cached = await sync_to_async(repo.try_begin)(
            tenant=tenant,
            resource=resource,
            idempotency_key=key,
        )
    except SyncConflictError as exc:
        inc_integration_counter(tenant=tenant.slug, resource=resource, outcome="conflict")
        return {"ok": False, "error": str(exc), "idempotency_key": key, "http_status_hint": 409}

    if cached:
        inc_integration_counter(tenant=tenant.slug, resource=resource, outcome="idempotent_hit")
        return {
            "ok": True,
            "idempotent_replay": True,
            "idempotency_key": key,
            "tenant": tenant.slug,
            "resource": resource,
            "stats": run.stats,
        }

    svc = PloomesIntegrationService(tenant)
    fk = fetch_kind or resource
    try:
        if fk == "deals":
            payload = await svc.fetch_deals(odata_filter=odata_filter, extra_params=extra_params)
        elif fk == "contacts":
            payload = await svc.fetch_contacts(odata_filter=odata_filter, extra_params=extra_params)
        elif fk == "activities":
            payload = await svc.fetch_activities(odata_filter=odata_filter, extra_params=extra_params)
        else:
            raise RuntimeError(f"fetch_kind inválido: {fk}")

        stats = {
            "count": payload.get("count"),
            "synced_at": payload.get("synced_at"),
            "batch_pages_estimate": (payload.get("count", 0) + env.page_size - 1) // env.page_size,
        }
        await sync_to_async(repo.complete_success)(run, stats)
        inc_integration_counter(tenant=tenant.slug, resource=resource, outcome="success")
        log.info(
            "sync_resource_ok",
            extra={
                "extra_fields": {
                    "tenant": tenant.slug,
                    "resource": resource,
                    "count": stats["count"],
                    "idempotency_key": key,
                }
            },
        )
        return {
            "ok": True,
            "idempotency_key": key,
            "tenant": tenant.slug,
            "resource": resource,
            "payload": payload,
            "stats": stats,
        }
    except PloomesAPIError as exc:
        msg = summarize_ploomes_error_body(exc.body, max_len=4000) or str(exc)
        await sync_to_async(repo.complete_failure)(run, msg)
        inc_integration_counter(tenant=tenant.slug, resource=resource, outcome="api_error")
        log.exception(
            "sync_resource_api_error",
            extra={
                "extra_fields": {
                    "tenant": tenant.slug,
                    "resource": resource,
                    "status": exc.status_code,
                    "idempotency_key": key,
                }
            },
        )
        return {
            "ok": False,
            "error": msg,
            "status_code": exc.status_code,
            "idempotency_key": key,
            "tenant": tenant.slug,
            "resource": resource,
        }
    except Exception as exc:
        await sync_to_async(repo.complete_failure)(run, str(exc))
        inc_integration_counter(tenant=tenant.slug, resource=resource, outcome="error")
        log.exception(
            "sync_resource_unhandled",
            extra={"extra_fields": {"tenant": tenant.slug, "resource": resource, "idempotency_key": key}},
        )
        return {"ok": False, "error": str(exc), "idempotency_key": key, "tenant": tenant.slug, "resource": resource}


async def sync_scheduled_integracao_conversys(tenant_slug: str | None = None) -> dict[str, Any]:
    """
    Integração agendada: deals + quotes + quotes@Products com gravação no Conversys (UPSERT).
    Respeita ``PLOOMES_MAX_REQUESTS_PER_MINUTE`` (limitador no cliente HTTP).
    """
    from apps.ploomes.scheduled_integracao import (
        run_integracao_conversys_full_all_active_tenants,
        run_integracao_conversys_full_for_tenant,
    )

    if tenant_slug and str(tenant_slug).strip():
        return await run_integracao_conversys_full_for_tenant(tenant_slug.strip())
    return await run_integracao_conversys_full_all_active_tenants()


async def sync_full(
    tenant_slug: str | None = None,
    *,
    base_idempotency_key: str | None = None,
    odata_filter: str | None = None,
) -> dict[str, Any]:
    """Executa deals, contacts e activities em paralelo com semáforo."""
    env = get_settings()
    sem = asyncio.Semaphore(max(1, env.max_concurrent_requests))
    base = base_idempotency_key or str(uuid.uuid4())

    async def one(label: str, coro):
        return label, await _guard_semaphore(sem, coro)

    results = await asyncio.gather(
        one("deals", sync_deals(tenant_slug, idempotency_key=f"{base}:deals", odata_filter=odata_filter)),
        one(
            "contacts",
            sync_contacts(tenant_slug, idempotency_key=f"{base}:contacts", odata_filter=odata_filter),
        ),
        one(
            "activities",
            sync_activities(tenant_slug, idempotency_key=f"{base}:activities", odata_filter=odata_filter),
        ),
    )
    out = {k: v for k, v in results}
    ok = all(isinstance(v, dict) and v.get("ok") for v in out.values())
    return {"ok": ok, "base_idempotency_key": base, "results": out}
