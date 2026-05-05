"""E-mail e Telegram para aviso de vencimento de propostas (Ploomes no histórico)."""

from __future__ import annotations

import logging
from typing import Any

import httpx
from django.conf import settings
from django.utils import timezone as django_timezone
from django.core.cache import cache
from django.core.mail import send_mail

from core.config.env import ServiceEnv

log = logging.getLogger("ploomes.contrato_vencimento")


def _digest_cache_key(user_id: int, cliente_id: int, day_iso: str) -> str:
    return f"contrato-venc-digest:{user_id}:{cliente_id}:{day_iso}"


def _format_body(cliente_id: int, items: list[dict[str, Any]]) -> str:
    lines = [
        f"Cliente (histórico) ID: {cliente_id}",
        "As seguintes propostas Ploomes estão com vencimento no período configurado:",
        "",
    ]
    for it in items:
        lines.append(
            f"- Proposta #{it.get('numero') or it.get('quote_ploomes_id')} "
            f"(Ploomes Id {it.get('quote_ploomes_id')}) — "
            f"Negócio: {it.get('negocio') or '—'} — "
            f"Título: {it.get('titulo') or '—'} — "
            f"Vencimento: {it.get('vencimento')} — "
            f"Valor: {it.get('valor') or '—'}",
        )
    lines.append("")
    lines.append("Esta mensagem foi gerada automaticamente pelo serviço de integração Ploomes.")
    return "\n".join(lines)


def _send_telegram(token: str, chat_id: str, text: str) -> bool:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        with httpx.Client(timeout=20.0) as client:
            r = client.post(url, json={"chat_id": chat_id, "text": text[:4000]})
            if r.status_code >= 400:
                log.warning(
                    "telegram_contrato_vencimento_http",
                    extra={"extra_fields": {"status": r.status_code, "body": r.text[:500]}},
                )
                return False
            return True
    except Exception as exc:
        log.exception("telegram_contrato_vencimento_failed", extra={"extra_fields": {"err": str(exc)}})
        return False


def notify_contrato_vencimento_batch(_env: ServiceEnv, clientes: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Para cada cliente com propostas, envia e-mail e Telegram aos usuários resolvidos.
    No máximo um digest por usuário/cliente/dia (cache 24h).
    """
    mail_from = (getattr(settings, "DEFAULT_FROM_EMAIL", None) or "").strip() or "noreply@localhost"
    telegram_token = (getattr(settings, "TELEGRAM_BOT_TOKEN", None) or "").strip()
    day_iso = django_timezone.localdate().isoformat()

    stats = {
        "emails_sent": 0,
        "emails_failed": 0,
        "telegram_sent": 0,
        "telegram_failed": 0,
        "telegram_skipped_no_token": 0,
        "digest_skipped_cache": 0,
    }

    for block in clientes:
        cid = int(block["cliente_id"])
        props = block.get("propostas") or []
        if not props:
            continue
        users = block.get("destinatarios_resolvidos") or []
        if not users:
            log.info(
                "contrato_vencimento_sem_destinatario",
                extra={"extra_fields": {"cliente_id": cid, "propostas": len(props)}},
            )
            continue

        for u in users:
            uid = int(u["user_id"])
            email = (u.get("email") or "").strip()
            chat_id = (u.get("telegram_chat_id") or "").strip() or None
            items = list(props)
            body = _format_body(cid, items)
            subject = f"[Ploomes] {len(items)} proposta(s) a vencer — cliente {cid}"

            dkey = _digest_cache_key(uid, cid, day_iso)
            if cache.get(dkey):
                stats["digest_skipped_cache"] += 1
                continue

            sent_any = False

            if email:
                try:
                    send_mail(
                        subject,
                        body,
                        mail_from,
                        [email],
                        fail_silently=False,
                    )
                    stats["emails_sent"] += 1
                    sent_any = True
                except Exception as exc:
                    stats["emails_failed"] += 1
                    log.exception(
                        "contrato_vencimento_email_failed",
                        extra={"extra_fields": {"cliente_id": cid, "user_id": uid, "err": str(exc)}},
                    )

            if chat_id:
                if not telegram_token:
                    stats["telegram_skipped_no_token"] += 1
                else:
                    text = subject + "\n\n" + body
                    if _send_telegram(telegram_token, chat_id, text):
                        stats["telegram_sent"] += 1
                        sent_any = True
                    else:
                        stats["telegram_failed"] += 1

            if sent_any:
                cache.set(dkey, 1, timeout=86400)

    return stats
