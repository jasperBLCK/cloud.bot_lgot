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
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.accounts import Principal, StaffDirectory
from app.analytics import AnonymizedAnalytics
from app.comparison import compare
from app.config import DEMO_EDITOR_PIN, Settings, load_settings, pilot_today
from app.db import make_engine
from app.citations import build_citations, publication_problems
from app.demand import DemandMap
from app.engine import SUPPORTED_REGIONS, evaluate_measures, is_expired
from app.impact import PreviewInput, preview
from app.legal import ACTS, Fetcher, LegalWatch, http_fetcher
from app.models import (
    AnalyticsEventInput,
    ErrorReportInput,
    EvaluationResponse,
    FollowUp,
    Measure,
    MeasureUpdate,
    PlanSelection,
    ReadinessInput,
    SelectedPlan,
    SimulationInput,
    SurveyInput,
)
from app.pilot import pilot_blockers, pilot_problems
from app.security import SECURITY_HEADERS, SlidingWindowLimiter, setup_logging, token_matches
from app.storage import MeasureStore, NotAllowed, VersionConflict
from app.visits import prepare_visits, readiness

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
REVIEW_SOON_DAYS = 30


class AckInput(BaseModel):
    expected_version: Optional[int] = None


class ApproveInput(BaseModel):
    expected_version: Optional[int] = None
    publish: bool = False
    for_pilot: bool = False


class StaffInput(BaseModel):
    login: str
    name: str
    role: str = "editor"


def create_app(settings: Optional[Settings] = None, legal_fetcher: Optional[Fetcher] = None) -> FastAPI:
    settings = settings or load_settings()
    log = setup_logging()
    engine = make_engine(settings.database_url)
    store = MeasureStore(engine, require_approval=settings.pilot_only)
    analytics = AnonymizedAnalytics(engine)
    demand = DemandMap(engine)
    staff = StaffDirectory(engine, settings.staff_token_ttl_days)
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
    app.state.engine = engine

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
            # В URL могут быть логины и произвольный текст. Записываем только шаблон маршрута.
            route = request.scope.get("route")
            log.info("request", extra={"fields": {
                "request_id": request_id, "method": request.method, "path": getattr(route, "path", "/api/*"),
                "status": response.status_code, "ms": round((time.perf_counter() - started) * 1000, 1),
            }})
        return response

    def require_editor(
        request: Request,
        x_editor_token: Optional[str] = Header(default=None),
        x_editor_pin: Optional[str] = Header(default=None),
    ) -> Principal:
        token = x_editor_token or x_editor_pin
        # Ключ из окружения — первая учётная запись администратора (чтобы завести остальных).
        if token_matches(token, settings.editor_token_sha256):
            return Principal("admin", "Администратор", "admin")
        principal = staff.find_by_token(token)
        if principal:
            return principal
        if not auth_limiter.allow(client_key(request)):
            raise HTTPException(status_code=429, detail="Слишком много неудачных попыток входа. Подождите минуту.")
        raise HTTPException(status_code=403, detail="Доступ только для сотрудников фонда: неверный ключ.")

    def require_role(role: str):
        def dep(principal: Principal = Depends(require_editor)) -> Principal:
            if not principal.at_least(role):
                raise HTTPException(status_code=403, detail="Недостаточно прав для этого действия.")
            return principal
        return dep

    require_reviewer, require_admin = require_role("reviewer"), require_role("admin")

    def editor_errors(fn):
        try:
            return fn()
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc).strip("'\"")) from exc
        except NotAllowed as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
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
        return {"status": "ok", "today": pilot_today().isoformat()}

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
            "today": pilot_today().isoformat(),
            "environment": settings.app_env,
            "demo": settings.is_demo,
            "pilot_only": settings.pilot_only,
        }
        if settings.is_demo and token_matches(DEMO_EDITOR_PIN, settings.editor_token_sha256):
            cfg["editor_demo_hint"] = f"Для демо-доступа в кабинет редактора используйте PIN: {DEMO_EDITOR_PIN}"
        return cfg

    # --- пользовательские ---

    def public_measures() -> list[Measure]:
        return [m for m in store.list_all() if not store.needs_approval(m)]

    def calculator(measures: list[Measure]):
        today = pilot_today()
        version = f"{len(measures)}.{sum(m.version for m in measures)}"
        basis = {}

        def citations(card: Measure):
            if card.id not in basis:
                basis[card.id] = build_citations(card, legal.snapshot)
            return basis[card.id]

        def run(survey: SurveyInput, *, catalog: bool = False) -> EvaluationResponse:
            return evaluate_measures(measures, survey, today=today, ruleset_version=version,
                                     legal_basis=citations, catalog=catalog, pilot_only=settings.pilot_only)
        return run

    @app.get("/api/catalog")
    def catalog() -> dict:
        """Без анкеты, без регистрации завершения опроса и без заявления о соответствии условиям."""
        result = calculator(public_measures())(SurveyInput(), catalog=True)
        return {"items": result.needs_clarification}

    @app.post("/api/survey/questions")
    def survey_questions(survey: SurveyInput) -> list[FollowUp]:
        """Промежуточный расчёт без записи событий завершения и спроса."""
        return calculator(public_measures())(survey).action_plan.follow_ups

    @app.post("/api/simulate")
    def simulate(body: SimulationInput) -> dict:
        """Две полные анкеты на одном снимке карточек, без записи в аналитику."""
        run = calculator(public_measures())
        return compare(body, run(body.before), run(body.after))

    @app.post("/api/plan", response_model=SelectedPlan)
    def selected_plan(body: PlanSelection) -> SelectedPlan:
        """Пересчитать только выбранные меры. Старую или снятую карточку не экспортируем."""
        cards = public_measures()
        selection = [m for m in cards if m.id in body.selected]
        result = calculator(selection)(body.survey)
        visible = {i.measure.id: i.measure.version for i in [*result.matched, *result.needs_clarification]}
        if visible != body.selected:
            raise HTTPException(status_code=409, detail="Подбор изменился. Обновите результаты и выберите меры заново.")
        return prepare_visits(result)

    @app.post("/api/documents/readiness")
    def check_documents(body: ReadinessInput) -> dict:
        plan = selected_plan(body)
        try:
            return readiness(plan, body)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.post("/api/evaluate", response_model=EvaluationResponse)
    def evaluate(survey: SurveyInput, preview: bool = False) -> EvaluationResponse:
        measures = public_measures()
        result = calculator(measures)(survey)
        # Уточнение анкеты и моделирование другой ситуации не считаются новыми анкетами.
        if preview:
            return result
        demand.record_evaluation(survey, result, measures)
        analytics.track(AnalyticsEventInput(event="survey_completed"))
        if not result.supported_region:
            analytics.track(AnalyticsEventInput(event="unsupported_region"))
        if not result.matched and not result.needs_clarification:
            analytics.track(AnalyticsEventInput(event="no_result"))
        return result

    @app.post("/api/analytics/event")
    def track_event(payload: AnalyticsEventInput) -> dict[str, str]:
        card_ids = {m.id for m in public_measures() if m.status == "published"} if payload.card_id else set()
        if payload.card_id not in card_ids:
            # card_id приходит от клиента строкой: в счётчики попадает только номер существующей карточки.
            payload = payload.model_copy(update={"card_id": None})
        analytics.track(payload)
        if payload.event == "session_started":
            demand.record_session_start()
        demand.record_card_event(payload.event, payload.card_id, card_ids)
        return {"status": "recorded"}

    @app.post("/api/feedback/error")
    def report_error(report: ErrorReportInput) -> dict:
        card = store.get(report.card_id)
        if card is None or card.status != "published" or store.needs_approval(card):
            raise HTTPException(status_code=404, detail="Карточка недоступна.")
        demand.record_report(report.card_id, report.reason, [card.id])
        return {"status": "received", "report": analytics.report_error(report)}

    @app.get("/api/analytics/summary")
    def analytics_summary() -> dict:
        return analytics.summary()

    # --- кабинет редактора ---

    @app.get("/api/editor/quality")
    def quality(_: Principal = Depends(require_editor)) -> dict:
        today = pilot_today()
        cards = store.list_all()
        published = [m for m in cards if m.status == "published"]
        blocked, ready_ids, due_soon = [], [], []
        for m in published:
            reasons = pilot_blockers(m, build_citations(m, legal.snapshot), today)
            if reasons:
                blocked.append({"id": m.id, "title": m.title, "version": m.version, "reasons": reasons})
                continue
            ready_ids.append(m.id)
            days = (date.fromisoformat(m.next_review_at) - today).days
            if days <= REVIEW_SOON_DAYS:
                due_soon.append({"id": m.id, "days": days})
        return {
            "today": today.isoformat(), "total": len(cards), "published": len(published),
            "drafts": sum(m.status == "draft" for m in cards), "archived": sum(m.status == "archived" for m in cards),
            "pilot_ready": len(ready_ids), "ready_ids": ready_ids, "blocked": blocked,
            "due_soon": sorted(due_soon, key=lambda item: item["days"]), "legal_sync": legal_freshness(),
            "notice": "Проверяется допуск к выдаче, а не юридическая точность. Актуальность сверки указана отдельно.",
        }

    @app.get("/api/editor/measures")
    def editor_list_measures(_: Principal = Depends(require_editor)) -> dict:
        today = pilot_today()
        items = []
        for m in store.list_all():
            d = m.model_dump()
            d["is_expired"] = is_expired(m, today)
            d["needs_approval"] = store.needs_approval(m)
            items.append(d)
        return {"today": today.isoformat(), "items": items}

    @app.post("/api/editor/measures", response_model=Measure)
    def editor_create_measure(measure: Measure, who: Principal = Depends(require_editor)) -> Measure:
        return editor_errors(lambda: store.create(measure, actor=who.login, role=who.role))

    @app.patch("/api/editor/measures/{measure_id}", response_model=Measure)
    def editor_update_measure(measure_id: str, patch: MeasureUpdate,
                              who: Principal = Depends(require_editor)) -> Measure:
        return editor_errors(lambda: store.update(measure_id, patch, actor=who.login, role=who.role))

    @app.post("/api/editor/measures/{measure_id}/preview")
    def preview_rules(measure_id: str, body: PreviewInput, _: Principal = Depends(require_editor)) -> dict:
        card = store.get(measure_id)
        if not card:
            raise HTTPException(status_code=404, detail="Карточка не найдена.")
        if card.version != body.expected_version:
            raise HTTPException(status_code=409, detail="Карточка изменилась. Обновите версию.")
        return editor_errors(lambda: preview(card, body.changes))

    @app.post("/api/editor/measures/{measure_id}/approve", response_model=Measure)
    def editor_approve_measure(measure_id: str, body: ApproveInput,
                               who: Principal = Depends(require_reviewer)) -> Measure:
        """Юрист подтверждает карточку по первоисточнику; без этого редактор не может её опубликовать."""
        if body.for_pilot and not settings.pilot_only:
            raise HTTPException(status_code=403, detail="Допуск возможен только на стенде пилота.")
        if store.require_approval:
            card = store.get(measure_id)
            if not card:
                raise HTTPException(status_code=404, detail="Карточка не найдена.")
            if body.for_pilot and body.expected_version != card.version:
                raise HTTPException(status_code=409, detail="Откройте актуальную версию перед допуском.")
            if body.expected_version is None:
                body.expected_version = card.version
            basis = build_citations(card, legal.snapshot)
            if len(basis) != len(card.legal_refs) or any(
                ref.clause != citation.clause for ref, citation in zip(card.legal_refs, basis)
            ):
                raise HTTPException(status_code=400, detail="Сначала сверьте все статьи и пункты с первоисточником.")
            if body.for_pilot:
                today = pilot_today()
                candidate = card.model_copy(update={"verified_at": today.isoformat(), "editor": who.name})
                errors = pilot_problems(candidate, basis, today)
                if errors:
                    raise HTTPException(status_code=400, detail=" ".join(errors))
        return editor_errors(lambda: store.approve(measure_id, who.name, body.expected_version, body.publish,
                                                   actor=who.login, for_pilot=body.for_pilot))

    @app.get("/api/editor/measures/{measure_id}/history")
    def editor_measure_history(measure_id: str, _: Principal = Depends(require_editor)) -> dict:
        if not store.get(measure_id):
            raise HTTPException(status_code=404, detail="Карточка не найдена.")
        return {"measure_id": measure_id, "history": store.get_history(measure_id)}

    @app.post("/api/editor/measures/{measure_id}/rollback/{version}", response_model=Measure)
    def editor_rollback_measure(measure_id: str, version: int,
                                who: Principal = Depends(require_reviewer)) -> Measure:
        return editor_errors(lambda: store.rollback(measure_id, version, editor=who.name, actor=who.login))

    @app.get("/api/editor/review-queue")
    def editor_review_queue(_: Principal = Depends(require_editor)) -> dict:
        """Всё, что требует внимания редактора, одним списком и по убыванию срочности."""
        today = pilot_today()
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
            unconfirmed = publication_problems(m) if m.status == "published" else []
            basis = build_citations(m, legal.snapshot)
            blockers = pilot_blockers(m, basis, today) if settings.pilot_only else []
            if blockers and m.status == "published":
                reasons.append({"code": "pilot_blocked", "urgency": 2, "text": " ".join(blockers)})
            if m.status == "published" and not unconfirmed and len(basis) != len(m.legal_refs):
                unconfirmed = ["Привязка к закону ещё не сверена с официальным текстом: запустите сверку."]
            if unconfirmed:
                reasons.append({"code": "legal_unconfirmed", "urgency": 0,
                                "text": "Скрыта от пользователей: " + " ".join(unconfirmed)})
            if m.status == "published" and is_expired(m, today):
                reasons.append({"code": "review_overdue", "urgency": 1, "text": f"Срок проверки истёк {m.next_review_at}; карточка скрыта от пользователей."})
            if by_card.get(m.id):
                reasons.append({"code": "user_reports", "urgency": 2, "text": f"Сообщений пользователей о неточности: {by_card[m.id]}."})
            if m.status == "published" and not is_expired(m, today) and m.next_review_at:
                days = (date.fromisoformat(m.next_review_at) - today).days
                if days <= REVIEW_SOON_DAYS:
                    reasons.append({"code": "review_soon", "urgency": 3, "text": f"До плановой проверки {days} дн."})
            needs_approval = store.needs_approval(m)
            if m.status == "draft" and (m.verification == "needs_expert" or needs_approval):
                reasons.append({"code": "awaiting_approval", "urgency": 4, "text": "Черновик ждёт подтверждения проверяющим перед публикацией."})
            if m.status == "published" and (m.verification == "needs_expert" or needs_approval):
                reasons.append({"code": "needs_expert", "urgency": 4, "text": "Карточка не подтверждена экспертом по первоисточнику."})
            if reasons:
                reasons.sort(key=lambda r: r["urgency"])
                items.append({"id": m.id, "title": m.title, "version": m.version, "status": m.status,
                              "hidden_from_users": m.status != "published" or needs_approval or
                                                   m.legal_state != "ok" or is_expired(m, today) or bool(unconfirmed or blockers),
                              "reasons": reasons})
        items.sort(key=lambda i: i["reasons"][0]["urgency"])
        return {"items": items, "open_reports": reports, "legal_sync": legal_freshness(),
                "pilot_only": settings.pilot_only}

    @app.post("/api/editor/reports/{report_id}/resolve")
    def editor_resolve_report(report_id: int, who: Principal = Depends(require_editor)) -> dict:
        if not analytics.resolve_report(report_id):
            raise HTTPException(status_code=404, detail="Сообщение не найдено.")
        store.record_audit(who.login, "report_resolve", {"report_id": report_id})
        return {"status": "resolved"}

    # --- карта спроса ---

    @app.get("/api/editor/demand")
    def demand_map(days: int = 30, _: Principal = Depends(require_editor)) -> dict:
        """Живые счётчики спроса. Только для сотрудников фонда."""
        report = demand.report(store.list_all(), days)
        report.update({"source": "live", "synthetic": False, "notice": None})
        return report

    if settings.app_env != "production":
        @app.get("/api/demo/demand")
        def demand_map_demo(days: int = 30) -> dict:
            """Синтетический набор для показа карты без трафика. В production этого адреса нет."""
            from app.demand_demo import demo_report

            return demo_report(store.list_all(), days, datetime.now(timezone.utc).date())

    # --- сотрудники ---

    @app.get("/api/editor/me")
    def editor_me(who: Principal = Depends(require_editor)) -> dict:
        return {"login": who.login, "name": who.name, "role": who.role}

    @app.get("/api/editor/staff")
    def staff_list(_: Principal = Depends(require_admin)) -> dict:
        return {"items": staff.list()}

    @app.post("/api/editor/staff", status_code=201)
    def staff_create(body: StaffInput, who: Principal = Depends(require_admin)) -> dict:
        token = editor_errors(lambda: staff.create(body.login, body.name, body.role))
        store.record_audit(who.login, "staff_create", {"login": body.login, "role": body.role})
        return {"login": body.login, "role": body.role, "token": token,
                "note": "Сохраните ключ сейчас: повторно он не показывается."}

    @app.post("/api/editor/staff/{login}/rotate")
    def staff_rotate(login: str, who: Principal = Depends(require_admin)) -> dict:
        token = staff.rotate(login)
        if not token:
            raise HTTPException(status_code=404, detail="Активная учётная запись не найдена.")
        store.record_audit(who.login, "staff_rotate", {"login": login})
        return {"login": login, "token": token, "note": "Сохраните ключ сейчас: повторно он не показывается."}

    @app.delete("/api/editor/staff/{login}")
    def staff_deactivate(login: str, who: Principal = Depends(require_admin)) -> dict:
        if not staff.deactivate(login):
            raise HTTPException(status_code=404, detail="Активная учётная запись не найдена.")
        store.record_audit(who.login, "staff_deactivate", {"login": login})
        return {"status": "deactivated"}

    @app.get("/api/editor/audit")
    def editor_audit(limit: int = 100, _: Principal = Depends(require_editor)) -> dict:
        return {"items": store.audit_log(min(max(limit, 1), 500))}

    # --- сверка с законодательной базой ---

    @app.get("/api/editor/legal/acts")
    def legal_acts(_: Principal = Depends(require_editor)) -> dict:
        return {"acts": [{"id": a.id, "title": a.title, "url": a.url} for a in ACTS.values()],
                "freshness": legal_freshness(), "runs": legal.last_runs()}

    @app.post("/api/editor/legal/sync")
    def legal_sync(_: Principal = Depends(require_editor)) -> dict:
        return legal.sync()

    @app.get("/api/editor/measures/{measure_id}/legal-diff")
    def legal_diff(measure_id: str, _: Principal = Depends(require_editor)) -> dict:
        card = store.get(measure_id)
        if not card:
            raise HTTPException(status_code=404, detail="Карточка не найдена.")
        return {"measure_id": measure_id, "legal_state": card.legal_state, "legal_note": card.legal_note,
                "refs": legal.card_diff(card)}

    @app.post("/api/editor/measures/{measure_id}/legal-ack", response_model=Measure)
    def legal_ack(measure_id: str, body: AckInput, who: Principal = Depends(require_reviewer)) -> Measure:
        return editor_errors(lambda: legal.acknowledge(measure_id, who.name, body.expected_version, actor=who.login))

    if settings.is_demo:
        @app.post("/api/editor/reset")
        def editor_reset_demo(who: Principal = Depends(require_admin)) -> dict:
            return {"status": "reset", "count": len(store.reset_to_seed(actor=who.login))}

        @app.get("/api/tests/run")
        def run_synthetic_tests() -> dict:
            """Синтетические сценарии приёмки; работают на отдельной базе в памяти."""
            from tests.scenarios import run_all_scenarios

            return run_all_scenarios()

    presentation = STATIC_DIR.parent / "presentation"
    deck_index = presentation / "index.html"
    if deck_index.is_file():
        app.mount("/presentation", StaticFiles(directory=str(presentation), html=True), name="presentation")

        @app.get("/present", include_in_schema=False)
        @app.get("/present/", include_in_schema=False)
        def present() -> HTMLResponse:
            # Keep relative asset URLs usable in the offline deck and on both short URLs.
            html = deck_index.read_text(encoding="utf-8")
            return HTMLResponse(html.replace("<head>", '<head>\n  <base href="/presentation/">', 1))

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
