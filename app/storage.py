from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import delete, desc, func, insert, select, update
from sqlalchemy.engine import Connection, Engine

from app import db
from app.config import DATA_DIR, pilot_today
from app.models import LegalRef, Measure, MeasureUpdate

SEED_FILE = DATA_DIR / "measures.json"

_NEEDS_REVIEWER = ("Публиковать можно только карточку, подтверждённую проверяющим (юристом). "
                   "Сохраните её как черновик. Она появится в очереди на подтверждение.")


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

    def __init__(self, engine: Engine, seed_path: Path = SEED_FILE, *, require_approval: bool = False):
        self._engine = engine
        self._seed_path = seed_path
        self.require_approval = require_approval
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

    def needs_approval(self, measure: Measure) -> bool:
        # У учебных данных source_checked означает только сверку командой,
        # в том числе при открытии существующей демонстрационной базы в production.
        return self.require_approval and (
            not measure.pilot_approved or measure.is_demo
            or measure.verification != "source_checked" or not measure.verified_at
        )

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
        if not any(step.strip() for step in measure.how_to_apply):
            errors.append("Для публикации нужен хотя бы один шаг в инструкции «как оформить».")
        if not measure.short_description.strip() or not measure.amount_or_calc.strip():
            errors.append("Для публикации нужны описание меры и размер или принцип расчёта.")
        if measure.scope == "regional" and not any(region.strip() for region in measure.regions):
            errors.append("Для региональной меры нужно указать регион.")
        if (measure.rules.age_min is not None and measure.rules.age_max is not None
                and measure.rules.age_min > measure.rules.age_max):
            errors.append("Минимальный возраст превышает максимальный.")
        dates = {}
        for field in ("data_collected_at", "verified_at", "next_review_at"):
            value = getattr(measure, field)
            if not value and field != "data_collected_at":
                continue
            try:
                dt = date.fromisoformat(value)
                if dt.isoformat() != value:
                    raise ValueError
                dates[field] = dt
            except ValueError:
                errors.append(f"Поле {field} должно быть датой в формате ГГГГ-ММ-ДД.")
        today = pilot_today()
        if dates.get("verified_at", today) > today:
            errors.append("Дата проверки не может быть в будущем.")
        if dates.get("data_collected_at", date.min) > dates.get("verified_at", today):
            errors.append("Дата сбора сведений должна быть не позже даты проверки.")
        if dates.get("next_review_at", today) < today:
            errors.append("Срок проверки уже истёк. Проверьте карточку и укажите новую дату.")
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

    @staticmethod
    def _initial_refs(conn: Connection, incoming: list[LegalRef]) -> list[LegalRef]:
        """Для первой привязки можно использовать точную копию уже сверенной нормы.

        Переносится только ссылка, не решение эксперта по самой карточке.
        Отпечаток всё равно проверяется по сохранённому тексту при выдаче.
        """
        if not incoming:
            return []
        from app.engine import is_expired

        today = pilot_today()
        trusted = {}
        rows = conn.execute(select(db.measures.c.payload).where(db.measures.c.status == "published"))
        for row in rows:
            card = Measure(**row.payload)
            if card.legal_state != "ok" or is_expired(card, today):
                continue
            for ref in card.legal_refs:
                if ref.checked_fingerprint:
                    trusted[(ref.act_id, ref.article, ref.clause)] = ref
        return [
            trusted.get((ref.act_id, ref.article, ref.clause))
            or LegalRef(act_id=ref.act_id, article=ref.article, clause=ref.clause)
            for ref in incoming
        ]

    # --- запись ---

    def create(self, measure: Measure, note: str = "Создание карточки", actor: str = "editor",
               role: str = "admin") -> Measure:
        from app.legal import ACTS

        if self.require_approval or role == "editor":
            if measure.status == "published":
                raise NotAllowed(_NEEDS_REVIEWER)
            measure = measure.model_copy(update={"verification": "needs_expert", "verified_at": None})

        unknown = [r.act_id for r in measure.legal_refs if r.act_id not in ACTS]
        if unknown:
            raise ValueError(f"Неизвестный закон в привязке: {', '.join(unknown)}.")
        if measure.status == "published":
            self.validate_for_publish(measure)
        measure = measure.model_copy(update={
            "version": 1, "legal_state": "ok", "legal_note": None, "pilot_approved": False, "is_demo": True,
        })
        with self._engine.begin() as conn:
            if self._get(conn, measure.id):
                raise ValueError(f"Карточка с id '{measure.id}' уже существует.")
            measure.legal_refs = self._initial_refs(conn, measure.legal_refs)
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
            updates.pop("verification", None)
            if "rules" in updates:
                # Старые формы не передают дополнительные вопросы. Очистить их
                # можно явно через checks={}, остальные поля PATCH сохраняются.
                if updates["rules"] is None:
                    raise ValueError("Укажите условия подбора.")
                updates["rules"] = {**data["rules"], **updates["rules"]}
            if "legal_refs" in updates:
                if updates["legal_refs"] is None:
                    raise ValueError("Укажите список привязок к закону.")
                incoming = [LegalRef(**r) for r in updates["legal_refs"]]
                refs = (self._trusted_refs(incoming, existing.legal_refs) if existing.legal_refs
                        else self._initial_refs(conn, incoming))
                updates["legal_refs"] = [ref.model_dump() for ref in refs]
            # Продление срока также требует подтверждения. Прежний допуск относится
            # только к проверенному содержимому, даже при правке администратором.
            if any(k != "status" and data.get(k) != v for k, v in updates.items()):
                data.update(pilot_approved=False, is_demo=True)
                if self.require_approval or role == "editor":
                    updates.update(verification="needs_expert", verified_at=None)
                if self.require_approval and role == "admin" and existing.status == "published":
                    updates.setdefault("status", "draft")
            data.update(updates)
            data["version"] = existing.version + 1
            data["legal_state"] = existing.legal_state
            data["legal_note"] = existing.legal_note
            updated = Measure(**data)
            unknown = [r.act_id for r in updated.legal_refs if r.act_id not in ACTS]
            if unknown:
                raise ValueError(f"Неизвестный закон в привязке: {', '.join(unknown)}.")
            if updated.status == "published":
                if self.needs_approval(updated) or (role == "editor" and updated.verification != "source_checked"):
                    raise NotAllowed(_NEEDS_REVIEWER)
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
            if self.require_approval:
                # Старый текст может уже не соответствовать действующей редакции закона.
                data.update(status="draft", verification="needs_expert", verified_at=None)
            restored = Measure(**data)
            if restored.status == "published":
                self.validate_for_publish(restored)
            return self._save(conn, existing, restored, f"Откат к версии v{target_version}", actor, "rollback",
                              {"target_version": target_version})

    def set_legal_state(self, measure_id: str, state: str, note: Optional[str], refs: list[LegalRef],
                        *, expected_version: int) -> Measure:
        """Вызывается сверкой с законодательной базой."""
        with self._engine.begin() as conn:
            existing = self._get(conn, measure_id)
            if not existing:
                raise KeyError(measure_id)
            if expected_version != existing.version:
                raise VersionConflict("Карточка изменилась во время сверки. Повторите сверку.")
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
                    "verified_at": pilot_today().isoformat(), "version": existing.version + 1,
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
                "verified_at": pilot_today().isoformat(), "version": existing.version + 1,
                "status": "published" if publish else existing.status,
                "is_demo": False if for_pilot else existing.is_demo,
                "pilot_approved": for_pilot or existing.pilot_approved,
            })
            if self.require_approval or updated.status == "published":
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
