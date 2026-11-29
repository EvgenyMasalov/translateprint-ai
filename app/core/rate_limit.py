"""Лимитер дорогих AI-вызовов (защита платного ключа от перерасхода).

Счётчики хранятся в памяти процесса. Для текущей схемы запуска (uvicorn в одном
воркере) этого достаточно; при переходе на несколько воркеров или инстансов
нужен общий стор (Redis) — меняется только реализация `SlidingWindowLimiter`,
интерфейс `check_ai_rate_limit()` остаётся прежним.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Deque

from fastapi import HTTPException, status

from app.core.config import settings

WINDOW_SECONDS = 60
# Порог, после которого подчищаются устаревшие ключи (иначе словарь растёт
# вместе с числом пользователей и никогда не освобождается).
MAX_TRACKED_KEYS = 10_000


class SlidingWindowLimiter:
    """Скользящее окно: не более `limit` попыток за `window_seconds` на ключ."""

    def __init__(self, window_seconds: int = WINDOW_SECONDS) -> None:
        self._window = window_seconds
        self._hits: dict[str, Deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int) -> None:
        now = time.monotonic()
        cutoff = now - self._window

        with self._lock:
            if len(self._hits) > MAX_TRACKED_KEYS:
                stale = [k for k, bucket in self._hits.items() if not bucket or bucket[-1] <= cutoff]
                for stale_key in stale:
                    del self._hits[stale_key]

            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(self._window - (now - bucket[0])) + 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=(
                        f"Rate limit exceeded: не более {limit} AI-запросов в минуту. "
                        f"Повторите через {retry_after} с."
                    ),
                    headers={"Retry-After": str(retry_after)},
                )

            bucket.append(now)

    def reset(self) -> None:
        """Сброс состояния (используется тестами)."""
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def check_ai_rate_limit(user_id: str) -> None:
    """Регистрирует AI-вызов пользователя; при превышении лимита — HTTP 429."""
    limit = max(1, settings.AI_RATE_LIMIT_PER_MINUTE)
    limiter.hit(f"ai:{user_id}", limit)
