"""Rate limiting en memoria por cliente (ventana deslizante de 60 s)."""

from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_por_minuto: int):
        self.max = max_por_minuto
        self._eventos: dict[str, deque[float]] = defaultdict(deque)

    def permitir(self, cliente: str) -> bool:
        ahora = time.monotonic()
        cola = self._eventos[cliente]
        while cola and ahora - cola[0] > 60:
            cola.popleft()
        if len(cola) >= self.max:
            return False
        cola.append(ahora)
        return True
