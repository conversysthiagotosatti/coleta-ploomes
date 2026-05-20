"""UPSERT de ``PloomesField`` e snapshot em ``PloomesFieldsApiResponse`` (PostgreSQL Conversys)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Json

from core.config.env import ServiceEnv

from apps.ploomes.conversys_postgres_deals import build_conversys_conninfo, conversys_postgres_configured
from apps.ploomes.conversys_pg_row_utils import (
    _bool_from_row,
    _datetime_from_row,
    _optional_bigint,
    _optional_bool_null,
    _optional_decimal,
    _optional_int,
    _optional_str_upto,
    _optional_text,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)

log = logging.getLogger("ploomes.conversys_pg_fields")

PLOOMES_FIELD_TABLE = "ploomes_ploomesfield"
PLOOMES_FIELDS_SNAPSHOT_TABLE = "ploomes_ploomesfieldsapiresponse"


def _field_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "key": _optional_str_upto(row, 256, "Key", "key"),
        "dynamic": _bool_from_row(row, "Dynamic", "dynamic"),
        "name": _optional_str_upto(row, 500, "Name", "name"),
        "entity_id": _optional_bigint(row, "EntityId", "entityId"),
        "secondary_entity_id": _optional_bigint(row, "SecondaryEntityId", "secondaryEntityId"),
        "type_id": _optional_bigint(row, "TypeId", "typeId"),
        "options_table_id": _optional_bigint(row, "OptionsTableId", "optionsTableId"),
        "multiple": _bool_from_row(row, "Multiple", "multiple"),
        "must_skip_many_to_many_table": _bool_from_row(
            row,
            "MustSkipManyToManyTable",
            "mustSkipManyToManyTable",
        ),
        "required": _bool_from_row(row, "Required", "required"),
        "not_nullable": _bool_from_row(row, "NotNullable", "notNullable"),
        "permanent": _bool_from_row(row, "Permanent", "permanent"),
        "unique": _bool_from_row(row, "Unique", "unique"),
        "disabled": _bool_from_row(row, "Disabled", "disabled"),
        "form_hidden": _bool_from_row(row, "FormHidden", "formHidden"),
        "hidden": _bool_from_row(row, "Hidden", "hidden"),
        "integration": _bool_from_row(row, "Integration", "integration"),
        "integration_custom_field_id": _optional_bigint(
            row,
            "IntegrationCustomFieldId",
            "integrationCustomFieldId",
        ),
        "filterable": _bool_from_row(row, "Filterable", "filterable"),
        "form_filterable": _bool_from_row(row, "FormFilterable", "formFilterable"),
        "importable": _bool_from_row(row, "Importable", "importable"),
        "wide": _bool_from_row(row, "Wide", "wide"),
        "column_size": _optional_int(row, "ColumnSize", "columnSize"),
        "internal_formula": _optional_text(row, "InternalFormula", "internalFormula"),
        "field_hide_formula": _optional_text(row, "FieldHideFormula", "fieldHideFormula"),
        "field_disable_formula": _optional_text(row, "FieldDisableFormula", "fieldDisableFormula"),
        "external_formula_url": _optional_str_upto(row, 2000, "ExternalFormulaUrl", "externalFormulaUrl"),
        "external_formula_method": _optional_str_upto(
            row,
            64,
            "ExternalFormulaMethod",
            "externalFormulaMethod",
        ),
        "external_formula_headers": _optional_text(row, "ExternalFormulaHeaders", "externalFormulaHeaders"),
        "external_formula_request_body": _optional_text(
            row,
            "ExternalFormulaRequestBody",
            "externalFormulaRequestBody",
        ),
        "default_string_value": _optional_str_upto(row, 2000, "DefaultStringValue", "defaultStringValue"),
        "default_big_string_value": _optional_text(row, "DefaultBigStringValue", "defaultBigStringValue"),
        "default_integer_value": _optional_bigint(row, "DefaultIntegerValue", "defaultIntegerValue"),
        "default_decimal_value": _optional_decimal(row, "DefaultDecimalValue", "defaultDecimalValue"),
        "default_date_time_value": _datetime_from_row(row, "DefaultDateTimeValue", "defaultDateTimeValue"),
        "default_bool_value": _optional_bool_null(row, "DefaultBoolValue", "defaultBoolValue"),
        "google_sheets_integration_id": _optional_bigint(
            row,
            "GoogleSheetsIntegrationId",
            "googleSheetsIntegrationId",
        ),
        "origin_field_key": _optional_str_upto(row, 256, "OriginFieldKey", "originFieldKey"),
        "origin_field_field_path_id": _optional_bigint(
            row,
            "OriginFieldFieldPathId",
            "originFieldFieldPathId",
        ),
        "api_url": _optional_str_upto(row, 2000, "ApiUrl", "apiUrl"),
        "property_name": _optional_str_upto(row, 256, "PropertyName", "propertyName"),
        "update_property_name": _optional_str_upto(row, 256, "UpdatePropertyName", "updatePropertyName"),
        "display_property": _bool_from_row(row, "DisplayProperty", "displayProperty"),
        "auto_paragraph": _bool_from_row(row, "AutoParagraph", "autoParagraph"),
        "label": _optional_str_upto(row, 500, "Label", "label"),
        "use_checkbox": _bool_from_row(row, "UseCheckbox", "useCheckbox"),
        "filter_id": _optional_bigint(row, "FilterId", "filterId"),
        "generated_formula": _bool_from_row(row, "GeneratedFormula", "generatedFormula"),
        "inline_editable": _bool_from_row(row, "InlineEditable", "inlineEditable"),
        "inline_edit_trigger_document_generation": _bool_from_row(
            row,
            "InlineEditTriggerDocumentGeneration",
            "inlineEditTriggerDocumentGeneration",
        ),
        "options_creation_permission_property_name": _optional_str_upto(
            row,
            256,
            "OptionsCreationPermissionPropertyName",
            "optionsCreationPermissionPropertyName",
        ),
        "product_group_id": _optional_bigint(row, "ProductGroupId", "productGroupId"),
        "product_family_id": _optional_bigint(row, "ProductFamilyId", "productFamilyId"),
        "value_editable": _bool_from_row(row, "ValueEditable", "valueEditable"),
        "is_sensitive_data": _optional_bool_null(row, "IsSensitiveData", "isSensitiveData"),
        "show_time": _optional_bool_null(row, "ShowTime", "showTime"),
        "is_mobile_edit": _optional_bool_null(row, "IsMobileEdit", "isMobileEdit"),
        "use_attachment_url": _optional_bool_null(row, "UseAttachmentUrl", "useAttachmentUrl"),
        "clear_on_default_crud": _optional_bool_null(row, "ClearOnDefaultCrud", "clearOnDefaultCrud"),
        "inverse_property_field_key": _optional_str_upto(
            row,
            256,
            "InversePropertyFieldKey",
            "inversePropertyFieldKey",
        ),
        "string_length": _optional_int(row, "StringLength", "stringLength"),
        "send_external_key": _optional_str_upto(row, 256, "SendExternalKey", "sendExternalKey"),
        "receive_external_key": _optional_str_upto(row, 256, "ReceiveExternalKey", "receiveExternalKey"),
        "enable_formatting": _optional_bool_null(row, "EnableFormatting", "enableFormatting"),
        "remove_field_height_limit": _bool_from_row(row, "RemoveFieldHeightLimit", "removeFieldHeightLimit"),
        "last_update_date": _datetime_from_row(row, "LastUpdateDate", "lastUpdateDate"),
        "configurable": _bool_from_row(row, "Configurable", "configurable"),
        "field_description": _optional_text(row, "FieldDescription", "fieldDescription"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _quote_ident(name: str) -> str:
    """PostgreSQL: colunas como ``unique`` e ``key`` precisam de aspas."""
    return f'"{name}"'


def _upsert_field_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "key",
        "dynamic",
        "name",
        "entity_id",
        "secondary_entity_id",
        "type_id",
        "options_table_id",
        "multiple",
        "must_skip_many_to_many_table",
        "required",
        "not_nullable",
        "permanent",
        "unique",
        "disabled",
        "form_hidden",
        "hidden",
        "integration",
        "integration_custom_field_id",
        "filterable",
        "form_filterable",
        "importable",
        "wide",
        "column_size",
        "internal_formula",
        "field_hide_formula",
        "field_disable_formula",
        "external_formula_url",
        "external_formula_method",
        "external_formula_headers",
        "external_formula_request_body",
        "default_string_value",
        "default_big_string_value",
        "default_integer_value",
        "default_decimal_value",
        "default_date_time_value",
        "default_bool_value",
        "google_sheets_integration_id",
        "origin_field_key",
        "origin_field_field_path_id",
        "api_url",
        "property_name",
        "update_property_name",
        "display_property",
        "auto_paragraph",
        "label",
        "use_checkbox",
        "filter_id",
        "generated_formula",
        "inline_editable",
        "inline_edit_trigger_document_generation",
        "options_creation_permission_property_name",
        "product_group_id",
        "product_family_id",
        "value_editable",
        "is_sensitive_data",
        "show_time",
        "is_mobile_edit",
        "use_attachment_url",
        "clear_on_default_crud",
        "inverse_property_field_key",
        "string_length",
        "send_external_key",
        "receive_external_key",
        "enable_formatting",
        "remove_field_height_limit",
        "last_update_date",
        "configurable",
        "field_description",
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
        f"INSERT INTO {PLOOMES_FIELD_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT ({conflict}) DO UPDATE SET {updates}"
    )


_SNAPSHOT_UPSERT_SQL = f"""
INSERT INTO {PLOOMES_FIELDS_SNAPSHOT_TABLE} (cliente_id, raw_response, synced_at)
VALUES (%(cliente_id)s, %(raw_response)s, %(synced_at)s)
ON CONFLICT (cliente_id) DO UPDATE SET
  raw_response = EXCLUDED.raw_response,
  synced_at = EXCLUDED.synced_at
"""


def persist_fields_batch_sync_pg(env: ServiceEnv, cliente_id: int, rows: list[dict[str, Any]]) -> int:
    if not conversys_postgres_configured(env):
        return 0
    raw_in = len(rows)
    rows = dedupe_rows_by_ploomes_id(rows)
    saved = 0
    upsert_sql = _upsert_field_sql()
    conninfo = build_conversys_conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                for row in rows:
                    rec = _field_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(upsert_sql, rec)
                    saved += 1
    log.info(
        "conversys_pg_fields_batch",
        extra={
            "extra_fields": {
                "cliente_id": cliente_id,
                "saved": saved,
                "input_rows": raw_in,
                "deduped_rows": len(rows),
            }
        },
    )
    return saved


def persist_fields_snapshot_sync_pg(env: ServiceEnv, cliente_id: int, payload: Any) -> None:
    if not conversys_postgres_configured(env):
        return
    now = datetime.now(timezone.utc)
    conninfo = build_conversys_conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    _SNAPSHOT_UPSERT_SQL,
                    {
                        "cliente_id": cliente_id,
                        "raw_response": Json(payload if payload is not None else {}),
                        "synced_at": now,
                    },
                )


def read_fields_dashboard_snapshot(env: ServiceEnv, cliente_id: int) -> dict[str, Any]:
    if not conversys_postgres_configured(env):
        return {"ok": False, "error": "PostgreSQL Conversys não configurado (CONVERSYS_POSTGRES_DB)."}
    conninfo = build_conversys_conninfo(env)
    try:
        with Connection.connect(conninfo, row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*) AS total, MAX(synced_at) AS last_synced_at
                    FROM {PLOOMES_FIELD_TABLE}
                    WHERE cliente_id = %(cid)s
                    """,
                    {"cid": cliente_id},
                )
                agg = cur.fetchone() or {}
                cur.execute(
                    f"""
                    SELECT ploomes_id, name, key, entity_id, type_id, last_update_date, synced_at
                    FROM {PLOOMES_FIELD_TABLE}
                    WHERE cliente_id = %(cid)s
                    ORDER BY synced_at DESC NULLS LAST
                    LIMIT 25
                    """,
                    {"cid": cliente_id},
                )
                sample = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    f"SELECT synced_at FROM {PLOOMES_FIELDS_SNAPSHOT_TABLE} WHERE cliente_id = %(cid)s",
                    {"cid": cliente_id},
                )
                snap_row = cur.fetchone()
    except Exception as exc:
        log.exception("fields_dashboard_snapshot_failed")
        return {"ok": False, "error": str(exc)}

    last_synced = agg.get("last_synced_at")
    snap_at = snap_row.get("synced_at") if snap_row else None
    for row in sample:
        for k in ("last_update_date", "synced_at"):
            v = row.get(k)
            if hasattr(v, "isoformat"):
                row[k] = v.isoformat()

    return {
        "ok": True,
        "cliente_id": cliente_id,
        "stored_count": int(agg.get("total") or 0),
        "last_synced_at": last_synced.isoformat() if last_synced else None,
        "snapshot_synced_at": snap_at.isoformat() if snap_at and hasattr(snap_at, "isoformat") else None,
        "sample": sample,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
