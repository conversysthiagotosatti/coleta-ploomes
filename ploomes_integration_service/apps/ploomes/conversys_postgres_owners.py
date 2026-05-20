"""UPSERT de ``PloomesOwner`` no PostgreSQL do Conversys (nó ``Owner`` de Contacts)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from psycopg import Connection
from psycopg.types.json import Json

from core.config.env import ServiceEnv

from apps.ploomes.conversys_postgres_deals import build_conversys_conninfo, conversys_postgres_configured
from apps.ploomes.conversys_pg_row_utils import (
    _bool_from_row,
    _datetime_from_row,
    _optional_bigint,
    _optional_bool_null,
    _optional_int,
    _optional_str,
    _optional_str_upto,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)

log = logging.getLogger("ploomes.conversys_pg_owners")

PLOOMES_OWNER_TABLE = "ploomes_ploomesowner"


def owner_rows_from_contacts(contact_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrai objetos ``Owner`` únicos por ``Id`` das linhas de contato."""
    by_id: dict[int, dict[str, Any]] = {}
    for contact in contact_rows:
        owner = contact.get("Owner") or contact.get("owner")
        if not isinstance(owner, dict):
            continue
        oid = _ploomes_id_from_row(owner)
        if oid is not None:
            by_id[oid] = owner
    return list(by_id.values())


def _frequency_from_row(row: dict[str, Any]) -> str:
    v = row.get("Frequency")
    if v is None:
        return ""
    return str(v).strip()[:128]


def _owner_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "account_id": _optional_bigint(row, "AccountId", "accountId"),
        "name": _optional_str_upto(row, 500, "Name", "name"),
        "email": _optional_str_upto(row, 500, "Email", "email"),
        "phone": _optional_str(row, "Phone", "phone"),
        "avatar_url": _optional_str_upto(row, 2000, "AvatarUrl", "avatarUrl"),
        "role_id": _optional_bigint(row, "RoleId", "roleId"),
        "profile_id": _optional_bigint(row, "ProfileId", "profileId"),
        "facebook": _optional_str_upto(row, 2000, "Facebook", "facebook"),
        "linked_in": _optional_str_upto(row, 2000, "LinkedIn", "linkedIn"),
        "birthday": _datetime_from_row(row, "Birthday", "birthday"),
        "next_anniversary": _datetime_from_row(row, "NextAnniversary", "nextAnniversary"),
        "previous_anniversary": _datetime_from_row(row, "PreviousAnniversary", "previousAnniversary"),
        "integration": _optional_bool_null(row, "Integration", "integration"),
        "native_integration": _optional_bool_null(row, "NativeIntegration", "nativeIntegration"),
        "google_authenticator_configured": _optional_bool_null(
            row,
            "GoogleAuthenticatorConfigured",
            "googleAuthenticatorConfigured",
        ),
        "user_key": _optional_str_upto(row, 512, "UserKey", "userKey"),
        "last_login": _datetime_from_row(row, "LastLogin", "lastLogin"),
        "frequency": _frequency_from_row(row),
        "account_owner": _optional_bool_null(row, "AccountOwner", "accountOwner"),
        "active_smtp": _optional_bool_null(row, "ActiveSmtp", "activeSmtp"),
        "last_seen": _datetime_from_row(row, "LastSeen", "lastSeen"),
        "last_seen_route": _optional_str_upto(row, 500, "LastSeenRoute", "lastSeenRoute"),
        "editable": _bool_from_row(row, "Editable", "editable"),
        "suspended": _bool_from_row(row, "Suspended", "suspended"),
        "creator_id": _optional_bigint(row, "CreatorId", "creatorId"),
        "updater_id": _optional_bigint(row, "UpdaterId", "updaterId"),
        "create_date": _datetime_from_row(row, "CreateDate", "createDate"),
        "update_date": _datetime_from_row(row, "UpdateDate", "updateDate"),
        "last_update_date": _datetime_from_row(row, "LastUpdateDate", "lastUpdateDate"),
        "last_seen_platform": _optional_str_upto(row, 64, "LastSeenPlatform", "lastSeenPlatform"),
        "reset_password": _optional_bool_null(row, "ResetPassword", "resetPassword"),
        "language": _optional_str_upto(row, 16, "Language", "language"),
        "language_id": _optional_int(row, "LanguageId", "languageId"),
        "no_login": _optional_bool_null(row, "NoLogin", "noLogin"),
        "default_mask_country_id": _optional_bigint(row, "DefaultMaskCountryId", "defaultMaskCountryId"),
        "all_pipelines_collapse_open": _optional_bool_null(
            row,
            "AllPipelinesCollapseOpen",
            "allPipelinesCollapseOpen",
        ),
        "starred_pipelines_collapse_open": _optional_bool_null(
            row,
            "StarredPipelinesCollapseOpen",
            "starredPipelinesCollapseOpen",
        ),
        "pipeline_selector_view_mode_id": _optional_bigint(
            row,
            "PipelineSelectorViewModeId",
            "pipelineSelectorViewModeId",
        ),
        "starred_pipeline_selector_view_mode_id": _optional_bigint(
            row,
            "StarredPipelineSelectorViewModeId",
            "starredPipelineSelectorViewModeId",
        ),
        "sso_reset_password": _optional_bool_null(row, "SSOResetPassword", "ssoResetPassword"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _upsert_owner_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "account_id",
        "name",
        "email",
        "phone",
        "avatar_url",
        "role_id",
        "profile_id",
        "facebook",
        "linked_in",
        "birthday",
        "next_anniversary",
        "previous_anniversary",
        "integration",
        "native_integration",
        "google_authenticator_configured",
        "user_key",
        "last_login",
        "frequency",
        "account_owner",
        "active_smtp",
        "last_seen",
        "last_seen_route",
        "editable",
        "suspended",
        "creator_id",
        "updater_id",
        "create_date",
        "update_date",
        "last_update_date",
        "last_seen_platform",
        "reset_password",
        "language",
        "language_id",
        "no_login",
        "default_mask_country_id",
        "all_pipelines_collapse_open",
        "starred_pipelines_collapse_open",
        "pipeline_selector_view_mode_id",
        "starred_pipeline_selector_view_mode_id",
        "sso_reset_password",
        "raw_json",
        "synced_at",
    ]
    insert_cols = ", ".join(cols)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_OWNER_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT (cliente_id, ploomes_id) DO UPDATE SET {updates}"
    )


_UPSERT_OWNER_SQL = _upsert_owner_sql()


def persist_owners_from_contacts_batch_sync_pg(
    env: ServiceEnv,
    cliente_id: int,
    contact_rows: list[dict[str, Any]],
) -> int:
    """UPSERT owners extraídos das linhas de contato (``$expand=Owner``)."""
    if not conversys_postgres_configured(env):
        return 0
    owners = owner_rows_from_contacts(contact_rows)
    owners = dedupe_rows_by_ploomes_id(owners)
    saved = 0
    conninfo = build_conversys_conninfo(env)
    with Connection.connect(conninfo) as conn:
        with conn.transaction():
            with conn.cursor() as cur:
                for row in owners:
                    rec = _owner_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(_UPSERT_OWNER_SQL, rec)
                    saved += 1
    log.info(
        "conversys_pg_owners_batch",
        extra={
            "extra_fields": {
                "cliente_id": cliente_id,
                "saved": saved,
                "unique_owners": len(owners),
            }
        },
    )
    return saved
