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
    ploomes_api_key: str
    ploomes_activities_path: str
    request_timeout: float
    retry_attempts: int
    page_size: int
    max_concurrent_requests: int
    ploomes_max_requests_per_second: float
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
        ploomes_api_key=os.environ.get("PLOOMES_API_KEY", ""),
        ploomes_activities_path=os.environ.get("PLOOMES_ACTIVITIES_PATH", "InteractionRecords"),
        request_timeout=_env_float("REQUEST_TIMEOUT", 60.0),
        retry_attempts=_env_int("RETRY_ATTEMPTS", 3),
        page_size=_env_int("PLOOMES_PAGE_SIZE", 100),
        max_concurrent_requests=_env_int("MAX_CONCURRENT_REQUESTS", 4),
        ploomes_max_requests_per_second=min(
            100.0,
            max(0.1, _env_float("PLOOMES_MAX_REQUESTS_PER_SECOND", 100.0)),
        ),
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
