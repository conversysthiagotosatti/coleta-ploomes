"""Consultas no PostgreSQL ``historico_clientes`` (Conversys): parâmetros, propostas e usuários."""

from __future__ import annotations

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


@dataclass(frozen=True)
class ClienteParametrosContrato:
    cliente_id: int
    aviso_dias: int
    emails_notificacao: tuple[str, ...]


@dataclass(frozen=True)
class PropostaVencimentoRow:
    cliente_id: int
    quote_ploomes_id: int
    deal_ploomes_id: int | None
    quote_title: str | None
    deal_title: str | None
    quote_number: int | None
    expiration_date: datetime
    amount: Any | None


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
    parts = re.split(r"[,;\n]+", str(raw))
    out: list[str] = []
    for p in parts:
        e = p.strip().lower()
        if e and "@" in e:
            out.append(e)
    return tuple(out)


def _parse_aviso_dias(raw: str | None, default: int = 30) -> int:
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
        WHERE nome IN (%s, %s)
    """
    out: dict[int, dict[str, str]] = {}
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (PARAM_AVISO_DIAS, PARAM_NOTIFY_EMAILS))
            for row in cur.fetchall():
                cid = int(row["cliente_id"])
                bucket = out.setdefault(cid, {})
                bucket[str(row["nome"])] = row["valor"] or ""

    merged: dict[int, ClienteParametrosContrato] = {}
    for cid, vals in out.items():
        merged[cid] = ClienteParametrosContrato(
            cliente_id=cid,
            aviso_dias=_parse_aviso_dias(vals.get(PARAM_AVISO_DIAS)),
            emails_notificacao=_parse_emails_param(vals.get(PARAM_NOTIFY_EMAILS)),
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


def fetch_propostas_na_janela(
    env: ServiceEnv,
    *,
    cliente_id: int,
    aviso_dias: int,
) -> list[PropostaVencimentoRow]:
    """Propostas (quotes) ligadas a negócios espelhados, com vencimento na janela [hoje, hoje+N] (fuso do Django)."""
    if not conversys_postgres_configured(env):
        return []
    exp_start, exp_end = _window_utc_fixed(aviso_dias=aviso_dias)
    sql = """
        SELECT
            q.cliente_id,
            q.ploomes_id AS quote_ploomes_id,
            q.deal_id AS deal_ploomes_id,
            q.title AS quote_title,
            d.title AS deal_title,
            q.quote_number,
            q.expiration_date,
            q.amount
        FROM ploomes_ploomesquote q
        INNER JOIN ploomes_ploomesdeal d
            ON d.cliente_id = q.cliente_id
            AND d.ploomes_id = q.deal_id
        WHERE q.cliente_id = %s
          AND q.deal_id IS NOT NULL
          AND q.expiration_date IS NOT NULL
          AND q.expiration_date >= %s
          AND q.expiration_date <= %s
        ORDER BY q.expiration_date ASC, q.ploomes_id ASC
    """
    rows: list[PropostaVencimentoRow] = []
    with psycopg.connect(build_conversys_conninfo(env), row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (cliente_id, exp_start, exp_end))
            for r in cur.fetchall():
                rows.append(
                    PropostaVencimentoRow(
                        cliente_id=int(r["cliente_id"]),
                        quote_ploomes_id=int(r["quote_ploomes_id"]),
                        deal_ploomes_id=int(r["deal_ploomes_id"]) if r["deal_ploomes_id"] is not None else None,
                        quote_title=r["quote_title"],
                        deal_title=r["deal_title"],
                        quote_number=int(r["quote_number"]) if r["quote_number"] is not None else None,
                        expiration_date=r["expiration_date"],
                        amount=r["amount"],
                    )
                )
    return rows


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
    """Agrega propostas por cliente conforme parâmetros cadastrados."""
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
        aviso = p.aviso_dias if p else 30
        emails_cfg = p.emails_notificacao if p else ()
        propostas = fetch_propostas_na_janela(env, cliente_id=cid, aviso_dias=aviso)
        usuarios = resolve_usuarios_por_emails(env, cliente_id=cid, emails=emails_cfg) if emails_cfg else []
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
                "propostas": [
                    {
                        "quote_ploomes_id": pr.quote_ploomes_id,
                        "deal_ploomes_id": pr.deal_ploomes_id,
                        "titulo": pr.quote_title,
                        "negocio": pr.deal_title,
                        "numero": pr.quote_number,
                        "vencimento": pr.expiration_date.isoformat(),
                        "valor": str(pr.amount) if pr.amount is not None else None,
                    }
                    for pr in propostas
                ],
            }
        )
    return {
        "ok": True,
        "clientes": clientes_payload,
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
