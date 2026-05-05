"""Retentativas assíncronas com backoff (alinhado ao padrão Conversys: 502/503/504)."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from typing import TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")

_RETRYABLE_STATUS = frozenset({408, 425, 429, 502, 503, 504})


def is_retryable_status(status_code: int | None) -> bool:
    if status_code is None:
        return True
    return status_code in _RETRYABLE_STATUS


async def async_retry(
    op: Callable[[], Awaitable[T]],
    *,
    attempts: int,
    base_delay_s: float = 1.0,
    max_delay_s: float = 30.0,
    retry_on: Callable[[BaseException], bool] | None = None,
    operation: str = "http_call",
) -> T:
    last_exc: BaseException | None = None
    for attempt in range(max(1, attempts)):
        try:
            return await op()
        except BaseException as exc:
            last_exc = exc
            should_retry = retry_on is None or retry_on(exc)
            if not should_retry or attempt >= attempts - 1:
                raise
            delay = min(max_delay_s, base_delay_s * (2**attempt))
            jitter = random.uniform(0, delay * 0.2)
            sleep_s = delay + jitter
            log.warning(
                "retry_scheduled",
                extra={
                    "extra_fields": {
                        "operation": operation,
                        "attempt": attempt + 1,
                        "sleep_s": round(sleep_s, 3),
                        "error": str(exc),
                    }
                },
            )
            await asyncio.sleep(sleep_s)
    assert last_exc is not None
    raise last_exc
