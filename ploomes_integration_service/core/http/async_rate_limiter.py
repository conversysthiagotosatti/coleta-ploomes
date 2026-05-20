"""Limitador assíncrono de taxa (janela deslizante configurável)."""

from __future__ import annotations

import asyncio
import time
from collections import deque


class AsyncSlidingWindowRateLimiter:
    """
    Garante no máximo ``max_requests`` operações na janela contínua de ``window_s`` segundos.
    Usado para não exceder limites da API Ploomes ao somar requisições paralelas.
    """

    def __init__(self, max_requests: float, *, window_s: float = 1.0) -> None:
        self.max_requests = max(0.01, float(max_requests))
        self._window_s = max(0.1, float(window_s))
        self._lock = asyncio.Lock()
        self._timestamps: deque[float] = deque()

    async def acquire(self) -> None:
        """Aguarda até haver vaga na janela e registra este instante."""
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and self._timestamps[0] <= now - self._window_s:
                    self._timestamps.popleft()
                if len(self._timestamps) < self.max_requests:
                    self._timestamps.append(now)
                    return
                wait_s = self._window_s - (now - self._timestamps[0]) + 0.001
            await asyncio.sleep(max(wait_s, 0.0))
