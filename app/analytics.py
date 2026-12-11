from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import desc, func, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import AnalyticsEventInput, ErrorReportInput

EVENTS = [
    "session_started", "survey_completed", "card_viewed", "instruction_clicked",
    "no_result", "unsupported_region", "error_reported",
]


class AnonymizedAnalytics:
    """Только агрегированные счётчики по дням: без ПДн, идентификаторов, IP и ответов анкеты."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def _bump(self, event: str, card_id: str = "") -> None:
        day = datetime.now(timezone.utc).date().isoformat()
        t = db.event_counters
        where = (t.c.day == day) & (t.c.event == event) & (t.c.card_id == card_id)
        for _ in range(3):
            try:
                with self._engine.begin() as conn:
                    if conn.execute(update(t).where(where).values(count=t.c.count + 1)).rowcount:
                        return
                    conn.execute(insert(t).values(day=day, event=event, card_id=card_id, count=1))
                    return
            except IntegrityError:
                continue  # строку успела создать другая реплика — повторяем UPDATE

    def track(self, payload: AnalyticsEventInput) -> None:
        self._bump(payload.event)
        if payload.event == "card_viewed" and payload.card_id:
            self._bump("card_viewed", payload.card_id)

    def report_error(self, report: ErrorReportInput) -> dict[str, Any]:
        self._bump("error_reported")
        now = datetime.now(timezone.utc)
        # В старой схеме это обязательная колонка. Свободный текст может содержать личные данные.
        comment = ""
        with self._engine.begin() as conn:
            new_id = conn.execute(
                insert(db.error_reports).values(
                    created_at=now, card_id=report.card_id, reason=report.reason, comment=comment, resolved=False
                )
            ).inserted_primary_key[0]
        return {"id": new_id, "card_id": report.card_id, "reason": report.reason, "comment": comment,
                "created_at": now.isoformat()}

    def open_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        t = db.error_reports
        with self._engine.connect() as conn:
            rows = conn.execute(
                select(t).where(t.c.resolved.is_(False)).order_by(desc(t.c.id)).limit(limit)
            ).mappings().all()
        return [
            {"id": r["id"], "card_id": r["card_id"], "reason": r["reason"], "comment": r["comment"],
             "created_at": r["created_at"].isoformat()}
            for r in rows
        ]

    def resolve_report(self, report_id: int) -> bool:
        t = db.error_reports
        with self._engine.begin() as conn:
            return conn.execute(update(t).where(t.c.id == report_id).values(resolved=True)).rowcount == 1

    def summary(self) -> dict[str, Any]:
        t = db.event_counters
        with self._engine.connect() as conn:
            totals = dict(
                conn.execute(select(t.c.event, func.sum(t.c.count)).where(t.c.card_id == "").group_by(t.c.event)).all()
            )
            cards = conn.execute(
                select(t.c.card_id, func.sum(t.c.count).label("views"))
                .where(t.c.card_id != "")
                .group_by(t.c.card_id)
                .order_by(desc("views"))
                .limit(10)
            ).all()
        return {
            "privacy_guarantee": "В счётчиках нет имён, IP-адресов, идентификаторов пользователей, текстов сообщений и сочетаний ответов анкеты.",
            "counters": {e: int(totals.get(e, 0)) for e in EVENTS},
            "top_viewed_cards": [{"card_id": c, "views": int(v)} for c, v in cards],
        }
