"""Painel HTML e API para sincronizar contatos Ploomes → Conversys."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.generic import TemplateView
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ploomes.contacts_conversys_job import (
    collect_contacts_panel_snapshot,
    get_run_status,
    start_contacts_conversys_job,
)
from apps.ploomes.views import SyncApiPermission
from core.config.env import get_settings


def _cliente_id_from_request(request: Request) -> int | None:
    data = request.data if isinstance(request.data, dict) else {}
    raw = request.query_params.get("cliente_id") or data.get("cliente_id") or data.get("conversys_cliente_id")
    if raw is None or str(raw).strip() == "":
        env = get_settings()
        return env.conversys_deals_cliente_id
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


@method_decorator(ensure_csrf_cookie, name="dispatch")
class ContactsConversysDashboardView(TemplateView):
    template_name = "ploomes/contacts_conversys.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        env = get_settings()
        req = self.request
        ctx["dashboard_origin"] = req.build_absolute_uri("/").rstrip("/")
        ctx["sync_api_key_configured"] = bool(settings.PLOOMES_SERVICE_ENV.sync_api_key)
        ctx["default_cliente_id"] = env.conversys_deals_cliente_id
        ctx["contacts_api_base"] = (env.ploomes_contacts_api_url or env.ploomes_api_url).rstrip("/")
        return ctx


class ContactsConversysSnapshotView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        cid = _cliente_id_from_request(request)
        if cid is None:
            return Response(
                {
                    "ok": False,
                    "error": "Informe cliente_id na query ou defina CONVERSYS_DEALS_CLIENTE_ID no .env.",
                },
                status=400,
            )
        snap = collect_contacts_panel_snapshot(get_settings(), cid)
        return Response(snap)


@method_decorator(csrf_exempt, name="dispatch")
class ContactsConversysRunView(APIView):
    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        cid = _cliente_id_from_request(request)
        if cid is None:
            return Response(
                {
                    "ok": False,
                    "error": "Informe conversys_cliente_id no corpo ou CONVERSYS_DEALS_CLIENTE_ID no .env.",
                },
                status=400,
            )
        data = request.data if isinstance(request.data, dict) else {}
        tenant_slug = (
            request.headers.get("X-Tenant-Slug")
            or data.get("tenant_slug")
            or get_settings().default_tenant_slug
        )
        try:
            run_id = start_contacts_conversys_job(tenant_slug=tenant_slug, cliente_id=cid)
        except ValueError as exc:
            return Response({"ok": False, "error": str(exc)}, status=400)
        return Response(
            {
                "ok": True,
                "run_id": run_id,
                "status_url": f"/api/contacts-conversys/status/?run_id={run_id}",
                "cliente_id": cid,
            },
            status=202,
        )


class ContactsConversysStatusView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        run_id = (request.query_params.get("run_id") or "").strip()
        if not run_id:
            return Response({"detail": "run_id obrigatório."}, status=400)
        st: dict[str, Any] | None = get_run_status(run_id)
        if st is None:
            return Response({"detail": "Execução não encontrada ou expirada."}, status=404)
        cid = st.get("cliente_id")
        panel: dict[str, Any] = {}
        if cid is not None and st.get("status") in ("success", "failed"):
            panel = collect_contacts_panel_snapshot(get_settings(), int(cid))
        return Response({"run": st, "panel": panel})
