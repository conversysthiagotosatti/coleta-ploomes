"""Sincronização GET /Fields (API s06) → PostgreSQL Conversys (``ploomes_ploomesfield``)."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from django.core.cache import cache
from django.db import close_old_connections

from apps.ploomes.clients.ploomes_client import AsyncPloomesClient, PloomesAPIError, summarize_ploomes_error_body
from apps.ploomes.conversys_postgres_deals import conversys_postgres_configured
from apps.ploomes.conversys_postgres_fields import (
    persist_fields_batch_sync_pg,
    persist_fields_snapshot_sync_pg,
    read_fields_dashboard_snapshot,
)
from apps.ploomes.repositories.tenant_resolver import TenantResolutionError, resolve_tenant
from core.config.env import ServiceEnv, get_settings

log = logging.getLogger("ploomes.fields_conversys")

CACHE_PREFIX = "fields_conversys"
ACTIVE_RUN_IDS_KEY = f"{CACHE_PREFIX}:active_run_ids"
BATCH_SIZE = 100


def progress_cache_key(run_id: str) -> str:
    return f"{CACHE_PREFIX}:{run_id}"


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def register_fields_run(run_id: str) -> None:
    ids = list(cache.get(ACTIVE_RUN_IDS_KEY) or [])
    if run_id not in ids:
        ids.append(run_id)
    cache.set(ACTIVE_RUN_IDS_KEY, ids[:50], timeout=7200)


def unregister_fields_run(run_id: str) -> None:
    ids = list(cache.get(ACTIVE_RUN_IDS_KEY) or [])
    ids = [x for x in ids if x != run_id]
    cache.set(ACTIVE_RUN_IDS_KEY, ids, timeout=7200)


def get_active_fields_run_snapshots() -> list[dict[str, Any]]:
    ids = list(cache.get(ACTIVE_RUN_IDS_KEY) or [])
    result: list[dict[str, Any]] = []
    keep: list[str] = []
    for rid in ids:
        st = cache.get(progress_cache_key(rid))
        if not st:
            continue
        if st.get("status") in ("success", "failed"):
            continue
        keep.append(rid)
        result.append(st)
    if keep != ids:
        cache.set(ACTIVE_RUN_IDS_KEY, keep, timeout=7200)
    return result


def build_fields_ploomes_client(env: ServiceEnv, user_key: str) -> AsyncPloomesClient:
    base = (env.ploomes_fields_api_url or env.ploomes_contacts_api_url or env.ploomes_api_url).strip().rstrip("/")
    return AsyncPloomesClient(
        user_key,
        base_url=base,
        timeout_s=env.request_timeout,
        max_retries=env.retry_attempts,
        page_size=env.page_size,
        activities_path=env.ploomes_activities_path,
    )


async def _fetch_all_fields(client: AsyncPloomesClient) -> list[dict[str, Any]]:
    async with client:
        return await client.get_fields()


async def _run_fields_sync_async(
    env: ServiceEnv,
    *,
    tenant_slug: str | None,
    cliente_id: int,
    run_id: str,
) -> None:
    api_base = (env.ploomes_fields_api_url or env.ploomes_contacts_api_url or env.ploomes_api_url).rstrip("/")
    state: dict[str, Any] = {
        "run_id": run_id,
        "status": "running",
        "phase": "fetch",
        "api_base": api_base,
        "cliente_id": cliente_id,
        "tenant_slug": tenant_slug,
        "fetched": 0,
        "saved": 0,
        "pages_estimate": 0,
        "started_at": _iso_now(),
        "finished_at": None,
        "error": None,
    }
    cache.set(progress_cache_key(run_id), state, timeout=7200)

    try:
        tenant = await asyncio.to_thread(resolve_tenant, tenant_slug)
        user_key = tenant.ploomes_user_key
        if not (user_key or "").strip():
            raise TenantResolutionError("User-Key Ploomes ausente para o tenant.")

        client = build_fields_ploomes_client(env, user_key)
        rows = await _fetch_all_fields(client)
        state["fetched"] = len(rows)
        state["pages_estimate"] = max(1, (len(rows) + env.page_size - 1) // env.page_size)
        state["phase"] = "persist"
        cache.set(progress_cache_key(run_id), state, timeout=7200)

        payload: dict[str, Any] = {"value": rows}
        total_saved = 0
        for i in range(0, len(rows), BATCH_SIZE):
            chunk = rows[i : i + BATCH_SIZE]
            saved = await asyncio.to_thread(persist_fields_batch_sync_pg, env, cliente_id, chunk)
            total_saved += saved
            state["saved"] = total_saved
            cache.set(progress_cache_key(run_id), state, timeout=7200)

        await asyncio.to_thread(persist_fields_snapshot_sync_pg, env, cliente_id, payload)

        state["status"] = "success"
        state["phase"] = "done"
        state["finished_at"] = _iso_now()
        cache.set(progress_cache_key(run_id), state, timeout=7200)
        log.info(
            "fields_conversys_sync_ok",
            extra={"extra_fields": {"run_id": run_id, "cliente_id": cliente_id, "fetched": len(rows), "saved": total_saved}},
        )
    except TenantResolutionError as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
        state["finished_at"] = _iso_now()
        cache.set(progress_cache_key(run_id), state, timeout=7200)
    except PloomesAPIError as exc:
        detail = summarize_ploomes_error_body(exc.body, max_len=2000)
        state["status"] = "failed"
        state["error"] = f"API Ploomes HTTP {exc.status_code}" + (f" — {detail}" if detail else "")
        state["finished_at"] = _iso_now()
        cache.set(progress_cache_key(run_id), state, timeout=7200)
    except Exception as exc:
        log.exception("fields_conversys_sync_failed", extra={"extra_fields": {"run_id": run_id}})
        state["status"] = "failed"
        state["error"] = str(exc)
        state["finished_at"] = _iso_now()
        cache.set(progress_cache_key(run_id), state, timeout=7200)
    finally:
        unregister_fields_run(run_id)


def start_fields_conversys_job(*, tenant_slug: str | None, cliente_id: int, run_id: str | None = None) -> str:
    env = get_settings()
    if not conversys_postgres_configured(env):
        raise ValueError("CONVERSYS_POSTGRES_DB não configurado.")
    rid = run_id or str(uuid.uuid4())
    register_fields_run(rid)

    def _worker() -> None:
        close_old_connections()
        try:
            asyncio.run(
                _run_fields_sync_async(env, tenant_slug=tenant_slug, cliente_id=cliente_id, run_id=rid),
            )
        finally:
            close_old_connections()

    threading.Thread(target=_worker, name=f"fields-conversys-{rid[:8]}", daemon=True).start()
    return rid


def get_run_status(run_id: str) -> dict[str, Any] | None:
    return cache.get(progress_cache_key(run_id))


def collect_fields_panel_snapshot(env: ServiceEnv, cliente_id: int) -> dict[str, Any]:
    base = read_fields_dashboard_snapshot(env, cliente_id)
    base["api_base"] = (env.ploomes_fields_api_url or env.ploomes_contacts_api_url or env.ploomes_api_url).rstrip("/")
    base["api_path"] = "Fields"
    base["postgres_configured"] = conversys_postgres_configured(env)
    base["active_runs"] = get_active_fields_run_snapshots()
    return base
