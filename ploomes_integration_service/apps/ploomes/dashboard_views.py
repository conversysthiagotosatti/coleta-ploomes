"""Painel HTML de acompanhamento da integração."""

from __future__ import annotations

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.generic import TemplateView
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ploomes.models import SyncRun


@method_decorator(ensure_csrf_cookie, name="dispatch")
class IntegrationDashboardView(TemplateView):
    template_name = "ploomes/dashboard.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["default_tenant_slug"] = settings.PLOOMES_SERVICE_ENV.default_tenant_slug
        ctx["sync_api_key_configured"] = bool(settings.PLOOMES_SERVICE_ENV.sync_api_key)
        req = self.request
        ctx["dashboard_origin"] = req.build_absolute_uri("/").rstrip("/")
        return ctx


class SyncRunsJsonView(APIView):
    """Lista corridas recentes para atualização do painel (somente leitura)."""

    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        try:
            limit = int(request.query_params.get("limit", 50))
        except ValueError:
            limit = 50
        limit = max(1, min(limit, 200))
        qs = SyncRun.objects.select_related("tenant").order_by("-created_at")[:limit]
        data = [_serialize_run(r) for r in qs]
        return Response({"runs": data, "count": len(data)})


def _serialize_run(run: SyncRun) -> dict:
    return {
        "id": run.id,
        "tenant": run.tenant.slug,
        "resource": run.resource,
        "status": run.status,
        "idempotency_key": run.idempotency_key,
        "stats": run.stats,
        "error_message": (run.error_message[:800] + "…") if len(run.error_message) > 800 else run.error_message,
        "created_at": run.created_at.isoformat(),
        "updated_at": run.updated_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }
