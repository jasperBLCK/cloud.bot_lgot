from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analytics import AnonymizedAnalytics
from app.engine import SUPPORTED_REGIONS, evaluate_measures, is_expired
from app.models import (
    AnalyticsEventInput,
    ErrorReportInput,
    EvaluationResponse,
    Measure,
    MeasureUpdate,
    SurveyInput,
)
from app.storage import MeasureStore

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
EDITOR_PIN = os.getenv("EDITOR_DEMO_PIN", "detinashi2026")

app = FastAPI(
    title="Навигатор мер поддержки — Фонд «Дети наши» (MVP)",
    version="0.1.0",
)

store = MeasureStore()
analytics = AnonymizedAnalytics()


def require_editor(x_editor_pin: Optional[str] = Header(default=None)) -> str:
    if x_editor_pin != EDITOR_PIN:
        raise HTTPException(
            status_code=403,
            detail="Доступ ограничен уполномоченными сотрудниками фонда (неверный PIN редактора).",
        )
    return "editor"


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "today": date.today().isoformat()}


@app.get("/api/config")
def get_config() -> dict:
    return {
        "supported_regions": SUPPORTED_REGIONS,
        "demo_regions": [
            "Смоленская область",
            "Ярославская область",
            "Москва",
            "Новосибирская область",
            "Другой регион",
        ],
        "today": date.today().isoformat(),
        "editor_demo_hint": "Для демо-доступа в кабинет редактора используйте PIN: detinashi2026",
    }


@app.post("/api/evaluate", response_model=EvaluationResponse)
def evaluate(survey: SurveyInput) -> EvaluationResponse:
    measures = store.list_all()
    result = evaluate_measures(measures, survey)
    analytics.track(AnalyticsEventInput(event="survey_completed"))
    if not result.supported_region:
        analytics.track(AnalyticsEventInput(event="unsupported_region"))
    if not result.matched and not result.needs_clarification:
        analytics.track(AnalyticsEventInput(event="no_result"))
    return result


@app.post("/api/analytics/event")
def track_event(payload: AnalyticsEventInput) -> dict[str, str]:
    analytics.track(payload)
    return {"status": "recorded"}


@app.post("/api/feedback/error")
def report_error(report: ErrorReportInput) -> dict:
    entry = analytics.report_error(report)
    return {"status": "received", "report": entry}


@app.get("/api/analytics/summary")
def analytics_summary() -> dict:
    return analytics.summary()


# --- Editor API (protected by PIN header) ---


@app.get("/api/editor/measures")
def editor_list_measures(_: str = Depends(require_editor)) -> dict:
    today = date.today()
    items = []
    for m in store.list_all():
        d = m.model_dump()
        d["is_expired"] = is_expired(m, today)
        items.append(d)
    return {"today": today.isoformat(), "items": items}


@app.post("/api/editor/measures", response_model=Measure)
def editor_create_measure(measure: Measure, _: str = Depends(require_editor)) -> Measure:
    try:
        return store.create(measure)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/editor/measures/{measure_id}", response_model=Measure)
def editor_update_measure(
    measure_id: str,
    patch: MeasureUpdate,
    _: str = Depends(require_editor),
) -> Measure:
    try:
        return store.update(measure_id, patch)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/editor/measures/{measure_id}/history")
def editor_measure_history(measure_id: str, _: str = Depends(require_editor)) -> dict:
    if not store.get(measure_id):
        raise HTTPException(status_code=404, detail="Карточка не найдена.")
    return {"measure_id": measure_id, "history": store.get_history(measure_id)}


@app.post("/api/editor/measures/{measure_id}/rollback/{version}", response_model=Measure)
def editor_rollback_measure(
    measure_id: str,
    version: int,
    _: str = Depends(require_editor),
) -> Measure:
    try:
        return store.rollback(measure_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/editor/reset")
def editor_reset_demo(_: str = Depends(require_editor)) -> dict:
    items = store.reset_to_seed()
    return {"status": "reset", "count": len(items)}


@app.get("/api/tests/run")
def run_synthetic_tests() -> dict:
    """Запускает 14 синтетических сценариев приёмки из брифа поверх текущей логики Rule Engine."""
    from tests.scenarios import run_all_scenarios

    return run_all_scenarios()


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
