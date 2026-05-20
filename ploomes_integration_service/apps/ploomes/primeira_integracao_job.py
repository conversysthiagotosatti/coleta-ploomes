"""Execução em thread da primeira integração com progresso em cache (polling no painel)."""

from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime, timezone
from typing import Any

from asgiref.sync import sync_to_async
from django.core.cache import cache
from django.db import close_old_connections

import httpx

from core.config.env import get_settings

from apps.ploomes.conversys_postgres_deals import (
    conversys_postgres_configured,
    persist_deals_batch_sync_pg,
)
from apps.ploomes.conversys_postgres_quotes import (
    persist_quote_products_batch_sync_pg,
    persist_quotes_batch_sync_pg,
)
from apps.ploomes.conversys_pg_row_utils import dedupe_rows_by_ploomes_id
from apps.ploomes.repositories.tenant_resolver import TenantResolutionError, resolve_tenant
from apps.ploomes.services.ploomes_service import (
    normalize_primeira_integracao_scope,
    primeira_integracao,
)

log = logging.getLogger("ploomes.primeira_integracao")

CACHE_PREFIX = "primeira_integracao"

_PHASE_PT = {
    "deals": "deals",
    "quotes": "propostas (Quotes)",
    "quotes_products": "produtos de proposta (Quotes@Products)",
}


def _empty_progress_state() -> dict[str, Any]:
    return {
        "phase": "",
        "total_deals": 0,
        "total_quotes": 0,
        "total_quote_products": 0,
        "conversys_saved_deals": 0,
        "conversys_saved_quotes": 0,
        "conversys_saved_quote_products": 0,
        "conversys_saved_total": 0,
    }


def progress_cache_key(run_id: str) -> str:
    return f"{CACHE_PREFIX}:{run_id}"


ACTIVE_RUN_IDS_KEY = f"{CACHE_PREFIX}:active_run_ids"


def register_primeira_run(run_id: str) -> None:
    """Inclui ``run_id`` na lista exibida no painel como integração em andamento."""
    ids = list(cache.get(ACTIVE_RUN_IDS_KEY) or [])
    if run_id not in ids:
        ids.append(run_id)
    cache.set(ACTIVE_RUN_IDS_KEY, ids[:200], timeout=7200)


def unregister_primeira_run(run_id: str) -> None:
    ids = list(cache.get(ACTIVE_RUN_IDS_KEY) or [])
    ids = [x for x in ids if x != run_id]
    cache.set(ACTIVE_RUN_IDS_KEY, ids, timeout=7200)


def get_active_primeira_integration_snapshots() -> list[dict[str, Any]]:
    """Estados atuais das primeiras integrações não finalizadas (para o painel)."""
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


def _default_primeira_batch_size() -> int:
    return max(1, min(get_settings().page_size, 500))


def start_primeira_integracao_job(
    *,
    tenant_slug: str | None,
    run_id: str,
    odata_filter: str | None = None,
    batch_size: int | None = None,
    conversys_cliente_id: int | None = None,
    require_conversys_push: bool = False,
    scope: str = "full",
) -> None:
    effective_bs = batch_size if batch_size is not None else _default_primeira_batch_size()

    def worker() -> None:
        try:
            close_old_connections()
            try:
                asyncio.run(
                    _run_primeira_integracao(
                        tenant_slug=tenant_slug,
                        run_id=run_id,
                        odata_filter=odata_filter,
                        batch_size=effective_bs,
                        conversys_cliente_id=conversys_cliente_id,
                        require_conversys_push=require_conversys_push,
                        scope=scope,
                    ),
                )
            finally:
                unregister_primeira_run(run_id)
        finally:
            close_old_connections()

    thread = threading.Thread(
        target=worker,
        daemon=True,
        name=f"primeira_integracao_{run_id[:8]}",
    )
    thread.start()


async def push_batch_to_conversys(
    phase: str,
    cliente_id: int,
    items: list[dict[str, Any]],
) -> int:
    s = get_settings()
    if phase == "deals":
        if conversys_postgres_configured(s):
            return await asyncio.to_thread(persist_deals_batch_sync_pg, s, cliente_id, items)
        url = (s.conversys_deals_ingest_url or "").strip()
        token = (s.conversys_deals_ingest_token or "").strip()
        if not url or not token:
            return 0
        payload_items = dedupe_rows_by_ploomes_id(items)
        async with httpx.AsyncClient(timeout=120.0) as client:
            r = await client.post(
                url,
                json={"cliente_id": cliente_id, "items": payload_items},
                headers={"X-Ploomes-Ingest-Token": token},
            )
            r.raise_for_status()
            try:
                data = r.json()
                if isinstance(data, dict) and "saved" in data:
                    return int(data["saved"])
            except (ValueError, TypeError, KeyError):
                pass
        return len(payload_items)
    if phase == "quotes":
        if conversys_postgres_configured(s):
            return await asyncio.to_thread(persist_quotes_batch_sync_pg, s, cliente_id, items)
        return 0
    if phase == "quotes_products":
        if conversys_postgres_configured(s):
            return await asyncio.to_thread(persist_quote_products_batch_sync_pg, s, cliente_id, items)
        return 0
    return 0


def _running_message(scope_norm: str) -> str:
    if scope_norm == "full":
        return "Iniciando deals, propostas e produtos (50 por página, mais antigos primeiro)…"
    if scope_norm == "deals":
        return "Iniciando apenas deals (50 por página)…"
    if scope_norm == "quotes":
        return "Iniciando apenas Quotes / propostas (50 por página)…"
    return "Iniciando apenas Quotes@Products (50 por página)…"


def _success_summary(
    scope_norm: str,
    batches: int,
    total_deals: int,
    total_quotes: int,
    total_quote_products: int,
    tail: str,
) -> str:
    if scope_norm == "quotes":
        base = f"Concluído: {batches} lote(s); {total_quotes} proposta(s) obtida(s)."
    elif scope_norm == "quotes_products":
        base = f"Concluído: {batches} lote(s); {total_quote_products} produto(s) de proposta obtido(s)."
    elif scope_norm == "deals":
        base = f"Concluído: {batches} lote(s); {total_deals} deal(s) obtido(s)."
    else:
        base = (
            f"Concluído: {batches} lote(s); obtidos {total_deals} deals, "
            f"{total_quotes} propostas, {total_quote_products} produtos de proposta."
        )
    return base + tail


def _conversys_tail(
    scope_norm: str,
    push_to_conversys: bool,
    pg_push: bool,
    conversys_saved_deals: int,
    conversys_saved_quotes: int,
    conversys_saved_quote_products: int,
    conversys_saved_total: int,
) -> str:
    if not push_to_conversys:
        return ""
    if pg_push:
        if scope_norm == "quotes":
            return f" Gravadas no Conversys (UPSERT): {conversys_saved_quotes} proposta(s)."
        if scope_norm == "quotes_products":
            return (
                f" Gravados no Conversys (UPSERT): {conversys_saved_quote_products} produto(s) de proposta."
            )
        if scope_norm == "deals":
            return f" Gravados no Conversys (UPSERT): {conversys_saved_deals} deal(s)."
        return (
            f" Gravados no Conversys (UPSERT): {conversys_saved_deals} deals, "
            f"{conversys_saved_quotes} propostas, "
            f"{conversys_saved_quote_products} produtos de proposta "
            f"(total de linhas gravadas: {conversys_saved_total})."
        )
    if scope_norm in ("quotes", "quotes_products"):
        return ""
    if scope_norm == "deals":
        return f" Ingestão HTTP gravou {conversys_saved_deals} deal(s)."
    return (
        f" Ingestão HTTP gravou {conversys_saved_deals} deal(s). "
        "Propostas e produtos de proposta só são gravados com CONVERSYS_POSTGRES_*."
    )


async def _run_primeira_integracao(
    *,
    tenant_slug: str | None,
    run_id: str,
    odata_filter: str | None,
    batch_size: int,
    conversys_cliente_id: int | None,
    require_conversys_push: bool,
    scope: str,
) -> None:
    key = progress_cache_key(run_id)
    started_iso = datetime.now(timezone.utc).isoformat()
    try:
        scope_norm = normalize_primeira_integracao_scope(scope)
    except ValueError as exc:
        cache.set(
            progress_cache_key(run_id),
            {
                "status": "failed",
                "run_id": run_id,
                "started_at": started_iso,
                "batches": 0,
                **_empty_progress_state(),
                "tenant_slug": tenant_slug or "",
                "scope": str(scope),
                "message": str(exc),
                "error": str(exc),
            },
            timeout=7200,
        )
        return

    def _save_state(payload: dict[str, Any]) -> None:
        cache.set(
            key,
            {**payload, "run_id": run_id, "started_at": started_iso, "scope": scope_norm},
            timeout=7200,
        )

    try:
        tenant = await sync_to_async(resolve_tenant)(tenant_slug)
    except TenantResolutionError as exc:
        log.warning("primeira_integracao_tenant_error", extra={"extra_fields": {"error": str(exc)}})
        _save_state(
            {
                "status": "failed",
                "batches": 0,
                **_empty_progress_state(),
                "tenant_slug": tenant_slug or "",
                "message": str(exc),
                "error": str(exc),
            },
        )
        return

    push_to_conversys = False
    effective_conversys_id: int | None = None

    cfg = get_settings()
    ingest_url = (cfg.conversys_deals_ingest_url or "").strip()
    ingest_token = (cfg.conversys_deals_ingest_token or "").strip()
    effective_conversys_id = conversys_cliente_id if conversys_cliente_id is not None else cfg.conversys_deals_cliente_id
    http_push = bool(ingest_url and ingest_token)
    pg_push = conversys_postgres_configured(cfg)
    push_to_conversys = pg_push or http_push
    if require_conversys_push:
        if scope_norm in ("quotes", "quotes_products"):
            if not pg_push:
                msg = (
                    "Gravação de propostas ou produtos de proposta exige CONVERSYS_POSTGRES_DB "
                    "(PostgreSQL direto no Conversys); ingestão HTTP não cobre esses recursos."
                )
                log.warning("primeira_integracao_conversys_config", extra={"extra_fields": {"error": msg}})
                _save_state(
                    {
                        "status": "failed",
                        "batches": 0,
                        **_empty_progress_state(),
                        "tenant_slug": tenant.slug,
                        "message": msg,
                        "error": msg,
                    },
                )
                return
        elif not push_to_conversys:
            msg = (
                "Gravação no Conversys exige CONVERSYS_POSTGRES_DB (gravação direta no PostgreSQL) "
                "ou CONVERSYS_DEALS_INGEST_URL e CONVERSYS_DEALS_INGEST_TOKEN no .env deste microserviço."
            )
            log.warning("primeira_integracao_conversys_config", extra={"extra_fields": {"error": msg}})
            _save_state(
                {
                    "status": "failed",
                    "batches": 0,
                    **_empty_progress_state(),
                    "tenant_slug": tenant.slug,
                    "message": msg,
                    "error": msg,
                },
            )
            return
    if push_to_conversys and effective_conversys_id is None:
        msg = (
            "Gravação no Conversys configurada, mas falta o ID do cliente "
            "(campo no painel ou CONVERSYS_DEALS_CLIENTE_ID)."
        )
        log.warning("primeira_integracao_conversys_config", extra={"extra_fields": {"error": msg}})
        _save_state(
            {
                "status": "failed",
                "batches": 0,
                **_empty_progress_state(),
                "tenant_slug": tenant.slug,
                "message": msg,
                "error": msg,
            },
        )
        return

    batches = 0
    total_deals = 0
    total_quotes = 0
    total_quote_products = 0
    conversys_saved_deals = 0
    conversys_saved_quotes = 0
    conversys_saved_quote_products = 0
    conversys_saved_total = 0
    first_phase = {"full": "deals", "deals": "deals", "quotes": "quotes", "quotes_products": "quotes_products"}[
        scope_norm
    ]
    _save_state(
        {
            "status": "running",
            "batches": 0,
            "tenant_slug": tenant.slug,
            "phase": first_phase,
            "message": _running_message(scope_norm),
            "last_batch_size": 0,
            "conversys_push": push_to_conversys,
            "conversys_cliente_id": effective_conversys_id,
            **_empty_progress_state(),
        },
    )

    try:
        async for batch in primeira_integracao(
            tenant,
            scope=scope_norm,
            batch_size=batch_size,
            odata_filter=odata_filter,
        ):
            batches += 1
            n = len(batch.rows)
            if batch.phase == "deals":
                total_deals += n
            elif batch.phase == "quotes":
                total_quotes += n
            else:
                total_quote_products += n
            conv_saved_batch = 0
            if push_to_conversys and effective_conversys_id is not None:
                conv_saved_batch = await push_batch_to_conversys(
                    batch.phase,
                    effective_conversys_id,
                    batch.rows,
                )
                conversys_saved_total += conv_saved_batch
                if batch.phase == "deals":
                    conversys_saved_deals += conv_saved_batch
                elif batch.phase == "quotes":
                    conversys_saved_quotes += conv_saved_batch
                else:
                    conversys_saved_quote_products += conv_saved_batch
            suffix = ""
            if push_to_conversys:
                via = "PostgreSQL" if pg_push else "HTTP"
                suffix = f" · Conversys ({via}) gravou {conv_saved_batch} neste lote"
            phase_pt = _PHASE_PT.get(batch.phase, batch.phase)
            if scope_norm == "quotes":
                prog = (
                    f"Lote {batches} ({phase_pt}): +{n} · total propostas {total_quotes}{suffix}"
                )
            elif scope_norm == "quotes_products":
                prog = (
                    f"Lote {batches} ({phase_pt}): +{n} · "
                    f"total produtos de proposta {total_quote_products}{suffix}"
                )
            elif scope_norm == "deals":
                prog = f"Lote {batches} ({phase_pt}): +{n} · total deals {total_deals}{suffix}"
            else:
                prog = (
                    f"Lote {batches} ({phase_pt}): +{n} · "
                    f"totais: {total_deals} deals, {total_quotes} propostas, "
                    f"{total_quote_products} produtos{suffix}"
                )
            _save_state(
                {
                    "status": "running",
                    "batches": batches,
                    "tenant_slug": tenant.slug,
                    "phase": batch.phase,
                    "total_deals": total_deals,
                    "total_quotes": total_quotes,
                    "total_quote_products": total_quote_products,
                    "last_batch_size": n,
                    "message": prog,
                    "conversys_push": push_to_conversys,
                    "conversys_cliente_id": effective_conversys_id,
                    "conversys_saved_deals": conversys_saved_deals,
                    "conversys_saved_quotes": conversys_saved_quotes,
                    "conversys_saved_quote_products": conversys_saved_quote_products,
                    "conversys_saved_total": conversys_saved_total,
                },
            )

        finished = datetime.now(timezone.utc).isoformat()
        tail = _conversys_tail(
            scope_norm,
            push_to_conversys,
            pg_push,
            conversys_saved_deals,
            conversys_saved_quotes,
            conversys_saved_quote_products,
            conversys_saved_total,
        )
        summary = _success_summary(
            scope_norm,
            batches,
            total_deals,
            total_quotes,
            total_quote_products,
            tail,
        )
        _save_state(
            {
                "status": "success",
                "batches": batches,
                "tenant_slug": tenant.slug,
                "phase": "",
                "total_deals": total_deals,
                "total_quotes": total_quotes,
                "total_quote_products": total_quote_products,
                "last_batch_size": 0,
                "finished_at": finished,
                "message": summary,
                "conversys_push": push_to_conversys,
                "conversys_cliente_id": effective_conversys_id,
                "conversys_saved_deals": conversys_saved_deals,
                "conversys_saved_quotes": conversys_saved_quotes,
                "conversys_saved_quote_products": conversys_saved_quote_products,
                "conversys_saved_total": conversys_saved_total,
            },
        )
        log.info(
            "primeira_integracao_done",
            extra={
                "extra_fields": {
                    "tenant": tenant.slug,
                    "scope": scope_norm,
                    "batches": batches,
                    "total_deals": total_deals,
                    "total_quotes": total_quotes,
                    "total_quote_products": total_quote_products,
                }
            },
        )
    except Exception as exc:
        log.exception("primeira_integracao_failed")
        finished = datetime.now(timezone.utc).isoformat()
        _save_state(
            {
                "status": "failed",
                "batches": batches,
                "tenant_slug": tenant.slug,
                "phase": "",
                "total_deals": total_deals,
                "total_quotes": total_quotes,
                "total_quote_products": total_quote_products,
                "last_batch_size": 0,
                "finished_at": finished,
                "message": str(exc),
                "error": str(exc),
                "conversys_push": push_to_conversys,
                "conversys_cliente_id": effective_conversys_id,
                "conversys_saved_deals": conversys_saved_deals,
                "conversys_saved_quotes": conversys_saved_quotes,
                "conversys_saved_quote_products": conversys_saved_quote_products,
                "conversys_saved_total": conversys_saved_total,
            },
        )
