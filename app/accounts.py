"""Личные учётные записи сотрудников фонда и роли.

editor   — готовит и правит карточки, но не публикует непроверенное;
reviewer — юрист/эксперт: подтверждает карточку по первоисточнику и публикует;
admin    — то же плюс управление учётными записями.

Ключ доступа выдаётся один раз при создании; в базе хранится только его SHA-256.
Ключ действует ограниченный срок (STAFF_TOKEN_TTL_DAYS), после чего администратор выпускает новый.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import insert, select, update
from sqlalchemy.engine import Engine

from app import db

ROLES = ("editor", "reviewer", "admin")
_LOGIN = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")


@dataclass(frozen=True)
class Principal:
    login: str
    name: str
    role: str

    def at_least(self, role: str) -> bool:
        return ROLES.index(self.role) >= ROLES.index(role)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class StaffDirectory:
    def __init__(self, engine: Engine, token_ttl_days: int = 90) -> None:
        self._engine = engine
        self._ttl = timedelta(days=token_ttl_days) if token_ttl_days > 0 else None

    def _expiry(self) -> Optional[datetime]:
        return datetime.now(timezone.utc) + self._ttl if self._ttl else None

    @staticmethod
    def _expired(expires_at: Optional[datetime]) -> bool:
        if expires_at is None:
            return False
        if expires_at.tzinfo is None:  # SQLite возвращает время без зоны
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= datetime.now(timezone.utc)

    def find_by_token(self, token: Optional[str]) -> Optional[Principal]:
        if not token:
            return None
        # Поиск по уникальному индексу хэша: сравнение строк с секретом в Python не выполняется.
        with self._engine.connect() as conn:
            row = conn.execute(
                select(db.staff).where(db.staff.c.token_sha256 == _hash(token), db.staff.c.active.is_(True))
            ).mappings().first()
        if not row or self._expired(row["expires_at"]):
            return None
        return Principal(row["login"], row["name"], row["role"])

    def list(self) -> list[dict]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(db.staff).order_by(db.staff.c.login)).mappings().all()
        return [
            {"login": r["login"], "name": r["name"], "role": r["role"], "active": r["active"],
             "created_at": r["created_at"].isoformat(),
             "expires_at": r["expires_at"].isoformat() if r["expires_at"] else None,
             "expired": self._expired(r["expires_at"])}
            for r in rows
        ]

    def create(self, login: str, name: str, role: str) -> str:
        """Создаёт учётную запись и возвращает ключ — показать его можно только сейчас."""
        if not _LOGIN.match(login):
            raise ValueError("Логин: 3–40 символов, латиница в нижнем регистре, цифры, точка, дефис.")
        if role not in ROLES:
            raise ValueError(f"Роль должна быть одной из: {', '.join(ROLES)}.")
        if not name.strip():
            raise ValueError("Укажите имя сотрудника.")
        token = secrets.token_urlsafe(32)
        with self._engine.begin() as conn:
            if conn.execute(select(db.staff.c.login).where(db.staff.c.login == login)).first():
                raise ValueError(f"Учётная запись '{login}' уже существует.")
            conn.execute(insert(db.staff).values(
                login=login, name=name.strip()[:120], role=role, token_sha256=_hash(token), active=True,
                created_at=datetime.now(timezone.utc), expires_at=self._expiry(),
            ))
        return token

    def rotate(self, login: str) -> Optional[str]:
        """Перевыпуск ключа: старый перестаёт работать сразу, срок действия отсчитывается заново."""
        token = secrets.token_urlsafe(32)
        with self._engine.begin() as conn:
            changed = conn.execute(
                update(db.staff).where(db.staff.c.login == login, db.staff.c.active.is_(True))
                .values(token_sha256=_hash(token), expires_at=self._expiry())
            ).rowcount
        return token if changed else None

    def deactivate(self, login: str) -> bool:
        with self._engine.begin() as conn:
            return bool(conn.execute(
                update(db.staff).where(db.staff.c.login == login, db.staff.c.active.is_(True)).values(active=False)
            ).rowcount)
