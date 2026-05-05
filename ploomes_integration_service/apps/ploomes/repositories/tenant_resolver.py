"""Multi-tenant: resolve credenciais por slug ou cria tenant default a partir do .env."""

from __future__ import annotations

import logging

from django.db import IntegrityError

from apps.ploomes.models import Tenant
from core.config.env import get_settings

log = logging.getLogger("ploomes.tenant")


class TenantResolutionError(LookupError):
    pass


def resolve_tenant(slug: str | None) -> Tenant:
    env = get_settings()
    slug_final = (slug or env.default_tenant_slug).strip()
    tenant = Tenant.objects.filter(slug=slug_final, is_active=True).first()
    if tenant is not None:
        return tenant
    if slug_final == env.default_tenant_slug and env.ploomes_api_key:
        try:
            tenant = Tenant.objects.create(
                slug=slug_final,
                name="default",
                ploomes_user_key=env.ploomes_api_key,
                api_base_url=env.ploomes_api_url,
                is_active=True,
            )
            log.info(
                "tenant_auto_created",
                extra={"extra_fields": {"slug": slug_final}},
            )
            return tenant
        except IntegrityError:
            return Tenant.objects.get(slug=slug_final, is_active=True)
    raise TenantResolutionError(f"Tenant não encontrado ou inativo: {slug_final}")
