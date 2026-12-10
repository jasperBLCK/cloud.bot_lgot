from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.models import Measure, MeasureUpdate

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SEED_FILE = DATA_DIR / "measures.json"
RUNTIME_FILE = DATA_DIR / "runtime_state.json"


class MeasureStore:
    def __init__(self, seed_path: Path = SEED_FILE, runtime_path: Path = RUNTIME_FILE):
        self._seed_path = seed_path
        self._runtime_path = runtime_path
        self._lock = threading.RLock()
        self._measures: dict[str, Measure] = {}
        self._history: dict[str, list[dict[str, Any]]] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            if self._runtime_path.exists():
                raw = json.loads(self._runtime_path.read_text(encoding="utf-8"))
                self._measures = {m["id"]: Measure(**m) for m in raw.get("measures", [])}
                self._history = raw.get("history", {})
            else:
                self._load_seed()

    def _load_seed(self) -> None:
        raw_list = json.loads(self._seed_path.read_text(encoding="utf-8"))
        self._measures = {item["id"]: Measure(**item) for item in raw_list}
        self._history = {
            m_id: [
                {
                    "version": m.version,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "editor": m.editor,
                    "note": "Начальная версия",
                    "snapshot": m.model_dump(),
                }
            ]
            for m_id, m in self._measures.items()
        }

    def _persist(self) -> None:
        self._runtime_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "measures": [m.model_dump() for m in self._measures.values()],
            "history": self._history,
        }
        self._runtime_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def reset_to_seed(self) -> list[Measure]:
        with self._lock:
            if self._runtime_path.exists():
                self._runtime_path.unlink()
            self._load_seed()
            self._persist()
            return self.list_all()

    def list_all(self) -> list[Measure]:
        with self._lock:
            return list(self._measures.values())

    def get(self, measure_id: str) -> Optional[Measure]:
        with self._lock:
            return self._measures.get(measure_id)

    def get_history(self, measure_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history.get(measure_id, []))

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
        if errors:
            raise ValueError(" ".join(errors))

    def create(self, measure: Measure, note: str = "Создание карточки") -> Measure:
        with self._lock:
            if measure.id in self._measures:
                raise ValueError(f"Карточка с id '{measure.id}' уже существует.")
            if measure.status == "published":
                self.validate_for_publish(measure)
            measure.version = 1
            self._measures[measure.id] = measure
            self._history[measure.id] = [
                {
                    "version": 1,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "editor": measure.editor,
                    "note": note,
                    "snapshot": measure.model_dump(),
                }
            ]
            self._persist()
            return measure

    def update(self, measure_id: str, patch: MeasureUpdate, note: str = "Обновление карточки") -> Measure:
        with self._lock:
            existing = self._measures.get(measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            data = existing.model_dump()
            updates = patch.model_dump(exclude_unset=True)
            data.update(updates)
            data["version"] = existing.version + 1
            updated = Measure(**data)
            if updated.status == "published":
                self.validate_for_publish(updated)
            self._measures[measure_id] = updated
            self._history.setdefault(measure_id, []).append(
                {
                    "version": updated.version,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "editor": updated.editor,
                    "note": note,
                    "snapshot": updated.model_dump(),
                }
            )
            self._persist()
            return updated

    def rollback(self, measure_id: str, target_version: int, editor: str = "Редактор фонда") -> Measure:
        with self._lock:
            existing = self._measures.get(measure_id)
            if not existing:
                raise KeyError(f"Карточка '{measure_id}' не найдена.")
            revisions = self._history.get(measure_id, [])
            target = next((r for r in revisions if r["version"] == target_version), None)
            if not target:
                raise KeyError(f"Версия {target_version} не найдена для карточки '{measure_id}'.")
            restored_data = dict(target["snapshot"])
            restored_data["version"] = existing.version + 1
            restored_data["editor"] = editor
            restored = Measure(**restored_data)
            if restored.status == "published":
                self.validate_for_publish(restored)
            self._measures[measure_id] = restored
            revisions.append(
                {
                    "version": restored.version,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "editor": editor,
                    "note": f"Откат к версии v{target_version}",
                    "snapshot": restored.model_dump(),
                }
            )
            self._persist()
            return restored
