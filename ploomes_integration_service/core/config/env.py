"""Carrega variáveis de ambiente (.env) com defaults seguros para o serviço."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _env_float(key: str, default: float) -> float:
    raw = os.environ.get(key)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _env_int(key: str, default: int) -> int:
    raw = os.environ.get(key)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _ploomes_max_requests_per_minute() -> float:
    """
    Limite da API Ploomes (ex.: s06): 120 requisições por minuto.
    Default 110 para margem. ``PLOOMES_MAX_REQUESTS_PER_SECOND`` legado (>10) é ignorado.
    """
    raw_min = os.environ.get("PLOOMES_MAX_REQUESTS_PER_MINUTE")
    if raw_min is not None and str(raw_min).strip() != "":
        return min(120.0, max(1.0, float(raw_min)))
    legacy = os.environ.get("PLOOMES_MAX_REQUESTS_PER_SECOND")
    if legacy is not None and str(legacy).strip() != "":
        per_second = float(legacy)
        if per_second > 10.0:
            return 90.0
        return min(120.0, max(1.0, per_second * 60.0))
    return 90.0


def _ploomes_burst_requests_per_second() -> float:
    """Rajada máxima por segundo (derivada do limite por minuto se não definida)."""
    per_min = _ploomes_max_requests_per_minute()
    derived = max(0.5, per_min / 60.0 * 0.85)
    raw = os.environ.get("PLOOMES_BURST_REQUESTS_PER_SECOND")
    if raw is not None and str(raw).strip() != "":
        return min(derived, min(10.0, max(0.5, float(raw))))
    return derived


def _ploomes_rate_limit_cooldown_on_429_s() -> float:
    raw = os.environ.get("PLOOMES_RATE_LIMIT_COOLDOWN_ON_429_SECONDS")
    if raw is not None and str(raw).strip() != "":
        return min(120.0, max(10.0, float(raw)))
    return 65.0


def _env_int_optional(key: str) -> int | None:
    raw = os.environ.get(key)
    if raw is None or str(raw).strip() == "":
        return None
    return int(raw)


def _conversys_postgres_password() -> str:
    return (
        (os.environ.get("CONVERSYS_POSTGRES_PASSWORD") or os.environ.get("POSTGRES_PASSWORD") or "")
        .strip()
    )


@dataclass(frozen=True)
class ServiceEnv:
    ploomes_api_url: str
    ploomes_contacts_api_url: str
    ploomes_fields_api_url: str
    ploomes_deals_api_url: str
    ploomes_api_key: str
    ploomes_activities_path: str
    request_timeout: float
    retry_attempts: int
    page_size: int
    max_concurrent_requests: int
    ploomes_max_requests_per_minute: float
    ploomes_burst_requests_per_second: float
    ploomes_rate_limit_cooldown_on_429_s: float
    sync_api_key: str
    default_tenant_slug: str
    scheduler_interval_seconds: int
    celery_broker_url: str
    celery_task_always_eager: bool
    enable_prometheus: bool
    conversys_deals_ingest_url: str
    conversys_deals_ingest_token: str
    conversys_deals_cliente_id: int | None
    conversys_postgres_db: str
    conversys_postgres_user: str
    conversys_postgres_password: str
    conversys_postgres_host: str
    conversys_postgres_port: int


@lru_cache
def get_settings() -> ServiceEnv:
    return ServiceEnv(
        ploomes_api_url=os.environ.get("PLOOMES_API_URL", "https://api2.ploomes.com").rstrip("/"),
        ploomes_contacts_api_url=os.environ.get(
            "PLOOMES_CONTACTS_API_URL",
            "https://api2-s06-public.ploomes.com",
        ).rstrip("/"),
        ploomes_fields_api_url=os.environ.get(
            "PLOOMES_FIELDS_API_URL",
            os.environ.get("PLOOMES_CONTACTS_API_URL", "https://api2-s06-public.ploomes.com"),
        ).rstrip("/"),
        ploomes_deals_api_url=os.environ.get(
            "PLOOMES_DEALS_API_URL",
            os.environ.get("PLOOMES_CONTACTS_API_URL", "https://api2-s06-public.ploomes.com"),
        ).rstrip("/"),
        ploomes_api_key=os.environ.get("PLOOMES_API_KEY", ""),
        ploomes_activities_path=os.environ.get("PLOOMES_ACTIVITIES_PATH", "InteractionRecords"),
        request_timeout=_env_float("REQUEST_TIMEOUT", 60.0),
        retry_attempts=_env_int("RETRY_ATTEMPTS", 3),
        page_size=_env_int("PLOOMES_PAGE_SIZE", 100),
        max_concurrent_requests=_env_int("MAX_CONCURRENT_REQUESTS", 4),
        ploomes_max_requests_per_minute=_ploomes_max_requests_per_minute(),
        ploomes_burst_requests_per_second=_ploomes_burst_requests_per_second(),
        ploomes_rate_limit_cooldown_on_429_s=_ploomes_rate_limit_cooldown_on_429_s(),
        sync_api_key=os.environ.get("SYNC_API_KEY", ""),
        default_tenant_slug=os.environ.get("DEFAULT_TENANT_SLUG", "default"),
        scheduler_interval_seconds=_env_int("SCHEDULER_INTERVAL_SECONDS", 900),
        celery_broker_url=os.environ.get("CELERY_BROKER_URL", "redis://localhost:6379/0"),
        celery_task_always_eager=_env_bool("CELERY_TASK_ALWAYS_EAGER", True),
        enable_prometheus=_env_bool("ENABLE_PROMETHEUS", False),
        conversys_deals_ingest_url=os.environ.get("CONVERSYS_DEALS_INGEST_URL", "").strip(),
        conversys_deals_ingest_token=os.environ.get("CONVERSYS_DEALS_INGEST_TOKEN", "").strip(),
        conversys_deals_cliente_id=_env_int_optional("CONVERSYS_DEALS_CLIENTE_ID"),
        conversys_postgres_db=os.environ.get("CONVERSYS_POSTGRES_DB", "").strip(),
        conversys_postgres_user=(os.environ.get("CONVERSYS_POSTGRES_USER") or "postgres").strip(),
        conversys_postgres_password=_conversys_postgres_password(),
        conversys_postgres_host=(os.environ.get("CONVERSYS_POSTGRES_HOST") or "localhost").strip(),
        conversys_postgres_port=_env_int("CONVERSYS_POSTGRES_PORT", 5432),
    )
