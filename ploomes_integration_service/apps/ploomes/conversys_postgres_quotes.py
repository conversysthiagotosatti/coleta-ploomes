"""UPSERT de ``PloomesQuote`` e ``PloomesQuoteProduct`` no PostgreSQL do Conversys."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from psycopg import Connection
from psycopg.types.json import Json

from core.config.env import ServiceEnv

from apps.ploomes.conversys_pg_row_utils import (
    _bool_from_row,
    _datetime_from_row,
    _int_or_zero,
    _optional_bigint,
    _optional_bool_null,
    _optional_decimal,
    _optional_int,
    _optional_str_upto,
    _optional_text,
    _ploomes_id_from_row,
    dedupe_rows_by_ploomes_id,
)
from apps.ploomes.conversys_postgres_deals import (
    build_conversys_conninfo,
    conversys_postgres_configured,
)

log = logging.getLogger("ploomes.conversys_pg_quotes")

PLOOMES_QUOTE_TABLE = "ploomes_ploomesquote"
PLOOMES_QUOTE_PRODUCT_TABLE = "ploomes_ploomesquoteproduct"


def _quote_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "contact_id": _optional_bigint(row, "ContactId", "contactId"),
        "account_id": _optional_bigint(row, "AccountId", "accountId"),
        "deal_id": _optional_bigint(row, "DealId", "dealId"),
        "owner_id": _optional_bigint(row, "OwnerId", "ownerId"),
        "template_id": _optional_bigint(row, "TemplateId", "templateId"),
        "is_template": _bool_from_row(row, "IsTemplate", "isTemplate"),
        "contact_name": _optional_str_upto(row, 500, "ContactName", "contactName"),
        "person_id": _optional_bigint(row, "PersonId", "personId"),
        "person_name": _optional_str_upto(row, 500, "PersonName", "personName"),
        "quote_date": _datetime_from_row(row, "Date", "date"),
        "quote_number": _optional_bigint(row, "QuoteNumber", "quoteNumber"),
        "review_number": _optional_int(row, "ReviewNumber", "reviewNumber"),
        "last_review": _bool_from_row(row, "LastReview", "lastReview"),
        "last_review_id": _optional_bigint(row, "LastReviewId", "lastReviewId"),
        "approver": _bool_from_row(row, "Approver", "approver"),
        "approval_status_id": _optional_bigint(row, "ApprovalStatusId", "approvalStatusId"),
        "approval_level_id": _optional_bigint(row, "ApprovalLevelId", "approvalLevelId"),
        "currency_id": _optional_bigint(row, "CurrencyId", "currencyId"),
        "amount": _optional_decimal(row, "Amount", "amount"),
        "discount": _optional_decimal(row, "Discount", "discount"),
        "expiration_date": _datetime_from_row(row, "ExpirationDate", "expirationDate"),
        "installments_number": _optional_int(row, "InstallmentsNumber", "installmentsNumber"),
        "delivery_time": _optional_int(row, "DeliveryTime", "deliveryTime"),
        "title": _optional_str_upto(row, 500, "Title", "title"),
        "description": _optional_text(row, "Description", "description"),
        "notes": _optional_text(row, "Notes", "notes"),
        "payment_method": _optional_str_upto(row, 200, "PaymentMethod", "paymentMethod"),
        "freight_modal": _optional_str_upto(row, 200, "FreightModal", "freightModal"),
        "freight_cost": _optional_decimal(row, "FreightCost", "freightCost"),
        "ploomes_key": _optional_str_upto(row, 128, "Key", "key"),
        "shared": _bool_from_row(row, "Shared", "shared"),
        "email_sender_type_id": _optional_bigint(row, "EmailSenderTypeId", "emailSenderTypeId"),
        "email_sender_user_id": _optional_bigint(row, "EmailSenderUserId", "emailSenderUserId"),
        "externally_accepted": _optional_bool_null(row, "ExternallyAccepted", "externallyAccepted"),
        "external_notifications": _bool_from_row(row, "ExternalNotifications", "externalNotifications"),
        "external_sharing_date": _datetime_from_row(row, "ExternalSharingDate", "externalSharingDate"),
        "header_source_code": _optional_text(row, "HeaderSourceCode", "headerSourceCode"),
        "header_height": _optional_int(row, "HeaderHeight", "headerHeight"),
        "footer_source_code": _optional_text(row, "FooterSourceCode", "footerSourceCode"),
        "footer_height": _optional_int(row, "FooterHeight", "footerHeight"),
        "body_source_code": _optional_text(row, "BodySourceCode", "bodySourceCode"),
        "preview_source_code": _optional_text(row, "PreviewSourceCode", "previewSourceCode"),
        "top_margin": _int_or_zero(row, "TopMargin", "topMargin"),
        "bottom_margin": _int_or_zero(row, "BottomMargin", "bottomMargin"),
        "side_margin": _int_or_zero(row, "SideMargin", "sideMargin"),
        "has_cover_page": _bool_from_row(row, "HasCoverPage", "hasCoverPage"),
        "cover_source_code": _optional_text(row, "CoverSourceCode", "coverSourceCode"),
        "has_paging": _bool_from_row(row, "HasPaging", "hasPaging"),
        "file_name": _optional_str_upto(row, 500, "FileName", "fileName"),
        "email_id": _optional_bigint(row, "EmailId", "emailId"),
        "document_url": _optional_str_upto(row, 2000, "DocumentUrl", "documentUrl"),
        "creator_id": _optional_bigint(row, "CreatorId", "creatorId"),
        "updater_id": _optional_bigint(row, "UpdaterId", "updaterId"),
        "create_date": _datetime_from_row(row, "CreateDate", "createDate"),
        "last_update_date": _datetime_from_row(row, "LastUpdateDate", "lastUpdateDate"),
        "last_external_opening_date": _datetime_from_row(
            row,
            "LastExternalOpeningDate",
            "lastExternalOpeningDate",
        ),
        "editable": _bool_from_row(row, "Editable", "editable"),
        "query_id": _optional_bigint(row, "QueryId", "queryId"),
        "force_html_generation": _optional_bool_null(row, "ForceHTMLGeneration", "forceHTMLGeneration"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _quote_product_record(cliente_id: int, row: dict[str, Any]) -> dict[str, Any] | None:
    pid = _ploomes_id_from_row(row)
    if pid is None:
        return None
    now = datetime.now(timezone.utc)
    return {
        "cliente_id": cliente_id,
        "ploomes_id": pid,
        "deal_id": _optional_bigint(row, "DealId", "dealId"),
        "contact_id": _optional_bigint(row, "ContactId", "contactId"),
        "quote_id": _optional_bigint(row, "QuoteId", "quoteId"),
        "owner_id": _optional_bigint(row, "OwnerId", "ownerId"),
        "quote_date": _datetime_from_row(row, "QuoteDate", "quoteDate"),
        "section_id": _optional_bigint(row, "SectionId", "sectionId"),
        "product_id": _optional_bigint(row, "ProductId", "productId"),
        "product_name": _optional_str_upto(row, 500, "ProductName", "productName"),
        "product_code": _optional_str_upto(row, 500, "ProductCode", "productCode"),
        "quantity": _optional_decimal(row, "Quantity", "quantity"),
        "currency_id": _optional_bigint(row, "CurrencyId", "currencyId"),
        "unit_price": _optional_decimal(row, "UnitPrice", "unitPrice"),
        "discount": _optional_decimal(row, "Discount", "discount"),
        "total": _optional_decimal(row, "Total", "total"),
        "contact_product_id": _optional_bigint(row, "ContactProductId", "contactProductId"),
        "ordination": _int_or_zero(row, "Ordination", "ordination"),
        "editable": _bool_from_row(row, "Editable", "editable"),
        "raw_json": Json(row),
        "synced_at": now,
    }


def _quotes_upsert_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "contact_id",
        "account_id",
        "deal_id",
        "owner_id",
        "template_id",
        "is_template",
        "contact_name",
        "person_id",
        "person_name",
        "quote_date",
        "quote_number",
        "review_number",
        "last_review",
        "last_review_id",
        "approver",
        "approval_status_id",
        "approval_level_id",
        "currency_id",
        "amount",
        "discount",
        "expiration_date",
        "installments_number",
        "delivery_time",
        "title",
        "description",
        "notes",
        "payment_method",
        "freight_modal",
        "freight_cost",
        "ploomes_key",
        "shared",
        "email_sender_type_id",
        "email_sender_user_id",
        "externally_accepted",
        "external_notifications",
        "external_sharing_date",
        "header_source_code",
        "header_height",
        "footer_source_code",
        "footer_height",
        "body_source_code",
        "preview_source_code",
        "top_margin",
        "bottom_margin",
        "side_margin",
        "has_cover_page",
        "cover_source_code",
        "has_paging",
        "file_name",
        "email_id",
        "document_url",
        "creator_id",
        "updater_id",
        "create_date",
        "last_update_date",
        "last_external_opening_date",
        "editable",
        "query_id",
        "force_html_generation",
        "raw_json",
        "synced_at",
    ]
    insert_cols = ", ".join(cols)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_QUOTE_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT (cliente_id, ploomes_id) DO UPDATE SET {updates}"
    )


def _quote_products_upsert_sql() -> str:
    cols = [
        "cliente_id",
        "ploomes_id",
        "deal_id",
        "contact_id",
        "quote_id",
        "owner_id",
        "quote_date",
        "section_id",
        "product_id",
        "product_name",
        "product_code",
        "quantity",
        "currency_id",
        "unit_price",
        "discount",
        "total",
        "contact_product_id",
        "ordination",
        "editable",
        "raw_json",
        "synced_at",
    ]
    insert_cols = ", ".join(cols)
    ph = ", ".join(f"%({c})s" for c in cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in ("cliente_id", "ploomes_id"))
    return (
        f"INSERT INTO {PLOOMES_QUOTE_PRODUCT_TABLE} ({insert_cols}) VALUES ({ph}) "
        f"ON CONFLICT (cliente_id, ploomes_id) DO UPDATE SET {updates}"
    )


_QUOTES_UPSERT_SQL = _quotes_upsert_sql()
_QUOTE_PRODUCTS_UPSERT_SQL = _quote_products_upsert_sql()


def persist_quotes_batch_sync_pg(env: ServiceEnv, cliente_id: int, rows: list[dict[str, Any]]) -> int:
    """UPSERT em ``ploomes_ploomesquote`` (insere novo ou atualiza se já existir)."""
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
                    rec = _quote_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(_QUOTES_UPSERT_SQL, rec)
                    saved += 1
    log.info(
        "conversys_pg_quotes_batch",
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


def persist_quote_products_batch_sync_pg(env: ServiceEnv, cliente_id: int, rows: list[dict[str, Any]]) -> int:
    """UPSERT em ``ploomes_ploomesquoteproduct`` (insere novo ou atualiza se já existir)."""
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
                    rec = _quote_product_record(cliente_id, row)
                    if rec is None:
                        continue
                    cur.execute(_QUOTE_PRODUCTS_UPSERT_SQL, rec)
                    saved += 1
    log.info(
        "conversys_pg_quote_products_batch",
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
