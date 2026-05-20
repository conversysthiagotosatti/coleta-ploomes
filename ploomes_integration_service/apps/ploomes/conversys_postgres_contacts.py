"""UPSERT de ``PloomesContact`` e snapshot em ``PloomesContactsApiResponse`` (PostgreSQL Conversys)."""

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
    _name_from_row,
    _optional_bigint,
    _optional_bool_null,
    _optional_decimal,
    _optional_int,
    _optional_str,
    _optional_str_upto,
    _optional_text,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)

log = logging.getLogger("ploomes.conversys_pg_contacts")

PLOOMES_CONTACT_TABLE = "ploomes_ploomescontact"
PLOOMES_CONTACTS_SNAPSHOT_TABLE = "ploomes_ploomescontactsapiresponse"


def _contact_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "type_id": _optional_bigint(row, "TypeId", "typeId"),
        "name": _name_from_row(row) or _optional_str_upto(row, 500, "Name", "name"),
        "legal_name": _optional_str_upto(row, 500, "LegalName", "legalName"),
        "register": _optional_str(row, "Register", "register"),
        "cnpj": _optional_str_upto(row, 32, "CNPJ", "cnpj"),
        "cpf": _optional_str_upto(row, 32, "CPF", "cpf"),
        "status_id": _optional_bigint(row, "StatusId", "statusId"),
        "company_id": _optional_bigint(row, "CompanyId", "companyId"),
        "relationship_id": _optional_bigint(row, "RelationshipId", "relationshipId"),
        "line_of_business_id": _optional_bigint(row, "LineOfBusinessId", "lineOfBusinessId"),
        "origin_id": _optional_bigint(row, "OriginId", "originId"),
        "number_of_employees_id": _optional_bigint(row, "NumberOfEmployeesId", "numberOfEmployeesId"),
        "class_id": _optional_int(row, "ClassId", "classId"),
        "owner_id": _optional_bigint(row, "OwnerId", "ownerId"),
        "birthday": _datetime_from_row(row, "Birthday", "birthday"),
        "next_anniversary": _datetime_from_row(row, "NextAnniversary", "nextAnniversary"),
        "previous_anniversary": _datetime_from_row(row, "PreviousAnniversary", "previousAnniversary"),
        "note": _optional_text(row, "Note", "note"),
        "email": _optional_str_upto(row, 500, "Email", "email"),
        "website": _optional_str_upto(row, 2000, "Website", "website"),
        "role_id": _optional_bigint(row, "RoleId", "roleId"),
        "department_id": _optional_bigint(row, "DepartmentId", "departmentId"),
        "skype": _optional_str_upto(row, 500, "Skype", "skype"),
        "facebook": _optional_str_upto(row, 2000, "Facebook", "facebook"),
        "street_address": _optional_str_upto(row, 500, "StreetAddress", "streetAddress"),
        "street_address_number": _optional_str_upto(row, 64, "StreetAddressNumber", "streetAddressNumber"),
        "street_address_line2": _optional_str_upto(row, 500, "StreetAddressLine2", "streetAddressLine2"),
        "neighborhood": _optional_str_upto(row, 500, "Neighborhood", "neighborhood"),
        "zip_code": _optional_str_upto(row, 32, "ZipCode", "zipCode"),
        "foreign_zip_code": _optional_str_upto(row, 64, "ForeignZipCode", "foreignZipCode"),
        "foreign_zip_code_country_id": _optional_bigint(
            row,
            "ForeignZipCodeCountryId",
            "foreignZipCodeCountryId",
        ),
        "foreign_zip_code_without_mask": _optional_str_upto(
            row,
            64,
            "ForeignZipCodeWithoutMask",
            "foreignZipCodeWithoutMask",
        ),
        "city_id": _optional_bigint(row, "CityId", "cityId"),
        "state_id": _optional_bigint(row, "StateId", "stateId"),
        "country_id": _optional_bigint(row, "CountryId", "countryId"),
        "currency_id": _optional_bigint(row, "CurrencyId", "currencyId"),
        "email_marketing": _optional_bool_null(row, "EmailMarketing", "emailMarketing"),
        "cnae_code": _optional_str_upto(row, 64, "CNAECode", "cnaeCode"),
        "cnae_name": _optional_str_upto(row, 500, "CNAEName", "cnaeName"),
        "cnae_secondary": _optional_text(row, "CNAESecondary", "cnaeSecondary"),
        "latitude": _optional_decimal(row, "Latitude", "latitude"),
        "longitude": _optional_decimal(row, "Longitude", "longitude"),
        "import_id": _optional_bigint(row, "ImportId", "importId"),
        "create_importation_id": _optional_bigint(row, "CreateImportationId", "createImportationId"),
        "update_importation_id": _optional_bigint(row, "UpdateImportationId", "updateImportationId"),
        "first_task_id": _optional_bigint(row, "FirstTaskId", "firstTaskId"),
        "first_task_date": _datetime_from_row(row, "FirstTaskDate", "firstTaskDate"),
        "last_interaction_record_id": _optional_bigint(
            row,
            "LastInteractionRecordId",
            "lastInteractionRecordId",
        ),
        "last_deal_id": _optional_bigint(row, "LastDealId", "lastDealId"),
        "last_order_id": _optional_bigint(row, "LastOrderId", "lastOrderId"),
        "last_quote_id": _optional_bigint(row, "LastQuoteId", "lastQuoteId"),
        "tasks_ordination": _optional_int(row, "TasksOrdination", "tasksOrdination"),
        "lead_id": _optional_bigint(row, "LeadId", "leadId"),
        "editable": _bool_from_row(row, "Editable", "editable"),
        "deletable": _bool_from_row(row, "Deletable", "deletable"),
        "creator_id": _optional_bigint(row, "CreatorId", "creatorId"),
        "updater_id": _optional_bigint(row, "UpdaterId", "updaterId"),
        "create_date": _datetime_from_row(row, "CreateDate", "createDate"),
        "last_update_date": _datetime_from_row(row, "LastUpdateDate", "lastUpdateDate"),
        "ploomes_key": _optional_str_upto(row, 128, "Key", "key"),
        "last_document_id": _optional_bigint(row, "LastDocumentId", "lastDocumentId"),
        "avatar_url": _optional_str_upto(row, 2000, "AvatarUrl", "avatarUrl"),
        "last_company_id": _optional_bigint(row, "LastCompanyId", "lastCompanyId"),
        "identity_document": _optional_str_upto(row, 128, "IdentityDocument", "identityDocument"),
        "has_scheduled_tasks": _bool_from_row(row, "HasScheduledTasks", "hasScheduledTasks"),
        "importation_id_create": _optional_str(row, "ImportationIdCreate", "importationIdCreate"),
        "importation_id_update": _optional_str(row, "ImportationIdUpdate", "importationIdUpdate"),
        "public_form_id_create": _optional_bigint(row, "PublicFormIdCreate", "publicFormIdCreate"),
        "public_form_id_update": _optional_bigint(row, "PublicFormIdUpdate", "publicFormIdUpdate"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _upsert_contact_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "type_id",
        "name",
        "legal_name",
        "register",
        "cnpj",
        "cpf",
        "status_id",
        "company_id",
        "relationship_id",
        "line_of_business_id",
        "origin_id",
        "number_of_employees_id",
        "class_id",
        "owner_id",
        "birthday",
        "next_anniversary",
        "previous_anniversary",
        "note",
        "email",
        "website",
        "role_id",
        "department_id",
        "skype",
        "facebook",
        "street_address",
        "street_address_number",
        "street_address_line2",
        "neighborhood",
        "zip_code",
        "foreign_zip_code",
        "foreign_zip_code_country_id",
        "foreign_zip_code_without_mask",
        "city_id",
        "state_id",
        "country_id",
        "currency_id",
        "email_marketing",
        "cnae_code",
        "cnae_name",
        "cnae_secondary",
        "latitude",
        "longitude",
        "import_id",
        "create_importation_id",
        "update_importation_id",
        "first_task_id",
        "first_task_date",
        "last_interaction_record_id",
        "last_deal_id",
        "last_order_id",
        "last_quote_id",
        "tasks_ordination",
        "lead_id",
        "editable",
        "deletable",
        "creator_id",
        "updater_id",
        "create_date",
        "last_update_date",
        "ploomes_key",
        "last_document_id",
        "avatar_url",
        "last_company_id",
        "identity_document",
        "has_scheduled_tasks",
        "importation_id_create",
        "importation_id_update",
        "public_form_id_create",
        "public_form_id_update",
        "raw_json",
        "synced_at",
    ]
    insert_cols = ", ".join(cols)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_CONTACT_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT (cliente_id, ploomes_id) DO UPDATE SET {updates}"
    )


_UPSERT_CONTACT_SQL = _upsert_contact_sql()

_SNAPSHOT_UPSERT_SQL = f"""
INSERT INTO {PLOOMES_CONTACTS_SNAPSHOT_TABLE} (cliente_id, raw_response, synced_at)
VALUES (%(cliente_id)s, %(raw_response)s, %(synced_at)s)
ON CONFLICT (cliente_id) DO UPDATE SET
  raw_response = EXCLUDED.raw_response,
  synced_at = EXCLUDED.synced_at
"""


def persist_contacts_batch_sync_pg(env: ServiceEnv, cliente_id: int, rows: list[dict[str, Any]]) -> int:
    """UPSERT em ``ploomes_ploomescontact`` (uma linha por ``ploomes_id``)."""
    if not conversys_postgres_configured(env):
        return 0
    raw_in = len(rows)
    rows = dedupe_rows_by_ploomes_id(rows)
    saved = 0
    conninfo = build_conversys_conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                for row in rows:
                    rec = _contact_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(_UPSERT_CONTACT_SQL, rec)
                    saved += 1
    log.info(
        "conversys_pg_contacts_batch",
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


def persist_contacts_snapshot_sync_pg(
    env: ServiceEnv,
    cliente_id: int,
    payload: Any,
) -> None:
    """Grava resposta integral em ``ploomes_ploomescontactsapiresponse``."""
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


def read_contacts_dashboard_snapshot(env: ServiceEnv, cliente_id: int) -> dict[str, Any]:
    """Lê contagem e amostra do espelho local para o painel."""
    if not conversys_postgres_configured(env):
        return {
            "ok": False,
            "error": "PostgreSQL Conversys não configurado (CONVERSYS_POSTGRES_DB).",
        }
    conninfo = build_conversys_conninfo(env)
    try:
        with Connection.connect(conninfo, row_factory=dict_row) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT COUNT(*) AS total,
                           MAX(synced_at) AS last_synced_at
                    FROM {PLOOMES_CONTACT_TABLE}
                    WHERE cliente_id = %(cid)s
                    """,
                    {"cid": cliente_id},
                )
                agg = cur.fetchone() or {}
                cur.execute(
                    f"""
                    SELECT ploomes_id, name, email, last_update_date, synced_at
                    FROM {PLOOMES_CONTACT_TABLE}
                    WHERE cliente_id = %(cid)s
                    ORDER BY synced_at DESC NULLS LAST
                    LIMIT 25
                    """,
                    {"cid": cliente_id},
                )
                sample = [dict(r) for r in cur.fetchall()]
                cur.execute(
                    f"""
                    SELECT synced_at
                    FROM {PLOOMES_CONTACTS_SNAPSHOT_TABLE}
                    WHERE cliente_id = %(cid)s
                    """,
                    {"cid": cliente_id},
                )
                snap_row = cur.fetchone()
                cur.execute(
                    """
                    SELECT COUNT(*) AS total,
                           MAX(synced_at) AS last_synced_at
                    FROM ploomes_ploomesowner
                    WHERE cliente_id = %(cid)s
                    """,
                    {"cid": cliente_id},
                )
                owners_agg = cur.fetchone() or {}
                cur.execute(
                    """
                    SELECT ploomes_id, name, email, last_seen, synced_at
                    FROM ploomes_ploomesowner
                    WHERE cliente_id = %(cid)s
                    ORDER BY synced_at DESC NULLS LAST
                    LIMIT 15
                    """,
                    {"cid": cliente_id},
                )
                owners_sample = [dict(r) for r in cur.fetchall()]
    except Exception as exc:
        log.exception("contacts_dashboard_snapshot_failed")
        return {"ok": False, "error": str(exc)}

    last_synced = agg.get("last_synced_at")
    snap_at = snap_row.get("synced_at") if snap_row else None
    for row in sample:
        for k in ("last_update_date", "synced_at"):
            v = row.get(k)
            if hasattr(v, "isoformat"):
                row[k] = v.isoformat()
    owners_last = owners_agg.get("last_synced_at")
    for row in owners_sample:
        for k in ("last_seen", "synced_at"):
            v = row.get(k)
            if hasattr(v, "isoformat"):
                row[k] = v.isoformat()

    return {
        "ok": True,
        "cliente_id": cliente_id,
        "stored_count": int(agg.get("total") or 0),
        "owners_stored_count": int(owners_agg.get("total") or 0),
        "last_synced_at": last_synced.isoformat() if last_synced else None,
        "owners_last_synced_at": owners_last.isoformat() if owners_last else None,
        "snapshot_synced_at": snap_at.isoformat() if snap_at and hasattr(snap_at, "isoformat") else None,
        "sample": sample,
        "owners_sample": owners_sample,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
