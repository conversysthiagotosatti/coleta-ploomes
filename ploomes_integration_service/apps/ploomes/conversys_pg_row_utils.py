"""Helpers compartilhados para mapear linhas JSON da API Ploomes em colunas PostgreSQL."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any


def _ploomes_id_from_row(row: dict[str, Any]) -> int | None:
    for k in ("Id", "id", "ID"):
        v = row.get(k)
        if v is None:
            continue
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    return None


def dedupe_rows_by_ploomes_id(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Evita duplicatas no mesmo lote pelo ``Id`` retornado pela API.
    Mantém a **última** ocorrência de cada id; preserva a ordem da **primeira** aparição de cada id.
    Linhas sem ``Id`` válido são descartadas (não seriam gravadas de qualquer forma).
    """
    by_id: dict[int, dict[str, Any]] = {}
    order: list[int] = []
    for row in rows:
        pid = _ploomes_id_from_row(row)
        if pid is None:
            continue
        if pid not in by_id:
            order.append(pid)
        by_id[pid] = row
    return [by_id[i] for i in order]


def _name_from_row(row: dict[str, Any]) -> str:
    for k in ("Name", "name", "Title", "title"):
        v = row.get(k)
        if v is not None and str(v).strip() != "":
            return str(v).strip()[:500]
    return ""


def _bool_from_row(row: dict[str, Any], *keys: str) -> bool:
    for k in keys:
        if k in row and row[k] is not None:
            return bool(row[k])
    return False


def _optional_bigint(row: dict[str, Any], *keys: str) -> int | None:
    for k in keys:
        v = row.get(k)
        if v is None:
            continue
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    return None


def _optional_str_upto(row: dict[str, Any], max_len: int, *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v is None:
            continue
        s = str(v).strip()
        if s:
            return s[:max_len]
    return ""


def _optional_str(row: dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v is None:
            continue
        s = str(v).strip()
        if s:
            return s[:128]
    return ""


def _optional_text(row: dict[str, Any], *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v is None:
            continue
        return str(v)
    return ""


def _parse_iso_datetime(s: str) -> datetime | None:
    s = s.strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _datetime_from_row(row: dict[str, Any], *keys: str) -> datetime | None:
    for k in keys:
        raw = row.get(k)
        if raw is None or raw == "":
            continue
        dt = _parse_iso_datetime(str(raw))
        if dt is not None:
            return dt
    return None


def _optional_decimal(row: dict[str, Any], *keys: str) -> Decimal | None:
    for k in keys:
        v = row.get(k)
        if v is None or v == "":
            continue
        try:
            return Decimal(str(v))
        except (InvalidOperation, ValueError, TypeError):
            continue
    return None


def _optional_int(row: dict[str, Any], *keys: str) -> int | None:
    for k in keys:
        v = row.get(k)
        if v is None:
            continue
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    return None


def _int_or_zero(row: dict[str, Any], *keys: str) -> int:
    v = _optional_int(row, *keys)
    return v if v is not None else 0


def _optional_bool_null(row: dict[str, Any], *keys: str) -> bool | None:
    for k in keys:
        if k not in row:
            continue
        v = row[k]
        if v is None:
            return None
        return bool(v)
    return None
