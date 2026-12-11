from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

DEMO_EDITOR_PIN = "detinashi2026"
APP_ENVS = {"demo", "production"}


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    editor_token_sha256: Optional[str]
    rate_limit_per_minute: int
    staff_token_ttl_days: int
    auth_failures_per_minute: int
    trusted_proxy_hops: int
    legal_fetch_timeout: float
    legal_max_staleness_days: int
    llm_api_key: Optional[str]
    llm_base_url: str
    llm_model: str

    @property
    def is_demo(self) -> bool:
        return self.app_env == "demo"


def load_settings() -> Settings:
    # Без явного APP_ENV сервис закрыт: демо-PIN и демо-адреса включаются только осознанно.
    app_env = os.getenv("APP_ENV", "production").lower()
    if app_env not in APP_ENVS:
        raise ValueError(f"APP_ENV должен быть одним из {sorted(APP_ENVS)}, получено: {app_env!r}")
    token_hash = os.getenv("EDITOR_TOKEN_SHA256")
    token_plain = os.getenv("EDITOR_TOKEN")
    if not token_hash and token_plain:
        token_hash = _sha256(token_plain)
    if not token_hash and app_env == "demo":
        # Демо-PIN работает только в демо-окружении; в production без токена кабинет закрыт.
        token_hash = _sha256(os.getenv("EDITOR_DEMO_PIN", DEMO_EDITOR_PIN))
    return Settings(
        app_env=app_env,
        database_url=os.getenv("DATABASE_URL", f"sqlite:///{DATA_DIR / 'navigator.db'}"),
        editor_token_sha256=token_hash.lower() if token_hash else None,
        rate_limit_per_minute=int(os.getenv("RATE_LIMIT_PER_MINUTE", "240")),
        staff_token_ttl_days=int(os.getenv("STAFF_TOKEN_TTL_DAYS", "90")),
        auth_failures_per_minute=int(os.getenv("AUTH_FAILURES_PER_MINUTE", "10")),
        trusted_proxy_hops=max(int(os.getenv("TRUSTED_PROXY_HOPS", "0")), 0),
        legal_fetch_timeout=float(os.getenv("LEGAL_FETCH_TIMEOUT", "30")),
        legal_max_staleness_days=int(os.getenv("LEGAL_MAX_STALENESS_DAYS", "7")),
        llm_api_key=os.getenv("LLM_API_KEY"),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://foundation-models.api.cloud.ru/v1"),
        llm_model=os.getenv("LLM_MODEL", "GigaChat/GigaChat-2-Max"),
    )
