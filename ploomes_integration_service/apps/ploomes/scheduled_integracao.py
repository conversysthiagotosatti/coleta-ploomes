"""
Integração completa Ploomes → Conversys (deals, Quotes, Quotes@Products), para agendamento.

Gravação: ``INSERT … ON CONFLICT DO UPDATE`` nas tabelas Postgres (inclusão + atualização quando já existe).
"""

from __future__ import annotations

import logging
from typing import Any

from asgiref.sync import sync_to_async

from core.config.env import get_settings

from apps.ploomes.conversys_postgres_deals import conversys_postgres_configured
from apps.ploomes.models import Tenant
from apps.ploomes.primeira_integracao_job import push_batch_to_conversys
from apps.ploomes.repositories.tenant_resolver import TenantResolutionError, resolve_tenant
from apps.ploomes.services.ploomes_service import primeira_integracao

log = logging.getLogger("ploomes.scheduled_integracao")


def _default_batch_size() -> int:
    return max(1, min(500, get_settings().page_size))


async def run_integracao_conversys_full_for_tenant(
    tenant_slug: str | None,
    *,
    batch_size: int | None = None,
) -> dict[str, Any]:
    """
    Uma passagem completa: deals → quotes → quotes_products, gravando no Conversys (HTTP deals e/ou Postgres).
    """
    env = get_settings()
    cfg = env
    ingest_url = (cfg.conversys_deals_ingest_url or "").strip()
    ingest_token = (cfg.conversys_deals_ingest_token or "").strip()
    effective_id = cfg.conversys_deals_cliente_id
    http_push = bool(ingest_url and ingest_token)
    pg_push = conversys_postgres_configured(cfg)
    if not (http_push or pg_push):
        return {
            "ok": False,
            "error": "Conversys não configurado: defina CONVERSYS_POSTGRES_DB ou URL/token de ingestão de deals.",
        }
    if effective_id is None:
        return {
            "ok": False,
            "error": "Falta CONVERSYS_DEALS_CLIENTE_ID (cliente no Postgres do Conversys).",
        }

    bs = batch_size if batch_size is not None else _default_batch_size()

    try:
        tenant = await sync_to_async(resolve_tenant)(tenant_slug)
    except TenantResolutionError as exc:
        return {"ok": False, "error": str(exc), "tenant_slug": tenant_slug or ""}

    batches = 0
    total_deals = 0
    total_quotes = 0
    total_quote_products = 0
    conversys_saved_total = 0

    async for batch in primeira_integracao(
        tenant,
        scope="full",
        batch_size=bs,
    ):
        batches += 1
        n = len(batch.rows)
        if batch.phase == "deals":
            total_deals += n
        elif batch.phase == "quotes":
            total_quotes += n
        else:
            total_quote_products += n
        saved = await push_batch_to_conversys(batch.phase, effective_id, batch.rows)
        conversys_saved_total += saved

    log.info(
        "scheduled_integracao_conversys_ok",
        extra={
            "extra_fields": {
                "tenant": tenant.slug,
                "batches": batches,
                "total_deals": total_deals,
                "total_quotes": total_quotes,
                "total_quote_products": total_quote_products,
                "conversys_saved_total": conversys_saved_total,
            }
        },
    )
    return {
        "ok": True,
        "tenant": tenant.slug,
        "batches": batches,
        "total_deals": total_deals,
        "total_quotes": total_quotes,
        "total_quote_products": total_quote_products,
        "conversys_saved_total": conversys_saved_total,
        "postgres": pg_push,
        "http_deals": http_push,
    }


async def run_integracao_conversys_full_all_active_tenants(*, batch_size: int | None = None) -> dict[str, Any]:
    """Executa :func:`run_integracao_conversys_full_for_tenant` para cada tenant ativo (sequencial)."""
    slugs: list[str] = await sync_to_async(
        lambda: list(Tenant.objects.filter(is_active=True).order_by("slug").values_list("slug", flat=True)),
    )()
    env = get_settings()
    if not slugs:
        slugs = [env.default_tenant_slug]

    results: list[dict[str, Any]] = []
    bs = batch_size if batch_size is not None else _default_batch_size()
    for slug in slugs:
        results.append(await run_integracao_conversys_full_for_tenant(slug, batch_size=bs))

    ok = all(r.get("ok") for r in results)
    return {"ok": ok, "tenants": len(slugs), "results": results}
