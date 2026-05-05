"""Persistência de corridas de sync com idempotência."""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.ploomes.models import SyncRun, Tenant


class SyncConflictError(RuntimeError):
    """Mesma chave idempotente já em execução."""


class SyncRepository:
    def try_begin(
        self,
        *,
        tenant: Tenant,
        resource: str,
        idempotency_key: str,
    ) -> tuple[SyncRun, bool]:
        """
        Retorna (SyncRun, cached_hit).

        - cached_hit=True: execução anterior bem-sucedida; não chamar API outra vez.
        - cached_hit=False: run em estado mutável (RUNNING/PENDING ou FAILED reutilizado).
        """
        with transaction.atomic():
            run = (
                SyncRun.objects.select_for_update()
                .filter(tenant=tenant, resource=resource, idempotency_key=idempotency_key)
                .first()
            )
            now = timezone.now()
            if run is None:
                try:
                    run = SyncRun.objects.create(
                        tenant=tenant,
                        resource=resource,
                        idempotency_key=idempotency_key,
                        status=SyncRun.Status.RUNNING,
                        stats={"started_at": now.isoformat()},
                    )
                    return run, False
                except IntegrityError:
                    run = (
                        SyncRun.objects.select_for_update()
                        .filter(
                            tenant=tenant,
                            resource=resource,
                            idempotency_key=idempotency_key,
                        )
                        .first()
                    )
                    if run is None:
                        raise
            if run.status == SyncRun.Status.SUCCESS:
                return run, True
            if run.status == SyncRun.Status.RUNNING:
                raise SyncConflictError("Sync já em execução para esta chave idempotente.")
            if run.status in (SyncRun.Status.FAILED, SyncRun.Status.PENDING):
                run.status = SyncRun.Status.RUNNING
                run.error_message = ""
                run.finished_at = None
                run.stats = {"started_at": now.isoformat(), "retry_of": run.pk}
                run.save(
                    update_fields=[
                        "status",
                        "error_message",
                        "finished_at",
                        "stats",
                        "updated_at",
                    ],
                )
                return run, False
            raise SyncConflictError(f"Estado de sync inesperado: {run.status}")

    def complete_success(self, run: SyncRun, stats: dict[str, Any]) -> None:
        run.status = SyncRun.Status.SUCCESS
        run.stats = {**run.stats, **stats, "finished_at": timezone.now().isoformat()}
        run.finished_at = timezone.now()
        run.save(update_fields=["status", "stats", "finished_at", "updated_at"])

    def complete_failure(self, run: SyncRun, message: str) -> None:
        run.status = SyncRun.Status.FAILED
        run.error_message = message[:8000]
        run.finished_at = timezone.now()
        run.stats = {**run.stats, "finished_at": run.finished_at.isoformat()}
        run.save(update_fields=["status", "error_message", "stats", "finished_at", "updated_at"])
