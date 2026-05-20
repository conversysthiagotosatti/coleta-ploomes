"""Orquestração da integração: cliente async, transformação e payload padronizado."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from apps.ploomes.clients.ploomes_client import AsyncPloomesClient
from apps.ploomes.models import Tenant
from core.config.env import get_settings

log = logging.getLogger("ploomes.service")

PrimeiraIntegracaoPhase = Literal["deals", "quotes", "quotes_products"]
PrimeiraIntegracaoScope = Literal["full", "deals", "quotes", "quotes_products"]

_PHASE_PATHS: tuple[tuple[PrimeiraIntegracaoPhase, str], ...] = (
    ("deals", "Deals"),
    ("quotes", "Quotes"),
    ("quotes_products", "Quotes@Products"),
)
# ``Quotes@Products`` normalmente não expõe ``CreateDate`` no OData; ``$orderby`` inválido retorna HTTP 400.
_DEFAULT_ORDER_BY_FOR_PHASE: dict[PrimeiraIntegracaoPhase, str] = {
    "deals": "CreateDate asc, Id asc",
    "quotes": "CreateDate asc, Id asc",
    "quotes_products": "Id asc",
}

_SCOPE_PHASES: dict[str, tuple[PrimeiraIntegracaoPhase, ...]] = {
    "full": ("deals", "quotes", "quotes_products"),
    "deals": ("deals",),
    "quotes": ("quotes",),
    "quotes_products": ("quotes_products",),
}


def normalize_primeira_integracao_scope(raw: Any) -> PrimeiraIntegracaoScope:
    """Normaliza o parâmetro ``scope`` do POST (ex.: painel ou API)."""
    s = raw if raw is not None else "full"
    if not isinstance(s, str):
        s = str(s)
    key = s.strip().lower().replace("-", "_")
    aliases = {"all": "full", "quotesproducts": "quotes_products"}
    key = aliases.get(key, key)
    if key not in _SCOPE_PHASES:
        raise ValueError(
            "Parâmetro scope inválido; use full, deals, quotes ou quotes_products.",
        )
    return key  # type: ignore[return-value]


def phases_for_primeira_integracao_scope(scope: str) -> list[tuple[PrimeiraIntegracaoPhase, str]]:
    norm = normalize_primeira_integracao_scope(scope)
    want = frozenset(_SCOPE_PHASES[norm])
    return [(p, path) for p, path in _PHASE_PATHS if p in want]


@dataclass(frozen=True)
class PrimeiraIntegracaoBatch:
    """Um lote da primeira carga (deals, quotes ou produtos de quote)."""

    phase: PrimeiraIntegracaoPhase
    rows: list[dict[str, Any]]


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_client_for_tenant(tenant: Tenant) -> AsyncPloomesClient:
    env = get_settings()
    base = (tenant.api_base_url or "").strip() or env.ploomes_api_url
    return AsyncPloomesClient(
        tenant.ploomes_user_key,
        base_url=base,
        timeout_s=env.request_timeout,
        max_retries=env.retry_attempts,
        page_size=env.page_size,
        activities_path=env.ploomes_activities_path,
    )


def build_deals_client_for_tenant(tenant: Tenant) -> AsyncPloomesClient:
    """Cliente para ``/Deals`` (instância s06 por padrão, com ``$expand=OtherProperties``)."""
    env = get_settings()
    base = (
        (tenant.api_base_url or "").strip()
        or env.ploomes_deals_api_url
        or env.ploomes_contacts_api_url
        or env.ploomes_api_url
    )
    return AsyncPloomesClient(
        tenant.ploomes_user_key,
        base_url=base,
        timeout_s=env.request_timeout,
        max_retries=env.retry_attempts,
        page_size=env.page_size,
        activities_path=env.ploomes_activities_path,
    )


class PloomesIntegrationService:
    """Camada de aplicação — sem persistência de negócio além do que os tasks/repository coordenam."""

    def __init__(self, tenant: Tenant) -> None:
        self.tenant = tenant

    def _standard_body(self, resource: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "tenant": self.tenant.slug,
            "resource": resource,
            "synced_at": _iso_now(),
            "count": len(items),
            "items": items,
        }

    async def fetch_deals(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        client = build_deals_client_for_tenant(self.tenant)
        async with client:
            rows = await client.get_deals(odata_filter=odata_filter, extra_params=extra_params)
        return self._standard_body("deals", rows)

    async def fetch_contacts(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        client = build_client_for_tenant(self.tenant)
        async with client:
            rows = await client.get_contacts(odata_filter=odata_filter, extra_params=extra_params)
        return self._standard_body("contacts", rows)

    async def fetch_activities(
        self,
        *,
        odata_filter: str | None = None,
        extra_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        client = build_client_for_tenant(self.tenant)
        async with client:
            rows = await client.get_activities(odata_filter=odata_filter, extra_params=extra_params)
        body = self._standard_body("activities", rows)
        body["ploomes_path"] = get_settings().ploomes_activities_path
        return body


async def primeira_integracao(
    tenant: Tenant,
    *,
    scope: str = "full",
    batch_size: int = 50,
    orderby: str | None = None,
    odata_filter: str | None = None,
    extra_params: dict[str, Any] | None = None,
) -> AsyncIterator[PrimeiraIntegracaoBatch]:
    """
    Primeira carga paginada (50 por padrão). ``scope`` define quais recursos percorrer:
    ``full`` (deals + quotes + quotes@products), ou apenas ``deals``, ``quotes`` ou ``quotes_products``.

    O ``$orderby`` padrão é por fase (``CreateDate`` em deals/quotes; só ``Id`` em ``Quotes@Products``).
    Passe ``orderby`` para forçar o mesmo critério em todos os recursos do escopo.
    """
    scope_norm = normalize_primeira_integracao_scope(scope)
    phases = phases_for_primeira_integracao_scope(scope)
    for phase, path in phases:
        client = build_deals_client_for_tenant(tenant) if phase == "deals" else build_client_for_tenant(tenant)
        phase_orderby = orderby if orderby is not None else _DEFAULT_ORDER_BY_FOR_PHASE[phase]
        batch_index = 0
        async with client:
            async for rows in client.iter_resource_batches(
                path,
                batch_size=batch_size,
                orderby=phase_orderby,
                odata_filter=odata_filter,
                extra_params=extra_params,
            ):
                batch_index += 1
                log.info(
                    "primeira_integracao_batch",
                    extra={
                        "extra_fields": {
                            "tenant": tenant.slug,
                            "phase": phase,
                            "scope": scope_norm,
                            "batch_index": batch_index,
                            "batch_len": len(rows),
                            "orderby": phase_orderby,
                        }
                    },
                )
                yield PrimeiraIntegracaoBatch(phase=phase, rows=rows)
