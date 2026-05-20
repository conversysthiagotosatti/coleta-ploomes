"""Endpoints REST finos — delegam aos tasks assíncronos via async_to_sync."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from asgiref.sync import async_to_sync
from django.conf import settings
from django.core.cache import cache
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ploomes.conversys_postgres_deals import conversys_postgres_configured
from apps.ploomes.models import SyncRun
from apps.ploomes.primeira_integracao_job import (
    get_active_primeira_integration_snapshots,
    progress_cache_key,
    register_primeira_run,
    start_primeira_integracao_job,
)
from apps.ploomes.services.ploomes_service import normalize_primeira_integracao_scope
from apps.ploomes.tasks.sync_tasks import sync_contacts, sync_deals, sync_full
from core.config.env import get_settings


def _truthy_body_flag(data: dict[str, Any], *keys: str) -> bool:
    for k in keys:
        v = data.get(k)
        if v is True:
            return True
        if isinstance(v, str) and v.strip().lower() in ("1", "true", "yes", "on"):
            return True
    return False


class SyncApiPermission(BasePermission):
    """Se SYNC_API_KEY estiver vazio, permite tudo (somente desenvolvimento)."""

    def has_permission(self, request: Request, view) -> bool:
        expected = settings.PLOOMES_SERVICE_ENV.sync_api_key
        if not expected:
            return True
        got = request.headers.get("X-API-Key", "")
        import hmac

        return hmac.compare_digest(got, expected)


def _tenant_slug(request: Request) -> str | None:
    data = request.data if isinstance(request.data, dict) else {}
    return request.headers.get("X-Tenant-Slug") or data.get("tenant_slug")


def _payload_filters(request: Request) -> tuple[str | None, dict[str, Any] | None, str | None]:
    data = request.data if isinstance(request.data, dict) else {}
    odata_filter = request.query_params.get("$filter") or data.get("$filter") or data.get("odata_filter")
    idem = request.headers.get("Idempotency-Key") or data.get("idempotency_key")
    extra = data.get("extra_odata_params")
    if extra is not None and not isinstance(extra, dict):
        extra = None
    return odata_filter, extra, idem


def _http_status_for_result(result: dict[str, Any]) -> int:
    if result.get("ok"):
        return 200
    if result.get("http_status_hint") == 409:
        return 409
    err = (result.get("error") or "").lower()
    if "tenant" in err and "encontrado" in err:
        return 404
    if result.get("status_code"):
        return 502
    return 400


@method_decorator(csrf_exempt, name="dispatch")
class SyncDealsView(APIView):
    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        odata_filter, extra, idem = _payload_filters(request)
        tenant = _tenant_slug(request)
        result = async_to_sync(sync_deals)(
            tenant,
            idempotency_key=idem,
            odata_filter=odata_filter,
            extra_params=extra,
        )
        return Response(result, status=_http_status_for_result(result))


@method_decorator(csrf_exempt, name="dispatch")
class SyncContactsView(APIView):
    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        odata_filter, extra, idem = _payload_filters(request)
        tenant = _tenant_slug(request)
        result = async_to_sync(sync_contacts)(
            tenant,
            idempotency_key=idem,
            odata_filter=odata_filter,
            extra_params=extra,
        )
        return Response(result, status=_http_status_for_result(result))


@method_decorator(csrf_exempt, name="dispatch")
class SyncFullView(APIView):
    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        data = request.data if isinstance(request.data, dict) else {}
        odata_filter = request.query_params.get("$filter") or data.get("$filter") or data.get("odata_filter")
        base_key = request.headers.get("Idempotency-Key") or data.get("idempotency_key")
        tenant = _tenant_slug(request)
        result = async_to_sync(sync_full)(
            tenant,
            base_idempotency_key=base_key,
            odata_filter=odata_filter,
        )
        status = 200 if result.get("ok") else 502
        if not result.get("ok"):
            inner = result.get("results") or {}
            if any(isinstance(v, dict) and v.get("http_status_hint") == 409 for v in inner.values()):
                status = 409
            if any(
                isinstance(v, dict)
                and "tenant" in (v.get("error") or "").lower()
                and "encontrado" in (v.get("error") or "").lower()
                for v in inner.values()
            ):
                status = 404
        return Response(result, status=status)


@method_decorator(csrf_exempt, name="dispatch")
class PrimeiraIntegracaoStartView(APIView):
    """Dispara primeira carga em background (escopo ``full``, só deals, só quotes ou só quotes_products)."""

    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        tenant_slug = _tenant_slug(request)
        data = request.data if isinstance(request.data, dict) else {}
        try:
            scope_norm = normalize_primeira_integracao_scope(data.get("scope", "full"))
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=400)
        odata_filter = request.query_params.get("$filter") or data.get("$filter") or data.get("odata_filter")
        default_bs = max(1, min(get_settings().page_size, 500))
        raw_bs = data.get("batch_size", default_bs)
        try:
            batch_size = int(raw_bs)
            batch_size = max(1, min(batch_size, 500))
        except (TypeError, ValueError):
            batch_size = default_bs

        conversys_cliente_id = None
        raw_cc = data.get("conversys_cliente_id")
        if raw_cc is not None and str(raw_cc).strip() != "":
            try:
                conversys_cliente_id = int(raw_cc)
            except (TypeError, ValueError):
                return Response({"detail": "conversys_cliente_id inválido."}, status=400)

        require_push = _truthy_body_flag(data, "require_conversys_push", "gravar_conversys")
        if require_push:
            env = get_settings()
            http_ok = bool(
                (env.conversys_deals_ingest_url or "").strip() and (env.conversys_deals_ingest_token or "").strip(),
            )
            pg_ok = conversys_postgres_configured(env)
            cid = conversys_cliente_id if conversys_cliente_id is not None else env.conversys_deals_cliente_id
            if scope_norm in ("quotes", "quotes_products"):
                if not pg_ok:
                    return Response(
                        {
                            "detail": "Gravação de propostas ou produtos exige CONVERSYS_POSTGRES_DB "
                            "(PostgreSQL direto); ingestão HTTP não cobre esses recursos.",
                        },
                        status=400,
                    )
            elif not http_ok and not pg_ok:
                return Response(
                    {
                        "detail": "Gravação no Conversys exige CONVERSYS_POSTGRES_DB (PostgreSQL direto) "
                        "ou CONVERSYS_DEALS_INGEST_URL e CONVERSYS_DEALS_INGEST_TOKEN no .env deste serviço.",
                    },
                    status=400,
                )
            if cid is None:
                return Response(
                    {
                        "detail": "Informe conversys_cliente_id no corpo do POST ou defina "
                        "CONVERSYS_DEALS_CLIENTE_ID no .env.",
                    },
                    status=400,
                )

        run_id = str(uuid.uuid4())
        key = progress_cache_key(run_id)
        cache.set(
            key,
            {
                "status": "queued",
                "run_id": run_id,
                "tenant_slug": tenant_slug or "",
                "scope": scope_norm,
                "batches": 0,
                "total_deals": 0,
                "message": "Na fila para iniciar…",
                "last_batch_size": 0,
            },
            timeout=7200,
        )
        start_primeira_integracao_job(
            tenant_slug=tenant_slug,
            run_id=run_id,
            odata_filter=odata_filter,
            batch_size=batch_size,
            conversys_cliente_id=conversys_cliente_id,
            require_conversys_push=require_push,
            scope=scope_norm,
        )
        return Response(
            {
                "run_id": run_id,
                "status": "started",
                "scope": scope_norm,
                "poll_url": f"/api/integracao/primeira/status/?run_id={run_id}",
            },
            status=202,
        )


@method_decorator(csrf_exempt, name="dispatch")
class PrimeiraIntegracaoStatusView(APIView):
    permission_classes = [SyncApiPermission]

    def get(self, request: Request) -> Response:
        run_id = request.query_params.get("run_id")
        if not run_id or not str(run_id).strip():
            return Response({"detail": "Informe run_id na query string."}, status=400)
        state = cache.get(progress_cache_key(run_id.strip()))
        if state is None:
            return Response({"detail": "Execução não encontrada ou expirada (cache)."}, status=404)
        return Response(state)


def _serialize_sync_run_short(run: SyncRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "tenant": run.tenant.slug,
        "resource": run.resource,
        "status": run.status,
        "idempotency_key": run.idempotency_key,
        "created_at": run.created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
    }


@method_decorator(csrf_exempt, name="dispatch")
class IntegracaoActiveView(APIView):
    """Primeiras integrações em andamento + corridas de sync locais com status ``running``."""

    permission_classes = [SyncApiPermission]

    def get(self, request: Request) -> Response:
        primeira = get_active_primeira_integration_snapshots()
        sync_running = [
            _serialize_sync_run_short(r)
            for r in SyncRun.objects.filter(status=SyncRun.Status.RUNNING)
            .select_related("tenant")
            .order_by("-updated_at")[:50]
        ]
        return Response(
            {
                "primeira_integracao": primeira,
                "sync_em_execucao": sync_running,
                "atualizado_em": datetime.now(timezone.utc).isoformat(),
            },
        )
