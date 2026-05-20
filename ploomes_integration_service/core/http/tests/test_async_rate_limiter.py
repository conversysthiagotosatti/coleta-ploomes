"""Testes do limitador de taxa (janela deslizante)."""

from __future__ import annotations

import asyncio
import time

import pytest

from core.http.async_rate_limiter import AsyncSlidingWindowRateLimiter
from core.http.ploomes_rate_limit import AsyncPloomesHttpRateLimiter


@pytest.mark.asyncio
async def test_sliding_window_blocks_over_limit() -> None:
    limiter = AsyncSlidingWindowRateLimiter(3, window_s=0.2)
    t0 = time.monotonic()
    for _ in range(3):
        await limiter.acquire()
    await limiter.acquire()
    elapsed = time.monotonic() - t0
    assert elapsed >= 0.15


@pytest.mark.asyncio
async def test_ploomes_cooldown_after_429() -> None:
    limiter = AsyncPloomesHttpRateLimiter(100, 2, cooldown_on_429_s=0.15)
    await limiter.on_rate_limited()
    t0 = time.monotonic()
    await limiter.acquire()
    assert time.monotonic() - t0 >= 0.1
