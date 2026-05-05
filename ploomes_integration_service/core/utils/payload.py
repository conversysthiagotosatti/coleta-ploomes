"""Normalização de payloads JSON da API Ploomes (OData / lista) — mesmo padrão do Conversys."""

from __future__ import annotations

from typing import Any


def rows_from_ploomes_payload(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("value"), list):
        return [x for x in payload["value"] if isinstance(x, dict)]
    return []
