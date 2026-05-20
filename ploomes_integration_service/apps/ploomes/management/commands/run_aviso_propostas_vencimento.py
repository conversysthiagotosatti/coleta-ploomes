"""Executa a rotina de aviso de vencimento de propostas (histórico clientes + e-mail/Telegram)."""

from __future__ import annotations

import json
import logging

from django.core.management.base import BaseCommand

from apps.ploomes.historico_contrato_vencimento import run_notificacoes
from core.config.env import get_settings

log = logging.getLogger("ploomes.contrato_vencimento")


class Command(BaseCommand):
    help = (
        "Lê CONTRATO_TERMINO_AVISO_DIAS e e-mails de notificação (CONTRATO_TERMINO_NOTIFICAR_USER_EMAILS ou "
        "CONTRATO_TERMINO_NOTIFICAR_EMAILS) em parametro_parametrocliente, lista negócios com FinishDate na janela "
        "(mesma lógica que Propostas a vencer no Conversys) e envia notificações."
    )

    def handle(self, *args, **options):
        env = get_settings()
        result = run_notificacoes(env)
        self.stdout.write(json.dumps(result, indent=2, default=str))
        if not result.get("ok"):
            log.error("aviso_propostas_vencimento_failed", extra={"extra_fields": {"error": result.get("error")}})
