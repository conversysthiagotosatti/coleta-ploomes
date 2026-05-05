"""Métricas leves (Prometheus opcional) + eventos de log estruturado."""

from __future__ import annotations

import logging
from typing import Any

from django.conf import settings

log = logging.getLogger("ploomes.integration.metrics")

_counter = None


def _get_counter():
    global _counter
    if _counter is not None:
        return _counter
    if not getattr(settings, "ENABLE_PROMETHEUS", False):
        return None
    try:
        from prometheus_client import Counter

        _counter = Counter(
            "ploomes_integration_events_total",
            "Eventos de integração Ploomes",
            ["tenant", "resource", "outcome"],
        )
    except ImportError:
        _counter = False
    return _counter if _counter is not False else None


def inc_integration_counter(*, tenant: str, resource: str, outcome: str) -> None:
    c = _get_counter()
    if c is not None:
        c.labels(tenant=tenant, resource=resource, outcome=outcome).inc()
    log.info(
        "integration_metric",
        extra={
            "extra_fields": {
                "tenant": tenant,
                "resource": resource,
                "outcome": outcome,
            }
        },
    )


def log_integration_event(message: str, **fields: Any) -> None:
    log.info(message, extra={"extra_fields": fields})
