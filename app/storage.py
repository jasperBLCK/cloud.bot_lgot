from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import delete, desc, func, insert, select, update
from sqlalchemy.engine import Connection, Engine

from app import db
from app.config import DATA_DIR
from app.models import LegalRef, Measure, MeasureUpdate

SEED_FILE = DATA_DIR / "measures.json"

# Правка этих полей меняет смысл карточки — привязку к редакции закона нужно подтвердить заново.
_SERVICE_FIELDS = {"expected_version"}


# Поля, которые редактор может менять, не отправляя карточку на повторную проверку юристом.
_NON_CONTENT_FIELDS = {"status", "next_review_at"}
_NEEDS_REVIEWER = ("Публиковать можно только карточку, подтверждённую проверяющим (юристом). "
                   "Сохраните её как черновик — она появится в очереди на подтверждение.")


class NotAllowed(Exception):
    """Действие не разрешено роли сотрудника."""


class VersionConflict(Exception):
    """Карточку успел изменить другой редактор."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MeasureStore:
    """Хранилище карточек в SQL (SQLite локально, PostgreSQL в облаке).

    Состояния в памяти процесса нет: несколько реплик приложения работают с одной базой.
    Каждое изменение — одна транзакция: новая версия + ревизия + запись в журнале.
    """

    def __init__(self, engine: Engine, seed_path: Path = SEED_FILE):
        self._engine = engine
        self._seed_path = seed_path
        with self._engine.begin() as conn:
            if conn.execute(select(func.count()).select_from(db.measures)).scalar_one() == 0:
                self._load_seed(conn)

    # --- служебное ---

    def _load_seed(self, conn: Connection) -> None:
        for item in json.loads(self._seed_path.read_text(encoding="utf-8")):
            m = Measure(**item)
            self._insert(conn, m, "Начальная версия")

    def _insert(self, conn: Connection, m: Measure, note: str) -> None:
        conn.execute(
            insert(db.measures).values(
                id=m.id, status=m.status, version=m.version, payload=m.model_dump(), updated_at=_now()
            )
        )
        self._add_revision(conn, m, note)

    @staticmethod
    def _add_revision(conn: Connection, m: Measure, note: str) -> None:
        conn.execute(
            insert(db.measure_revisions).values(
                measure_id=m.id, version=m.version, saved_at=_now(), editor=m.editor, note=note,
                snapshot=m.model_dump(),
            )
        )

    @staticmethod
    def _audit(conn: Connection, actor: str, action: str, measure_id: Optional[str], details: Optional[dict] = None):
        conn.execute(
            insert(db.audit_log).values(at=_now(), actor=actor, action=action, measure_id=measure_id, details=details)
        )

    def record_audit(self, actor: str, action: str, details: Optional[dict] = None) -> None:
        with self._engine.begin() as conn:
            self._audit(conn, actor, action, None, details)

    def _save(self, conn: Connection, old: Measure, new: Measure, note: str, actor: str, action: str,
              details: Optional[dict] = None) -> Measure:
        # Optimistic locking: UPDATE проходит только если версию никто не поменял.
        result = conn.execute(
            update(db.measures)
            .where(db.measures.c.id == old.id, db.measures.c.version == old.version)
            .values(status=new.status, version=new.version, payload=new.model_dump(), updated_at=_now())
        )
        if result.rowcount != 1:
            raise VersionConflict(
                f"Карточку '{old.id}' только что изменил другой редактор. Обновите страницу и повторите правку."
            )
        self._add_revision(conn, new, note)
        self._audit(conn, actor, action, old.id, {"version": new.version, **(details or {})})
        return new

    @staticmethod
    def _get(conn: Connection, measure_id: str) -> Optional[Measure]:
        row = conn.execute(select(db.measures.c.payload).where(db.measures.c.id == measure_id)).first()
        return Measure(**row[0]) if row else None

    # --- чтение ---

    def ping(self) -> bool:
        with self._engine.connect() as conn:
            conn.execute(select(1))
        return True

    def list_all(self) -> list[Measure]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(db.measures.c.payload).order_by(db.measures.c.id)).all()
        return [Measure(**r[0]) for r in rows]

    def get(self, measure_id: str) -> Optional[Measure]:
        with self._engine.connect() as conn:
            return self._get(conn, measure_id)

    def ruleset_version(self) -> str:
        """Меняется при любой правке базы — по нему видно, на каких данных получен ответ."""
        with self._engine.connect() as conn:
            total, versions = conn.execute(
                select(func.count(), func.coalesce(func.sum(db.measures.c.version), 0))
            ).one()
        return f"{total}.{versions}"

    def get_history(self, measure_id: str) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(db.measure_revisions)
                .where(db.measure_revisions.c.measure_id == measure_id)
                .order_by(db.measure_revisions.c.version)
            ).mappings().all()
        return [
            {"version": r["version"], "saved_at": r["saved_at"].isoformat(), "editor": r["editor"],
             "note": r["note"], "snapshot": r["snapshot"]}
            for r in rows
        ]

    def audit_log(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._engine.connect() as conn:
            rows = conn.execute(select(db.audit_log).order_by(desc(db.audit_log.c.id)).limit(limit)).mappings().all()
        return [
            {"at": r["at"].isoformat(), "actor": r["actor"], "action": r["action"],
             "measure_id": r["measure_id"], "details": r["details"]}
            for r in rows
        ]

    # --- правила публикации ---

    @staticmethod
    def validate_for_publish(measure: Measure) -> None:
        errors: list[str] = []
        if not measure.official_source or not measure.official_source.url.startswith(("http://", "https://")):
            errors.append("Для публикации требуется валидная ссылка на официальный источник (https://...).")
        if not measure.verified_at:
            errors.append("Для публикации требуется дата экспертной проверки (verified_at).")
        if not measure.next_review_at:
            errors.append("Для публикации требуется срок следующей проверки (next_review_at).")
        if not measure.editor or len(measure.editor.strip()) < 2:
            errors.append("Для публикации требуется указать ответственного редактора.")
        if not measure.how_to_apply:
            errors.append("Для публикации нужен хотя бы один шаг в инструкции «как оформить».")
        if measure.scope == "regional" and not measure.regions:
            errors.append("Для региональной меры нужно указать регион.")
        for field in ("verified_at", "next_review_at"):
            value = getattr(measure, field)
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    errors.append(f"Поле {field} должно быть датой в формате ГГГГ-ММ-ДД.")
        from app.citations import publication_problems

        errors += publication_problems(measure)
        if errors:
            raise ValueError(" ".join(errors))

    @staticmethod
    def _trusted_refs(incoming: list[LegalRef], current: list[LegalRef]) -> list[LegalRef]:
        """Отпечатки и даты редакций ставит только сверка с порталом, а не клиент.

        Для уже известных привязок сохраняем проверенные значения; новая привязка
        остаётся без отпечатка, пока сверка не зафиксирует текст статьи.
        """
        known = {(r.act_id, r.article): r for r in current}
        return [
            (known.get((r.act_id, r.article)) or LegalRef(act_id=r.act_id, article=r.article))
            .model_copy(update={"clause": r.clause})
            for r in incoming
        ]

    # --- запись ---

    def create(self, measure: Measure, note: str = "Создание карточки", actor: str = "editor",
               role: str = "admin") -> Measure:
        from app.legal import ACTS

        if role == "editor":
            if measure.status == "published":
                raise NotAllowed(_NEEDS_REVIEWER)
            measure = measure.model_copy(update={"verification": "needs_expert"})

        unknown = [r.act_id for r in measure.legal_refs if r.act_id not in ACTS]
        if unknown:
            raise ValueError(f"Неизвестный закон в привязке: {', '.join(unknown)}.")
        if measure.status == "published":
            self.validate_for_publish(measure)
        measure = measure.model_copy(update={
            "version": 1, "legal_state": "ok", "legal_note": None, "pilot_approved": False, "is_demo": True,
            "legal_refs": self._trusted_refs(measure.legal_refs, []),
        })
        with self._engine.begin() as conn:
            if self._get(conn, measure.id):
                raise ValueError(f"Карточка с id '{measure.id}' уже существует.")
            self._insert(conn, measure, note)
            self._audit(conn, actor, "create", measure.id, {"status": measure.status})
        return measure

    def update(self, measure_id: str, patch: MeasureUpdate, note: str = "Обновление карточки",
               actor: str = "editor", role: str = "admin") -> Measure:
        from app.legal import ACTS

        updates = patch.model_dump(exclude_unset=True)
        expected = updates.pop("expected_version", None)
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            if expected is not None and expected != existing.version:
                raise VersionConflict(
                    f"Карточка уже изменена (у вас версия v{expected}, актуальная v{existing.version}). "
                    "Обновите страницу, чтобы не затереть чужие правки."
                )
            data = existing.model_dump()
            if role == "editor":
                updates.pop("verification", None)
                content_changed = any(
                    k not in _NON_CONTENT_FIELDS and data.get(k) != v for k, v in updates.items()
                )
                if content_changed:
                    updates["verification"] = "needs_expert"
                publishing = updates.get("status", existing.status) == "published"
                if publishing and (content_changed or existing.verification != "source_checked"):
                    raise NotAllowed(_NEEDS_REVIEWER)
            if any(k != "status" and data.get(k) != v for k, v in updates.items()):
                data.update(pilot_approved=False, is_demo=True)
            data.update(updates)
            data["version"] = existing.version + 1
            data["legal_state"] = existing.legal_state
            data["legal_note"] = existing.legal_note
            data["legal_refs"] = self._trusted_refs(
                [LegalRef(**r) if isinstance(r, dict) else r for r in data["legal_refs"]], existing.legal_refs
            )
            updated = Measure(**data)
            unknown = [r.act_id for r in updated.legal_refs if r.act_id not in ACTS]
            if unknown:
                raise ValueError(f"Неизвестный закон в привязке: {', '.join(unknown)}.")
            if updated.status == "published":
                self.validate_for_publish(updated)
            return self._save(conn, existing, updated, note, actor, "update", {"fields": sorted(updates)})

    def rollback(self, measure_id: str, target_version: int, editor: str = "Редактор фонда",
                 actor: str = "editor") -> Measure:
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            row = conn.execute(
                select(db.measure_revisions.c.snapshot).where(
                    db.measure_revisions.c.measure_id == measure_id,
                    db.measure_revisions.c.version == target_version,
                )
            ).first()
            if not row:
                raise KeyError(f"Версия {target_version} не найдена для карточки '{measure_id}'.")
            data = dict(row[0])
            data["version"] = existing.version + 1
            data["editor"] = editor
            data.update(pilot_approved=False, is_demo=True)
            # Откат возвращает текст карточки, но не отменяет факт изменения закона.
            data["legal_state"] = existing.legal_state
            data["legal_note"] = existing.legal_note
            data["legal_refs"] = self._trusted_refs(
                [LegalRef(**r) for r in data.get("legal_refs", [])], existing.legal_refs
            )
            restored = Measure(**data)
            if restored.status == "published":
                self.validate_for_publish(restored)
            return self._save(conn, existing, restored, f"Откат к версии v{target_version}", actor, "rollback",
                              {"target_version": target_version})

    def set_legal_state(self, measure_id: str, state: str, note: Optional[str], refs: list[LegalRef]) -> Measure:
        """Вызывается сверкой с законодательной базой."""
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(measure_id)
            updated = existing.model_copy(
                update={"legal_state": state, "legal_note": note, "legal_refs": refs, "version": existing.version + 1}
            )
            action = "legal_hold" if state != "ok" else "legal_ok"
            label = "Сверка с законом: карточка снята с показа" if state != "ok" else "Сверка с законом: без изменений"
            return self._save(conn, existing, updated, label, "legal-sync", action, {"state": state, "note": note})

    def confirm_legal(self, measure_id: str, refs: list[LegalRef], editor: str,
                      expected_version: Optional[int] = None, actor: str = "editor") -> Measure:
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            if expected_version is not None and expected_version != existing.version:
                raise VersionConflict("Карточка изменилась, пока вы её проверяли. Обновите страницу.")
            updated = existing.model_copy(
                update={
                    "legal_state": "ok", "legal_note": None, "legal_refs": refs, "editor": editor,
                    "verified_at": _now().date().isoformat(), "version": existing.version + 1,
                }
            )
            return self._save(conn, existing, updated, "Редактор подтвердил соответствие действующей редакции",
                              actor, "legal_confirm")

    def approve(self, measure_id: str, reviewer_name: str, expected_version: Optional[int] = None,
                publish: bool = False, actor: str = "reviewer", *, for_pilot: bool = False) -> Measure:
        """Проверяющий подтвердил карточку по первоисточнику (и при желании сразу публикует)."""
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            if expected_version is not None and expected_version != existing.version:
                raise VersionConflict("Карточка изменилась, пока вы её проверяли. Обновите страницу.")
            if existing.legal_state != "ok":
                raise ValueError("Сначала разберите изменение закона-источника по этой карточке.")
            if for_pilot and expected_version is None:
                raise ValueError("Для допуска в пилот укажите проверенную версию.")
            updated = existing.model_copy(update={
                "verification": "source_checked", "editor": reviewer_name,
                "verified_at": _now().date().isoformat(), "version": existing.version + 1,
                "status": "published" if publish else existing.status,
                "is_demo": False if for_pilot else existing.is_demo,
                "pilot_approved": for_pilot or existing.pilot_approved,
            })
            if updated.status == "published":
                self.validate_for_publish(updated)
            return self._save(conn, existing, updated, "Проверяющий подтвердил карточку по первоисточнику",
                              actor, "approve", {"published": updated.status == "published", "for_pilot": for_pilot})

    def reset_to_seed(self, actor: str = "editor") -> list[Measure]:
        with self._engine.begin() as conn:
            conn.execute(delete(db.measure_revisions))
            conn.execute(delete(db.measures))
            self._load_seed(conn)
            self._audit(conn, actor, "reset_to_seed", None)
        return self.list_all()
