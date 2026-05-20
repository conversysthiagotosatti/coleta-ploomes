"""Painel HTML e API JSON para negócios Ploomes com Fim na janela (histórico clientes, regra Conversys)."""

from __future__ import annotations

import copy
from typing import Any

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.generic import TemplateView
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ploomes.historico_contrato_vencimento import collect_snapshot, run_notificacoes
from apps.ploomes.views import SyncApiPermission


def _strip_telegram_ids(snap: dict[str, Any]) -> dict[str, Any]:
    """Remove ``telegram_chat_id`` da resposta exposta ao navegador."""
    data = copy.deepcopy(snap)
    for block in data.get("clientes") or []:
        for u in block.get("destinatarios_resolvidos") or []:
            had = bool((u.get("telegram_chat_id") or "").strip())
            u.pop("telegram_chat_id", None)
            u["telegram_configurado"] = had
    return data


@method_decorator(ensure_csrf_cookie, name="dispatch")
class ContratoVencimentoDashboardView(TemplateView):
    template_name = "ploomes/contrato_vencimento.html"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        req = self.request
        ctx["dashboard_origin"] = req.build_absolute_uri("/").rstrip("/")
        ctx["sync_api_key_configured"] = bool(settings.PLOOMES_SERVICE_ENV.sync_api_key)
        return ctx


class ContratoVencimentoSnapshotView(APIView):
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        snap = collect_snapshot(settings.PLOOMES_SERVICE_ENV)
        return Response(_strip_telegram_ids(snap))


@method_decorator(csrf_exempt, name="dispatch")
class ContratoVencimentoRunView(APIView):
    permission_classes = [SyncApiPermission]

    def post(self, request: Request) -> Response:
        result = run_notificacoes(settings.PLOOMES_SERVICE_ENV)
        return Response(_strip_telegram_ids(result))
