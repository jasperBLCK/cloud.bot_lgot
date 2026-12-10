from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

from app.models import AnalyticsEventInput, ErrorReportInput


class AnonymizedAnalytics:
    """Хранит только обезличенные счётчики событий — без ПДн, ID пользователей и переписок."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._counters: dict[str, int] = {
            "session_started": 0,
            "survey_completed": 0,
            "card_viewed": 0,
            "instruction_clicked": 0,
            "no_result": 0,
            "unsupported_region": 0,
            "error_reported": 0,
        }
        self._card_views: dict[str, int] = {}
        self._error_reports: list[dict[str, Any]] = []

    def track(self, payload: AnalyticsEventInput) -> None:
        with self._lock:
            self._counters[payload.event] = self._counters.get(payload.event, 0) + 1
            if payload.event == "card_viewed" and payload.card_id:
                self._card_views[payload.card_id] = self._card_views.get(payload.card_id, 0) + 1

    def report_error(self, report: ErrorReportInput) -> dict[str, Any]:
        with self._lock:
            self._counters["error_reported"] = self._counters.get("error_reported", 0) + 1
            entry = {
                "id": len(self._error_reports) + 1,
                "card_id": report.card_id,
                "reason": report.reason,
                "comment": (report.comment or "").strip(),
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self._error_reports.append(entry)
            return entry

    def summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "privacy_guarantee": "События полностью обезличены: не хранятся ФИО, IP, user_id, тексты сообщений и сочетания признаков анкеты.",
                "counters": dict(self._counters),
                "top_viewed_cards": sorted(
                    [{"card_id": k, "views": v} for k, v in self._card_views.items()],
                    key=lambda x: x["views"],
                    reverse=True,
                )[:10],
                "error_reports": list(reversed(self._error_reports[-20:])),
            }
