from __future__ import annotations

import asyncio
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.analytics import AnonymizedAnalytics
from app.config import Settings, load_settings
from app.db import make_engine
from app.engine import SUPPORTED_REGIONS, evaluate_measures, is_expired
from app.legal import ACTS, Fetcher, LegalWatch, http_fetcher
from app.models import (
    AnalyticsEventInput,
    ErrorReportInput,
    EvaluationResponse,
    Measure,
    MeasureUpdate,
    SurveyInput,
)
from app.security import SECURITY_HEADERS, SlidingWindowLimiter, setup_logging, token_matches
from app.storage import MeasureStore, VersionConflict

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
REVIEW_SOON_DAYS = 30


class AckInput(BaseModel):
    editor: str = "Редактор фонда"
    expected_version: Optional[int] = None


def create_app(settings: Optional[Settings] = None, legal_fetcher: Optional[Fetcher] = None) -> FastAPI:
    settings = settings or load_settings()
    log = setup_logging()
    engine = make_engine(settings.database_url)
    store = MeasureStore(engine)
    analytics = AnonymizedAnalytics(engine)
    legal = LegalWatch(engine, store, legal_fetcher or http_fetcher(settings.legal_fetch_timeout))
    limiter = SlidingWindowLimiter(settings.rate_limit_per_minute)
    auth_limiter = SlidingWindowLimiter(settings.auth_failures_per_minute)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task = None
        hours = float(os.getenv("LEGAL_SYNC_INTERVAL_HOURS", "0") or 0)
        if hours > 0:
            async def loop() -> None:
                while True:
                    try:
                        summary = await asyncio.to_thread(legal.sync)
                        log.info("legal_sync", extra={"fields": {"held": len(summary["held"]), "errors": len(summary["errors"])}})
                    except Exception:
                        log.exception("legal_sync_failed")
                    await asyncio.sleep(hours * 3600)

            task = asyncio.create_task(loop())
        yield
        if task:
            task.cancel()

    app = FastAPI(title="Навигатор мер поддержки — Фонд «Дети наши»", version="0.2.0", lifespan=lifespan)
    app.state.store, app.state.legal, app.state.analytics, app.state.settings = store, legal, analytics, settings

    def client_key(request: Request) -> str:
        return request.client.host if request.client else "unknown"

    @app.middleware("http")
    async def guard(request: Request, call_next):
        started = time.perf_counter()
        request_id = uuid.uuid4().hex[:12]
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/health") and not limiter.allow(client_key(request)):
            response = JSONResponse({"detail": "Слишком много запросов. Подождите минуту и повторите."}, status_code=429,
                                    headers={"Retry-After": "60"})
        else:
            response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        response.headers["X-Request-Id"] = request_id
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            # В лог не попадают ни тело запроса, ни адрес клиента — только техническая информация.
            log.info("request", extra={"fields": {
                "request_id": request_id, "method": request.method, "path": path,
                "status": response.status_code, "ms": round((time.perf_counter() - started) * 1000, 1),
            }})
        return response

    def require_editor(
        request: Request,
        x_editor_token: Optional[str] = Header(default=None),
        x_editor_pin: Optional[str] = Header(default=None),
    ) -> str:
        key = client_key(request)
        if settings.editor_token_sha256 is None:
            raise HTTPException(status_code=503, detail="Кабинет редактора отключён: не задан EDITOR_TOKEN_SHA256.")
        if not token_matches(x_editor_token or x_editor_pin, settings.editor_token_sha256):
            if not auth_limiter.allow(key):
                raise HTTPException(status_code=429, detail="Слишком много неудачных попыток входа. Подождите минуту.")
            raise HTTPException(status_code=403, detail="Доступ только для сотрудников фонда: неверный ключ редактора.")
        return "editor"

    def editor_errors(fn):
        try:
            return fn()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
        except VersionConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    def legal_freshness() -> dict:
        last = legal.last_success_at()
        tracked = any(m.legal_refs for m in store.list_all())
        age_days = (datetime.now(timezone.utc) - last).days if last else None
        if not tracked:
            status = "not_required"
        elif last is None:
            status = "never_synced"
        elif age_days > settings.legal_max_staleness_days:
            status = "stale"
        else:
            status = "fresh"
        return {"status": status, "last_success_at": last.isoformat() if last else None, "age_days": age_days}

    # --- служебные ---

    @app.get("/api/health")
    @app.get("/api/health/live")
    def live() -> dict:
        return {"status": "ok", "today": date.today().isoformat()}

    @app.get("/api/health/ready")
    def ready():
        try:
            store.ping()
        except Exception:
            return JSONResponse({"status": "unavailable", "database": "down"}, status_code=503)
        return {"status": "ok", "database": "up", "legal_sync": legal_freshness()}

    @app.get("/api/config")
    def get_config() -> dict:
        cfg = {
            "supported_regions": SUPPORTED_REGIONS,
            "demo_regions": ["Смоленская область", "Ярославская область", "Москва", "Новосибирская область", "Другой регион"],
            "today": date.today().isoformat(),
            "environment": settings.app_env,
        }
        if settings.is_demo:
            cfg["editor_demo_hint"] = "Для демо-доступа в кабинет редактора используйте PIN: detinashi2026"
        return cfg

    # --- пользовательские ---

    @app.post("/api/evaluate", response_model=EvaluationResponse)
    def evaluate(survey: SurveyInput) -> EvaluationResponse:
        result = evaluate_measures(store.list_all(), survey, ruleset_version=store.ruleset_version())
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
        return {"status": "received", "report": analytics.report_error(report)}

    @app.get("/api/analytics/summary")
    def analytics_summary() -> dict:
        return analytics.summary()

    # --- кабинет редактора ---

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
        return editor_errors(lambda: store.create(measure))

    @app.patch("/api/editor/measures/{measure_id}", response_model=Measure)
    def editor_update_measure(measure_id: str, patch: MeasureUpdate, _: str = Depends(require_editor)) -> Measure:
        return editor_errors(lambda: store.update(measure_id, patch))

    @app.get("/api/editor/measures/{measure_id}/history")
    def editor_measure_history(measure_id: str, _: str = Depends(require_editor)) -> dict:
        if not store.get(measure_id):
            raise HTTPException(status_code=404, detail="Карточка не найдена.")
        return {"measure_id": measure_id, "history": store.get_history(measure_id)}

    @app.post("/api/editor/measures/{measure_id}/rollback/{version}", response_model=Measure)
    def editor_rollback_measure(measure_id: str, version: int, _: str = Depends(require_editor)) -> Measure:
        return editor_errors(lambda: store.rollback(measure_id, version))

    @app.get("/api/editor/review-queue")
    def editor_review_queue(_: str = Depends(require_editor)) -> dict:
        """Всё, что требует внимания редактора, одним списком и по убыванию срочности."""
        today = date.today()
        reports = analytics.open_reports()
        by_card: dict[str, int] = {}
        for r in reports:
            by_card[r["card_id"]] = by_card.get(r["card_id"], 0) + 1
        items = []
        for m in store.list_all():
            if m.status == "archived":
                continue
            reasons = []
            if m.legal_state != "ok":
                reasons.append({"code": "law_changed", "urgency": 0, "text": m.legal_note or "Изменился закон-источник."})
            if m.status == "published" and is_expired(m, today):
                reasons.append({"code": "review_overdue", "urgency": 1, "text": f"Срок проверки истёк {m.next_review_at}; карточка скрыта от пользователей."})
            if by_card.get(m.id):
                reasons.append({"code": "user_reports", "urgency": 2, "text": f"Сообщений пользователей о неточности: {by_card[m.id]}."})
            if m.status == "published" and not is_expired(m, today) and m.next_review_at:
                days = (date.fromisoformat(m.next_review_at) - today).days
                if days <= REVIEW_SOON_DAYS:
                    reasons.append({"code": "review_soon", "urgency": 3, "text": f"До плановой проверки {days} дн."})
            if m.status == "published" and m.verification == "needs_expert":
                reasons.append({"code": "needs_expert", "urgency": 4, "text": "Карточка не подтверждена экспертом по первоисточнику."})
            if reasons:
                reasons.sort(key=lambda r: r["urgency"])
                items.append({"id": m.id, "title": m.title, "version": m.version, "status": m.status,
                              "hidden_from_users": m.legal_state != "ok" or is_expired(m, today),
                              "reasons": reasons})
        items.sort(key=lambda i: i["reasons"][0]["urgency"])
        return {"items": items, "open_reports": reports, "legal_sync": legal_freshness()}

    @app.post("/api/editor/reports/{report_id}/resolve")
    def editor_resolve_report(report_id: int, _: str = Depends(require_editor)) -> dict:
        if not analytics.resolve_report(report_id):
            raise HTTPException(status_code=404, detail="Сообщение не найдено.")
        return {"status": "resolved"}

    @app.get("/api/editor/audit")
    def editor_audit(limit: int = 100, _: str = Depends(require_editor)) -> dict:
        return {"items": store.audit_log(min(max(limit, 1), 500))}

    # --- сверка с законодательной базой ---

    @app.get("/api/editor/legal/acts")
    def legal_acts(_: str = Depends(require_editor)) -> dict:
        return {"acts": [{"id": a.id, "title": a.title, "url": a.url} for a in ACTS.values()],
                "freshness": legal_freshness(), "runs": legal.last_runs()}

    @app.post("/api/editor/legal/sync")
    def legal_sync(_: str = Depends(require_editor)) -> dict:
        return legal.sync()

    @app.get("/api/editor/measures/{measure_id}/legal-diff")
    def legal_diff(measure_id: str, _: str = Depends(require_editor)) -> dict:
        card = store.get(measure_id)
        if not card:
            raise HTTPException(status_code=404, detail="Карточка не найдена.")
        return {"measure_id": measure_id, "legal_state": card.legal_state, "legal_note": card.legal_note,
                "refs": legal.card_diff(card)}

    @app.post("/api/editor/measures/{measure_id}/legal-ack", response_model=Measure)
    def legal_ack(measure_id: str, body: AckInput, _: str = Depends(require_editor)) -> Measure:
        return editor_errors(lambda: legal.acknowledge(measure_id, body.editor, body.expected_version))

    if settings.is_demo:
        @app.post("/api/editor/reset")
        def editor_reset_demo(_: str = Depends(require_editor)) -> dict:
            return {"status": "reset", "count": len(store.reset_to_seed())}

        @app.get("/api/tests/run")
        def run_synthetic_tests() -> dict:
            """Синтетические сценарии приёмки; работают на отдельной базе в памяти."""
            from tests.scenarios import run_all_scenarios

            return run_all_scenarios()

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
