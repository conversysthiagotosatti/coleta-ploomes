"""Consultas no PostgreSQL ``historico_clientes`` (Conversys): parâmetros, negócios a vencer e usuários.

A janela “propostas a vencer” segue a mesma regra do ``ambiente-conversys`` (``PloomesPropostaTree``,
variante ``expiring``): filtra **negócios** pela data de término ``FinishDate`` (Fim) entre hoje e
hoje + ``CONTRATO_TERMINO_AVISO_DIAS``, e lista **quotes** filhas para expansão no painel.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from django.conf import settings
from psycopg.rows import dict_row

from apps.ploomes.conversys_postgres_deals import build_conversys_conninfo, conversys_postgres_configured
from core.config.env import ServiceEnv

PARAM_AVISO_DIAS = "CONTRATO_TERMINO_AVISO_DIAS"
PARAM_NOTIFY_EMAILS = "CONTRATO_TERMINO_NOTIFICAR_USER_EMAILS"
PARAM_NOTIFY_EMAILS_LEGACY = "CONTRATO_TERMINO_NOTIFICAR_EMAILS"


@dataclass(frozen=True)
class ClienteParametrosContrato:
    cliente_id: int
    aviso_dias: int
    emails_notificacao: tuple[str, ...]


@dataclass(frozen=True)
class NegocioVencimentoRow:
    cliente_id: int
    deal_ploomes_id: int
    title: str | None
    finish_date: datetime
    last_update_date: datetime | None
    create_date: datetime | None
    amount: Any | None
    deal_number: str | None


@dataclass(frozen=True)
class UsuarioNotificavel:
    user_id: int
    email: str
    first_name: str
    last_name: str
    telegram_chat_id: str | None


def _tz() -> ZoneInfo:
    return ZoneInfo(settings.TIME_ZONE or "America/Sao_Paulo")


def _parse_emails_param(raw: str | None) -> tuple[str, ...]:
    if not raw or not str(raw).strip():
        return ()
    s = str(raw).strip()
    if s.startswith("["):
        try:
            data = json.loads(s)
            if isinstance(data, list):
                out: list[str] = []
                for item in data:
                    e = str(item).strip().lower()
                    if e and "@" in e:
                        out.append(e)
                return tuple(out)
        except json.JSONDecodeError:
            pass
    parts = re.split(r"[,;\n]+", s)
    out = []
    for p in parts:
        e = p.strip().lower().strip('"').strip("'")
        if e and "@" in e:
            out.append(e)
    return tuple(out)


def _merge_email_tuple(*parts: tuple[str, ...]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for tup in parts:
        for e in tup:
            if e not in seen:
                seen.add(e)
                out.append(e)
    return tuple(out)


def _parse_aviso_dias(raw: str | None, default: int = 90) -> int:
    if raw is None or not str(raw).strip():
        return default
    try:
        n = int(str(raw).strip())
        return max(1, min(n, 3650))
    except ValueError:
        return default


def load_parametros_por_cliente(env: ServiceEnv) -> dict[int, ClienteParametrosContrato]:
    if not conversys_postgres_configured(env):
        return {}
    sql = """
        SELECT cliente_id, nome, valor
        FROM parametro_parametrocliente
        WHERE nome IN (%s, %s, %s)
    """
    out: dict[int, dict[str, str]] = {}
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (PARAM_AVISO_DIAS, PARAM_NOTIFY_EMAILS, PARAM_NOTIFY_EMAILS_LEGACY))
            for row in cur.fetchall():
                cid = int(row["cliente_id"])
                bucket = out.setdefault(cid, {})
                bucket[str(row["nome"])] = row["valor"] or ""

    merged: dict[int, ClienteParametrosContrato] = {}
    for cid, vals in out.items():
        emails = _merge_email_tuple(
            _parse_emails_param(vals.get(PARAM_NOTIFY_EMAILS)),
            _parse_emails_param(vals.get(PARAM_NOTIFY_EMAILS_LEGACY)),
        )
        merged[cid] = ClienteParametrosContrato(
            cliente_id=cid,
            aviso_dias=_parse_aviso_dias(vals.get(PARAM_AVISO_DIAS)),
            emails_notificacao=emails,
        )
    return merged


def _window_utc_fixed(*, aviso_dias: int) -> tuple[datetime, datetime]:
    tz = _tz()
    today_d = datetime.now(tz).date()
    start_local = datetime.combine(today_d, time.min, tzinfo=tz)
    end_day = today_d + timedelta(days=int(aviso_dias))
    end_local = datetime.combine(end_day, time(23, 59, 59, 999999), tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def list_cliente_ids_com_deals(env: ServiceEnv) -> list[int]:
    if not conversys_postgres_configured(env):
        return []
    sql = "SELECT DISTINCT cliente_id FROM ploomes_ploomesdeal ORDER BY 1"
    with psycopg.connect(build_conversys_conninfo(env)) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [int(r[0]) for r in cur.fetchall()]


def fetch_negocios_na_janela(
    env: ServiceEnv,
    *,
    cliente_id: int,
    aviso_dias: int,
) -> list[NegocioVencimentoRow]:
    """Negócios com ``finish_date`` (Fim / FinishDate) na janela [hoje, hoje+N], como ``dealFinishesWithinNextDays`` no front Conversys."""
    if not conversys_postgres_configured(env):
        return []
    exp_start, exp_end = _window_utc_fixed(aviso_dias=aviso_dias)
    sql = """
        SELECT
            cliente_id,
            ploomes_id AS deal_ploomes_id,
            title,
            finish_date,
            last_update_date,
            create_date,
            amount,
            deal_number
        FROM ploomes_ploomesdeal
        WHERE cliente_id = %s
          AND finish_date IS NOT NULL
          AND finish_date >= %s
          AND finish_date <= %s
        ORDER BY finish_date ASC, ploomes_id ASC
    """
    rows: list[NegocioVencimentoRow] = []
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (cliente_id, exp_start, exp_end))
            for r in cur.fetchall():
                rows.append(
                    NegocioVencimentoRow(
                        cliente_id=int(r["cliente_id"]),
                        deal_ploomes_id=int(r["deal_ploomes_id"]),
                        title=r["title"],
                        finish_date=r["finish_date"],
                        last_update_date=r["last_update_date"],
                        create_date=r["create_date"],
                        amount=r["amount"],
                        deal_number=r["deal_number"],
                    )
                )
    return rows


def fetch_quotes_por_deal_ids(
    env: ServiceEnv,
    *,
    cliente_id: int,
    deal_ploomes_ids: list[int],
) -> dict[int, list[dict[str, Any]]]:
    """Quotes filhas por ``deal_id`` (ordenadas como no front: LastUpdate / Date / Create)."""
    if not deal_ploomes_ids or not conversys_postgres_configured(env):
        return {}
    sql = """
        SELECT
            deal_id,
            ploomes_id AS quote_ploomes_id,
            title,
            quote_number,
            expiration_date,
            last_update_date,
            create_date,
            amount
        FROM ploomes_ploomesquote
        WHERE cliente_id = %s
          AND deal_id IS NOT NULL
          AND deal_id = ANY(%s)
        ORDER BY deal_id,
            COALESCE(last_update_date, create_date) DESC NULLS LAST,
            ploomes_id DESC
    """
    by_deal: dict[int, list[dict[str, Any]]] = {}
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (cliente_id, deal_ploomes_ids))
            for r in cur.fetchall():
                did = int(r["deal_id"])
                lst = by_deal.setdefault(did, [])
                lst.append(
                    {
                        "quote_ploomes_id": int(r["quote_ploomes_id"]),
                        "titulo": r["title"],
                        "numero": int(r["quote_number"]) if r["quote_number"] is not None else None,
                        "expiration_date": r["expiration_date"].isoformat() if r["expiration_date"] else None,
                        "last_update_date": r["last_update_date"].isoformat() if r["last_update_date"] else None,
                        "create_date": r["create_date"].isoformat() if r["create_date"] else None,
                        "valor": str(r["amount"]) if r["amount"] is not None else None,
                    }
                )
    return by_deal


def resolve_usuarios_por_emails(
    env: ServiceEnv,
    *,
    cliente_id: int,
    emails: tuple[str, ...],
) -> list[UsuarioNotificavel]:
    """E-mails listados no parâmetro cruzados com ``auth_user`` e vínculo ativo ao cliente."""
    if not emails or not conversys_postgres_configured(env):
        return []
    sql = """
        SELECT DISTINCT ON (u.id)
            u.id AS user_id,
            u.email,
            u.first_name,
            u.last_name,
            prof.telegram_chat_id
        FROM auth_user u
        INNER JOIN accounts_userclientemembership m
            ON m.user_id = u.id
            AND m.cliente_id = %s
            AND m.ativo IS TRUE
        LEFT JOIN accounts_userprofile prof
            ON prof.user_id = u.id
            AND prof.cliente_id = %s
        WHERE lower(trim(u.email)) = ANY(%s)
        ORDER BY u.id, prof.id NULLS LAST
    """
    email_list = list(emails)
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (cliente_id, cliente_id, email_list))
            fetched = cur.fetchall()
    return [
        UsuarioNotificavel(
            user_id=int(r["user_id"]),
            email=(r["email"] or "").strip(),
            first_name=(r["first_name"] or "").strip(),
            last_name=(r["last_name"] or "").strip(),
            telegram_chat_id=(r["telegram_chat_id"] or "").strip() or None,
        )
        for r in fetched
    ]


def collect_snapshot(env: ServiceEnv) -> dict[str, Any]:
    """Agrega negócios com Fim na janela (``FinishDate``), por cliente, alinhado ao Conversys."""
    if not conversys_postgres_configured(env):
        return {
            "ok": False,
            "error": "PostgreSQL Conversys não configurado (CONVERSYS_POSTGRES_DB).",
            "clientes": [],
            "generated_at": datetime.now(_tz()).isoformat(),
        }
    params_map = load_parametros_por_cliente(env)
    cliente_ids = list_cliente_ids_com_deals(env)
    clientes_payload: list[dict[str, Any]] = []
    for cid in cliente_ids:
        p = params_map.get(cid)
        aviso = p.aviso_dias if p else 90
        emails_cfg = p.emails_notificacao if p else ()
        negocios_rows = fetch_negocios_na_janela(env, cliente_id=cid, aviso_dias=aviso)
        deal_ids = [n.deal_ploomes_id for n in negocios_rows]
        quotes_by_deal = fetch_quotes_por_deal_ids(env, cliente_id=cid, deal_ploomes_ids=deal_ids)
        usuarios = resolve_usuarios_por_emails(env, cliente_id=cid, emails=emails_cfg) if emails_cfg else []
        neg_payload: list[dict[str, Any]] = []
        for n in negocios_rows:
            hint_dt = n.last_update_date or n.create_date
            neg_payload.append(
                {
                    "deal_ploomes_id": n.deal_ploomes_id,
                    "titulo": (n.title or "").strip() or f"Deal #{n.deal_ploomes_id}",
                    "fim": n.finish_date.isoformat(),
                    "atualizado_em": hint_dt.isoformat() if hint_dt else None,
                    "valor": str(n.amount) if n.amount is not None else None,
                    "deal_number": n.deal_number,
                    "quotes": quotes_by_deal.get(n.deal_ploomes_id, []),
                }
            )
        clientes_payload.append(
            {
                "cliente_id": cid,
                "aviso_dias_efetivo": aviso,
                "parametros": {
                    "CONTRATO_TERMINO_AVISO_DIAS": p.aviso_dias if p else None,
                    "CONTRATO_TERMINO_NOTIFICAR_USER_EMAILS": list(emails_cfg) if p else [],
                }
                if p
                else {"CONTRATO_TERMINO_AVISO_DIAS": None, "CONTRATO_TERMINO_NOTIFICAR_USER_EMAILS": []},
                "destinatarios_resolvidos": [
                    {
                        "user_id": u.user_id,
                        "email": u.email,
                        "telegram_chat_id": u.telegram_chat_id,
                    }
                    for u in usuarios
                ],
                "negocios": neg_payload,
            }
        )
    return {
        "ok": True,
        "clientes": clientes_payload,
        "criterio": "finish_date_deal",
        "generated_at": datetime.now(_tz()).isoformat(),
    }


def run_notificacoes(env: ServiceEnv) -> dict[str, Any]:
    """Carrega snapshot e dispara e-mail / Telegram (delegado ao caller com env)."""
    from apps.ploomes.notifications_contrato import notify_contrato_vencimento_batch

    snap = collect_snapshot(env)
    if not snap.get("ok"):
        return snap
    stats = notify_contrato_vencimento_batch(env, snap["clientes"])
    snap["notification_stats"] = stats
    return snap
