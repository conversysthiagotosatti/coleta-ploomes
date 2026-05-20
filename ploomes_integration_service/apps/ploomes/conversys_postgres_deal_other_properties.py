"""UPSERT de ``PloomesDealOtherProperty`` (nó ``OtherProperties`` em Deals)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from psycopg import Connection
from psycopg.types.json import Json

if TYPE_CHECKING:
    from psycopg import Cursor

from core.config.env import ServiceEnv

from apps.ploomes.conversys_pg_row_utils import (
    _optional_bigint,
    _optional_bool_null,
    _optional_decimal,
    _optional_str,
    _optional_str_upto,
    _optional_text,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)

log = logging.getLogger("ploomes.conversys_pg_deal_other_props")

PLOOMES_DEAL_OTHER_PROPERTY_TABLE = "ploomes_ploomesdealotherproperty"


def _quote_ident(name: str) -> str:
    return f'"{name}"'


def other_properties_from_deal_rows(deal_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[int, dict[str, Any]] = {}
    for deal in deal_rows:
        props = deal.get("OtherProperties") or deal.get("otherProperties")
        if not isinstance(props, list):
            continue
        for prop in props:
            if not isinstance(prop, dict):
                continue
            pid = _ploomes_id_from_row(prop)
            if pid is not None:
                by_id[pid] = prop
    return list(by_id.values())


def _other_property_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    deal_id = _optional_bigint(row, "DealId", "dealId")
    if pid is None or deal_id is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "field_id": _optional_bigint(row, "FieldId", "fieldId"),
        "field_key": _optional_str_upto(row, 256, "FieldKey", "fieldKey"),
        "deal_id": deal_id,
        "string_value": _optional_str_upto(row, 2000, "StringValue", "stringValue"),
        "big_string_value": _optional_text(row, "BigStringValue", "bigStringValue"),
        "integer_value": _optional_bigint(row, "IntegerValue", "integerValue"),
        "decimal_value": _optional_decimal(row, "DecimalValue", "decimalValue"),
        "date_time_value": _datetime_from_row(row, "DateTimeValue", "dateTimeValue"),
        "bool_value": _optional_bool_null(row, "BoolValue", "boolValue"),
        "object_value_id": _optional_bigint(row, "ObjectValueId", "objectValueId"),
        "object_value_name": _optional_str_upto(row, 500, "ObjectValueName", "objectValueName"),
        "user_value_id": _optional_bigint(row, "UserValueId", "userValueId"),
        "user_value_name": _optional_str_upto(row, 500, "UserValueName", "userValueName"),
        "user_value_avatar_url": _optional_str_upto(row, 2000, "UserValueAvatarUrl", "userValueAvatarUrl"),
        "product_value_id": _optional_bigint(row, "ProductValueId", "productValueId"),
        "product_value_name": _optional_str_upto(row, 500, "ProductValueName", "productValueName"),
        "attachment_value_id": _optional_bigint(row, "AttachmentValueId", "attachmentValueId"),
        "attachment_value_name": _optional_str_upto(row, 500, "AttachmentValueName", "attachmentValueName"),
        "contact_value_id": _optional_bigint(row, "ContactValueId", "contactValueId"),
        "contact_value_name": _optional_str_upto(row, 500, "ContactValueName", "contactValueName"),
        "contact_value_type_id": _optional_bigint(row, "ContactValueTypeId", "contactValueTypeId"),
        "contact_value_register": _optional_str(row, "ContactValueRegister", "contactValueRegister"),
        "currency_value_id": _optional_bigint(row, "CurrencyValueId", "currencyValueId"),
        "attachment_item_value_id": _optional_bigint(row, "AttachmentItemValueId", "attachmentItemValueId"),
        "attachment_item_value_name": _optional_str_upto(
            row,
            500,
            "AttachmentItemValueName",
            "attachmentItemValueName",
        ),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _datetime_from_row(row: dict[str, Any], *keys: str) -> Any:
    from apps.ploomes.conversys_pg_row_utils import _datetime_from_row as _dt

    return _dt(row, *keys)


def _upsert_other_property_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "field_id",
        "field_key",
        "deal_id",
        "string_value",
        "big_string_value",
        "integer_value",
        "decimal_value",
        "date_time_value",
        "bool_value",
        "object_value_id",
        "object_value_name",
        "user_value_id",
        "user_value_name",
        "user_value_avatar_url",
        "product_value_id",
        "product_value_name",
        "attachment_value_id",
        "attachment_value_name",
        "contact_value_id",
        "contact_value_name",
        "contact_value_type_id",
        "contact_value_register",
        "currency_value_id",
        "attachment_item_value_id",
        "attachment_item_value_name",
        "raw_json",
        "synced_at",
    ]
    quoted = [_quote_ident(c) for c in cols]
    insert_cols = ", ".join(quoted)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(
        f"{_quote_ident(c)} = EXCLUDED.{_quote_ident(c)}"
        for c in cols
        if c not in ("cliente_id", "ploomes_id")
    )
    conflict = ", ".join(_quote_ident(c) for c in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_DEAL_OTHER_PROPERTY_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT ({conflict}) DO UPDATE SET {updates}"
    )


def _persist_other_properties_with_cursor(
    cur: Cursor,
    cliente_id: int,
    deal_rows: list[dict[str, Any]],
) -> int:
    props = dedupe_rows_by_ploomes_id(other_properties_from_deal_rows(deal_rows))
    if not props:
        return 0
    upsert_sql = _upsert_other_property_sql()
    saved = 0
    for row in props:
        rec = _other_property_record(cliente_id, row)
        if rec is None:
            continue
        cur.execute(upsert_sql, rec)
        saved += 1
    return saved


def persist_deal_other_properties_from_deals_batch_sync_pg(
    env: ServiceEnv,
    cliente_id: int,
    deal_rows: list[dict[str, Any]],
) -> int:
    from apps.ploomes.conversys_postgres_deals import build_conversys_conninfo, conversys_postgres_configured

    if not conversys_postgres_configured(env):
        return 0
    conninfo = build_conversys_conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                saved = _persist_other_properties_with_cursor(cur, cliente_id, deal_rows)
    log.info(
        "conversys_pg_deal_other_props_batch",
        extra={
            "extra_fields": {
                "cliente_id": cliente_id,
                "saved": saved,
            }
        },
    )
    return saved
