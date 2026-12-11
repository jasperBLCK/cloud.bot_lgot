from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sys
import threading
import time
from collections import defaultdict, deque
from typing import Optional

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), camera=(), microphone=()",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


HSTS = "max-age=31536000; includeSubDomains"


def client_address(peer: Optional[str], forwarded_for: Optional[str], trusted_hops: int) -> str:
    """Адрес клиента для лимита запросов.

    X-Forwarded-For клиент может подделать, поэтому берём запись, которую дописал
    последний из `trusted_hops` своих прокси, а без прокси заголовок не читаем вовсе.
    """
    if trusted_hops > 0 and forwarded_for:
        chain = [part.strip() for part in forwarded_for.split(",") if part.strip()]
        if chain:
            return chain[max(len(chain) - trusted_hops, 0)]
    return peer or "unknown"


def token_matches(provided: Optional[str], expected_sha256: Optional[str]) -> bool:
    if not provided or not expected_sha256:
        return False
    digest = hashlib.sha256(provided.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, expected_sha256)


class SlidingWindowLimiter:
    """Лимит запросов на экземпляр приложения.

    Ключ живёт только в памяти и только минуту; на диск и в логи адреса не попадают.
    При нескольких репликах общий лимит ставится на балансировщике/API-шлюзе.
    """

    def __init__(self, limit: int, window_seconds: int = 60):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, now: Optional[float] = None) -> bool:
        now = now if now is not None else time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            if len(self._hits) > 20000:  # защита от разрастания
                for k in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
                    del self._hits[k]
            return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("navigator")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
