"""Instância compartilhada do limitador de requisições HTTP ao Ploomes."""

from __future__ import annotations

import asyncio
import logging
import time

from core.config.env import get_settings
from core.http.async_rate_limiter import AsyncSlidingWindowRateLimiter

log = logging.getLogger(__name__)


class AsyncPloomesHttpRateLimiter:
    """
    Limite por minuto (API s06: 120/min) + rajada + intervalo mínimo + pausa após HTTP 429.
    """

    def __init__(
        self,
        per_minute: float,
        burst_per_second: float,
        *,
        cooldown_on_429_s: float,
    ) -> None:
        self._per_minute = AsyncSlidingWindowRateLimiter(per_minute, window_s=60.0)
        self._burst = AsyncSlidingWindowRateLimiter(burst_per_second, window_s=1.0)
        self._cooldown_on_429_s = max(5.0, float(cooldown_on_429_s))
        self._min_gap_s = 60.0 / max(1.0, per_minute)
        self._cooldown_until = 0.0
        self._last_acquire_at = 0.0
        self._lock = asyncio.Lock()

    async def on_rate_limited(self) -> None:
        """Pausa todas as requisições após HTTP 429 (janela da API reinicia)."""
        async with self._lock:
            until = time.monotonic() + self._cooldown_on_429_s
            if until > self._cooldown_until:
                self._cooldown_until = until
                log.warning(
                    "ploomes_rate_limit_cooldown",
                    extra={
                        "extra_fields": {
                            "pause_s": round(self._cooldown_on_429_s, 1),
                        }
                    },
                )

    async def _wait_cooldown(self) -> None:
        while True:
            remaining = self._cooldown_until - time.monotonic()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, 5.0))

    async def acquire(self) -> None:
        await self._wait_cooldown()
        await self._per_minute.acquire()
        await self._burst.acquire()
        async with self._lock:
            now = time.monotonic()
            gap = self._min_gap_s - (now - self._last_acquire_at)
            if gap > 0:
                await asyncio.sleep(gap)
            self._last_acquire_at = time.monotonic()


_limiter: AsyncPloomesHttpRateLimiter | None = None
_limiter_key: tuple[float, float, float] | None = None


def get_ploomes_http_rate_limiter() -> AsyncPloomesHttpRateLimiter:
    """Recria o limitador se variáveis de ambiente mudarem."""
    global _limiter, _limiter_key
    env = get_settings()
    burst = min(
        env.ploomes_burst_requests_per_second,
        max(0.5, env.ploomes_max_requests_per_minute / 60.0 * 0.9),
    )
    key = (
        env.ploomes_max_requests_per_minute,
        burst,
        env.ploomes_rate_limit_cooldown_on_429_s,
    )
    if _limiter is None or _limiter_key != key:
        _limiter = AsyncPloomesHttpRateLimiter(
            key[0],
            key[1],
            cooldown_on_429_s=key[2],
        )
        _limiter_key = key
    return _limiter
