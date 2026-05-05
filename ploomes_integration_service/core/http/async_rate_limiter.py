"""Limitador assíncrono de taxa (janela deslizante de 1 segundo)."""

from __future__ import annotations

import asyncio
import time
from collections import deque


class AsyncSlidingWindowRateLimiter:
    """
    Garante no máximo ``max_per_second`` operações por segundo (janela contínua de 1s).
    Usado para não exceder limites da API Ploomes ao somar requisições paralelas.
    """

    def __init__(self, max_per_second: float) -> None:
        self.max_per_second = max(0.01, float(max_per_second))
        self._window_s = 1.0
        self._lock = asyncio.Lock()
        self._timestamps: deque[float] = deque()

    async def acquire(self) -> None:
        """Aguarda até haver “vaga” dentro da janela e registra este instante."""
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and self._timestamps[0] <= now - self._window_s:
                    self._timestamps.popleft()
                if len(self._timestamps) < self.max_per_second:
                    self._timestamps.append(now)
                    return
                wait_s = self._window_s - (now - self._timestamps[0]) + 0.001
            await asyncio.sleep(max(wait_s, 0.0))
