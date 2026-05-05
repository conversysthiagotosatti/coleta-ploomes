"""Instância compartilhada do limitador de requisições HTTP ao Ploomes."""

from __future__ import annotations

from core.config.env import get_settings
from core.http.async_rate_limiter import AsyncSlidingWindowRateLimiter

_limiter: AsyncSlidingWindowRateLimiter | None = None
_limiter_max: float | None = None


def get_ploomes_http_rate_limiter() -> AsyncSlidingWindowRateLimiter:
    """Recria o limitador se ``PLOOMES_MAX_REQUESTS_PER_SECOND`` mudar."""
    global _limiter, _limiter_max
    m = float(get_settings().ploomes_max_requests_per_second)
    if _limiter is None or _limiter_max != m:
        _limiter = AsyncSlidingWindowRateLimiter(m)
        _limiter_max = m
    return _limiter
