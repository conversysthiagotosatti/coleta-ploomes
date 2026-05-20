"""UPSERT de ``PloomesDeal`` no PostgreSQL do Conversys (sem HTTP)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from psycopg import Connection
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Json

from core.config.env import ServiceEnv

from apps.ploomes.conversys_postgres_deal_other_properties import _persist_other_properties_with_cursor
from apps.ploomes.conversys_pg_row_utils import (
    _bool_from_row,
    _datetime_from_row,
    _name_from_row,
    _optional_bigint,
    _optional_bool_null,
    _optional_decimal,
    _optional_int,
    _optional_str,
    _optional_str_upto,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)

log = logging.getLogger("ploomes.conversys_pg")

PLOOMES_DEAL_TABLE = "ploomes_ploomesdeal"


def conversys_postgres_configured(env: ServiceEnv) -> bool:
    """Ativo quando ``CONVERSYS_POSTGRES_DB`` está definido (base PostgreSQL do Conversys)."""
    return bool((env.conversys_postgres_db or "").strip())


def _conninfo(env: ServiceEnv) -> str:
    kwargs: dict[str, Any] = {
        "host": (env.conversys_postgres_host or "").strip() or "localhost",
        "port": env.conversys_postgres_port,
        "dbname": (env.conversys_postgres_db or "").strip(),
        "user": (env.conversys_postgres_user or "").strip(),
    }
    pwd = (env.conversys_postgres_password or "").strip()
    if pwd:
        kwargs["password"] = pwd
    return make_conninfo(**kwargs)


def build_conversys_conninfo(env: ServiceEnv) -> str:
    """String de conexão PostgreSQL do Conversys (para outros módulos de UPSERT)."""
    return _conninfo(env)


def _deal_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "title": _name_from_row(row),
        "account_id": _optional_bigint(row, "AccountId", "accountId"),
        "contact_id": _optional_bigint(row, "ContactId", "contactId"),
        "person_id": _optional_bigint(row, "PersonId", "personId"),
        "pipeline_id": _optional_bigint(row, "PipelineId", "pipelineId"),
        "stage_id": _optional_bigint(row, "StageId", "stageId"),
        "status_id": _optional_bigint(row, "StatusId", "statusId"),
        "origin_id": _optional_bigint(row, "OriginId", "originId"),
        "owner_id": _optional_bigint(row, "OwnerId", "ownerId"),
        "contact_name": _optional_str_upto(row, 500, "ContactName", "contactName"),
        "person_name": _optional_str_upto(row, 500, "PersonName", "personName"),
        "first_task_id": _optional_bigint(row, "FirstTaskId", "firstTaskId"),
        "first_task_date": _datetime_from_row(row, "FirstTaskDate", "firstTaskDate"),
        "first_task_no_time": _optional_bool_null(row, "FirstTaskNoTime", "firstTaskNoTime"),
        "has_scheduled_tasks": _bool_from_row(row, "HasScheduledTasks", "hasScheduledTasks"),
        "tasks_ordination": _optional_int(row, "TasksOrdination", "tasksOrdination"),
        "contact_product_id": _optional_bigint(row, "ContactProductId", "contactProductId"),
        "last_quote_id": _optional_bigint(row, "LastQuoteId", "lastQuoteId"),
        "is_last_quote_approved": _bool_from_row(row, "IsLastQuoteApproved", "isLastQuoteApproved"),
        "won_quote_id": _optional_bigint(row, "WonQuoteId", "wonQuoteId"),
        "last_stage_id": _optional_bigint(row, "LastStageId", "lastStageId"),
        "loss_reason_id": _optional_bigint(row, "LossReasonId", "lossReasonId"),
        "last_interaction_record_id": _optional_bigint(
            row,
            "LastInteractionRecordId",
            "lastInteractionRecordId",
        ),
        "last_order_id": _optional_bigint(row, "LastOrderId", "lastOrderId"),
        "lead_id": _optional_bigint(row, "LeadId", "leadId"),
        "origin_deal_id": _optional_bigint(row, "OriginDealId", "originDealId"),
        "reev_id": _optional_bigint(row, "ReevId", "reevId"),
        "currency_id": _optional_bigint(row, "CurrencyId", "currencyId"),
        "amount": _optional_decimal(row, "Amount", "amount"),
        "start_currency_id": _optional_bigint(row, "StartCurrencyId", "startCurrencyId"),
        "start_amount": _optional_decimal(row, "StartAmount", "startAmount"),
        "read": _bool_from_row(row, "Read", "read"),
        "is_read": _bool_from_row(row, "IsRead", "isRead"),
        "days_in_stage": _optional_bigint(row, "DaysInStage", "daysInStage"),
        "hours_in_stage": _optional_bigint(row, "HoursInStage", "hoursInStage"),
        "length": _optional_bigint(row, "Length", "length"),
        "create_import_id": _optional_bigint(row, "CreateImportId", "createImportId"),
        "update_import_id": _optional_bigint(row, "UpdateImportId", "updateImportId"),
        "creator_id": _optional_bigint(row, "CreatorId", "creatorId"),
        "updater_id": _optional_bigint(row, "UpdaterId", "updaterId"),
        "start_date": _datetime_from_row(row, "StartDate", "startDate"),
        "finish_date": _datetime_from_row(row, "FinishDate", "finishDate"),
        "create_date": _datetime_from_row(row, "CreateDate", "createDate"),
        "last_update_date": _datetime_from_row(row, "LastUpdateDate", "lastUpdateDate"),
        "last_document_id": _optional_bigint(row, "LastDocumentId", "lastDocumentId"),
        "deal_number": _optional_str_upto(row, 200, "DealNumber", "dealNumber"),
        "quote_amount_id": _optional_bigint(row, "QuoteAmountId", "quoteAmountId"),
        "priority_id": _optional_bigint(row, "PriorityId", "priorityId"),
        "field_status_id": _optional_bigint(row, "FieldStatusId", "fieldStatusId"),
        "public_form_id_create": _optional_bigint(row, "PublicFormIdCreate", "publicFormIdCreate"),
        "public_form_id_update": _optional_bigint(row, "PublicFormIdUpdate", "publicFormIdUpdate"),
        "merge_status": _optional_str_upto(row, 64, "MergeStatus", "mergeStatus"),
        "was_merged": _optional_bool_null(row, "WasMerged", "wasMerged"),
        "editable": _bool_from_row(row, "Editable", "editable"),
        "deletable": _bool_from_row(row, "Deletable", "deletable"),
        "importation_id_create": _optional_str(row, "ImportationIdCreate", "importationIdCreate"),
        "importation_id_update": _optional_str(row, "ImportationIdUpdate", "importationIdUpdate"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _upsert_statement() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "title",
        "account_id",
        "contact_id",
        "person_id",
        "pipeline_id",
        "stage_id",
        "status_id",
        "origin_id",
        "owner_id",
        "contact_name",
        "person_name",
        "first_task_id",
        "first_task_date",
        "first_task_no_time",
        "has_scheduled_tasks",
        "tasks_ordination",
        "contact_product_id",
        "last_quote_id",
        "is_last_quote_approved",
        "won_quote_id",
        "last_stage_id",
        "loss_reason_id",
        "last_interaction_record_id",
        "last_order_id",
        "lead_id",
        "origin_deal_id",
        "reev_id",
        "currency_id",
        "amount",
        "start_currency_id",
        "start_amount",
        "read",
        "is_read",
        "days_in_stage",
        "hours_in_stage",
        "length",
        "create_import_id",
        "update_import_id",
        "creator_id",
        "updater_id",
        "start_date",
        "finish_date",
        "create_date",
        "last_update_date",
        "last_document_id",
        "deal_number",
        "quote_amount_id",
        "priority_id",
        "field_status_id",
        "public_form_id_create",
        "public_form_id_update",
        "merge_status",
        "was_merged",
        "editable",
        "deletable",
        "importation_id_create",
        "importation_id_update",
        "raw_json",
        "synced_at",
    ]
    insert_cols = ", ".join(cols)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_DEAL_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT (cliente_id, ploomes_id) DO UPDATE SET {updates}"
    )


_UPSERT_SQL = _upsert_statement()


def persist_deals_batch_sync_pg(env: ServiceEnv, cliente_id: int, rows: list[dict[str, Any]]) -> int:
    """UPSERT (insere ou atualiza em conflito): uma linha por ``(cliente_id, ploomes_id)``."""
    if not conversys_postgres_configured(env):
        return 0
    raw_in = len(rows)
    rows = dedupe_rows_by_ploomes_id(rows)
    saved = 0
    other_props_saved = 0
    conninfo = _conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                for row in rows:
                    rec = _deal_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(_UPSERT_SQL, rec)
                    saved += 1
                other_props_saved = _persist_other_properties_with_cursor(cur, cliente_id, rows)
    log.info(
        "conversys_pg_deals_batch",
        extra={
            "extra_fields": {
                "cliente_id": cliente_id,
                "saved": saved,
                "other_properties_saved": other_props_saved,
                "input_rows": raw_in,
                "deduped_rows": len(rows),
            }
        },
    )
    return saved
