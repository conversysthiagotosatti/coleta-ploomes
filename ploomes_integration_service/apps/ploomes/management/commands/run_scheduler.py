"""Loop asyncio para sincronização periódica (alternativa ao Celery Beat)."""

from __future__ import annotations

import asyncio
import logging
import os

from django.core.management.base import BaseCommand

from apps.ploomes.tasks.sync_tasks import sync_full, sync_scheduled_integracao_conversys
from core.config.env import get_settings

log = logging.getLogger("ploomes.scheduler")


class Command(BaseCommand):
    help = (
        "Loop periódico: modo ``sync_full`` (deals/contacts/activities no banco local) ou "
        "``integracao_conversys`` (carga completa Ploomes + gravação Conversys a cada hora por padrão)."
    )

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--mode",
            type=str,
            choices=("sync_full", "integracao_conversys"),
            default=os.environ.get("SCHEDULER_MODE", "sync_full"),
            help="sync_full: deals+contacts+activities locais. integracao_conversys: deals+quotes+qp no Conversys.",
        )
        parser.add_argument("--interval", type=int, default=None, help="Segundos entre execuções (sobrescreve env)")
        parser.add_argument("--tenant", type=str, default=None, help="Só este tenant (slug); vazio = todos no modo integracao")

    def handle(self, *args, **options):
        env = get_settings()
        mode = (options["mode"] or "sync_full").strip().lower()
        tenant_slug = options["tenant"]

        if mode == "integracao_conversys":
            interval = options["interval"] or int(
                os.environ.get("INTEGRACAO_CONVERSYS_INTERVAL_SECONDS", "3600"),
            )
            interval = max(60, interval)

            async def loop_integracao() -> None:
                while True:
                    log.info(
                        "scheduler_tick_integracao_conversys",
                        extra={"extra_fields": {"tenant": tenant_slug or "*", "interval_s": interval}},
                    )
                    await sync_scheduled_integracao_conversys(tenant_slug=tenant_slug)
                    await asyncio.sleep(interval)

            asyncio.run(loop_integracao())
            return

        interval = options["interval"] or env.scheduler_interval_seconds
        interval = max(30, interval)

        async def loop_sync() -> None:
            while True:
                log.info(
                    "scheduler_tick",
                    extra={"extra_fields": {"tenant": tenant_slug, "interval_s": interval}},
                )
                await sync_full(tenant_slug=tenant_slug)
                await asyncio.sleep(interval)

        asyncio.run(loop_sync())
