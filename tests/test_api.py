import hashlib
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from tests.scenarios import FakePortal

TOKEN = "test-editor-token"
H = {"X-Editor-Token": TOKEN}


def make_client(**overrides):
    settings = replace(load_settings(), **{
        "app_env": "production",
        "database_url": "sqlite://",
        "editor_token_sha256": hashlib.sha256(TOKEN.encode()).hexdigest(),
        **overrides,
    })
    portal = FakePortal()
    return TestClient(create_app(settings, legal_fetcher=portal)), portal


@pytest.fixture()
def api():
    return make_client()


def test_health_and_security_headers(api):
    client, _ = api
    assert client.get("/api/health/live").json()["status"] == "ok"
    ready = client.get("/api/health/ready")
    assert ready.status_code == 200 and ready.json()["legal_sync"]["status"] == "never_synced"
    assert ready.headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in ready.headers["Content-Security-Policy"]


def test_evaluate_returns_plan_and_ruleset_version(api):
    client, _ = api
    body = client.post("/api/evaluate", json={"region": "Смоленская область", "age": 19, "status": "orphan",
                                               "study_status": "full_time_budget"}).json()
    assert body["matched"] and body["action_plan"]["steps"]
    assert body["audit"]["ruleset_version"]
    assert "не являются гарантией" in body["disclaimer"]


def test_evaluate_rejects_garbage(api):
    client, _ = api
    assert client.post("/api/evaluate", json={"age": "двадцать"}).status_code == 422
    assert client.post("/api/evaluate", json={"region": "x" * 500}).status_code == 422


def test_editor_requires_token(api):
    client, _ = api
    assert client.get("/api/editor/measures").status_code == 403
    assert client.get("/api/editor/measures", headers={"X-Editor-Token": "wrong"}).status_code == 403
    assert client.get("/api/editor/measures", headers={"X-Editor-Pin": "detinashi2026"}).status_code == 403
    assert client.get("/api/editor/measures", headers=H).status_code == 200


def test_bruteforce_is_throttled():
    client, _ = make_client(auth_failures_per_minute=3)
    codes = [client.get("/api/editor/measures", headers={"X-Editor-Token": f"guess{i}"}).status_code for i in range(5)]
    assert codes[:3] == [403, 403, 403] and codes[-1] == 429


def test_rate_limit():
    client, _ = make_client(rate_limit_per_minute=5)
    codes = [client.get("/api/config").status_code for _ in range(7)]
    assert codes.count(200) == 5 and codes[-1] == 429
    assert client.get("/api/health/live").status_code == 200


def test_demo_endpoints_disabled_in_production(api):
    client, _ = api
    assert client.post("/api/editor/reset", headers=H).status_code in (404, 405)
    assert client.get("/api/tests/run").status_code == 404
    assert "editor_demo_hint" not in client.get("/api/config").json()


def test_version_conflict_returns_409(api):
    client, _ = api
    ok = client.patch("/api/editor/measures/smol-demo-draft-card", headers=H, json={"title": "Новый заголовок", "expected_version": 1})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    stale = client.patch("/api/editor/measures/smol-demo-draft-card", headers=H, json={"title": "Чужая правка", "expected_version": 1})
    assert stale.status_code == 409
    audit = client.get("/api/editor/audit", headers=H).json()["items"]
    assert audit[0]["action"] == "update" and audit[0]["measure_id"] == "smol-demo-draft-card"


def test_publish_validation(api):
    client, _ = api
    bad = client.patch("/api/editor/measures/smol-demo-draft-card", headers=H,
                       json={"status": "published", "official_source": {"title": "Нет ссылки", "url": "не-ссылка"}})
    assert bad.status_code == 400
    unknown_act = client.patch("/api/editor/measures/smol-demo-draft-card", headers=H,
                               json={"legal_refs": [{"act_id": "000-FZ", "article": "1"}]})
    assert unknown_act.status_code == 400


def test_legal_sync_flow_over_api(api):
    client, portal = api
    survey = {"region": "Смоленская область", "registration_region": "Смоленская область", "age": 20,
              "status": "orphan", "study_status": "not_studying", "employment_status": "seeking_first_job"}

    def visible():
        body = client.post("/api/evaluate", json=survey).json()
        return {m["measure"]["id"] for m in body["matched"] + body["needs_clarification"]}

    # Первая сверка: тексты фиктивного портала не совпадают с отпечатками из базы — карточки уходят на проверку.
    first = client.post("/api/editor/legal/sync", headers=H).json()
    assert "fed-unemployment-benefit" in [h["id"] for h in first["held"]]
    assert "fed-unemployment-benefit" not in visible()

    queue = client.get("/api/editor/review-queue", headers=H).json()
    top = queue["items"][0]
    assert top["reasons"][0]["code"] == "law_changed" and top["hidden_from_users"]
    assert queue["legal_sync"]["status"] == "fresh"

    diff = client.get("/api/editor/measures/fed-unemployment-benefit/legal-diff", headers=H).json()
    assert diff["legal_state"] == "changed" and diff["refs"][0]["act_id"] == "565-FZ"

    ack = client.post("/api/editor/measures/fed-unemployment-benefit/legal-ack", headers=H, json={"editor": "Юрист фонда"})
    assert ack.status_code == 200 and ack.json()["legal_state"] == "ok"
    assert "fed-unemployment-benefit" in visible()

    portal.down = {"565-FZ"}
    failed = client.post("/api/editor/legal/sync", headers=H).json()
    assert "565-FZ" in failed["errors"] and "fed-unemployment-benefit" in visible()


def test_feedback_goes_to_review_queue_not_public(api):
    client, _ = api
    sent = client.post("/api/feedback/error", json={"card_id": "fed-housing-right", "reason": "outdated_info", "comment": "сумма другая"})
    assert sent.status_code == 200
    assert "error_reports" not in client.get("/api/analytics/summary").json()
    queue = client.get("/api/editor/review-queue", headers=H).json()
    item = next(i for i in queue["items"] if i["id"] == "fed-housing-right")
    assert any(r["code"] == "user_reports" for r in item["reasons"])
    rid = queue["open_reports"][0]["id"]
    assert client.post(f"/api/editor/reports/{rid}/resolve", headers=H).json()["status"] == "resolved"
    assert not client.get("/api/editor/review-queue", headers=H).json()["open_reports"]


def test_analytics_counts_without_personal_data(api):
    client, _ = api
    client.post("/api/analytics/event", json={"event": "card_viewed", "card_id": "fed-housing-right"})
    client.post("/api/evaluate", json={"region": "Новосибирская область", "age": 20, "status": "orphan"})
    s = client.get("/api/analytics/summary").json()
    assert s["counters"]["card_viewed"] == 1 and s["counters"]["unsupported_region"] == 1
    assert s["top_viewed_cards"][0] == {"card_id": "fed-housing-right", "views": 1}
    assert client.post("/api/analytics/event", json={"event": "custom_event"}).status_code == 422


def test_client_cannot_forge_legal_fingerprint(api):
    """Отпечаток статьи ставит только сверка с порталом: подделать его через API нельзя."""
    client, _ = api
    h = H
    card = next(m for m in client.get("/api/editor/measures", headers=h).json()["items"]
                if m["id"] == "fed-housing-right")
    real = card["legal_refs"][0]["checked_fingerprint"]
    forged = [{"act_id": "159-FZ", "article": "8", "checked_fingerprint": "0" * 64, "checked_edition": "2099-01-01"},
              {"act_id": "159-FZ", "article": "9", "checked_fingerprint": "f" * 64}]
    r = client.patch("/api/editor/measures/fed-housing-right", headers=h,
                     json={"legal_refs": forged, "legal_state": "ok", "expected_version": card["version"]})
    assert r.status_code == 200, r.text
    refs = r.json()["legal_refs"]
    assert refs[0]["checked_fingerprint"] == real
    assert refs[1]["checked_fingerprint"] is None


def _new_staff(client, login, role):
    r = client.post("/api/editor/staff", headers=H, json={"login": login, "name": f"Тест {role}", "role": role})
    assert r.status_code == 201, r.text
    return {"X-Editor-Token": r.json()["token"]}


def test_roles_editor_cannot_publish_unreviewed_card(api):
    """Редактор готовит карточку, публикует её только проверяющий (юрист)."""
    client, _ = api
    editor, reviewer = _new_staff(client, "ivanova", "editor"), _new_staff(client, "petrov", "reviewer")
    assert client.get("/api/editor/me", headers=editor).json()["role"] == "editor"

    card = next(m for m in client.get("/api/editor/measures", headers=editor).json()["items"]
                if m["id"] == "fed-free-legal-aid")
    assert card["status"] == "published" and card["verification"] == "source_checked"

    # правка текста опубликованной карточки без проверки — нельзя
    r = client.patch("/api/editor/measures/fed-free-legal-aid", headers=editor,
                     json={"short_description": "Новый текст", "expected_version": card["version"]})
    assert r.status_code == 403
    # редактор не может сам себе поставить отметку о проверке
    r = client.patch("/api/editor/measures/fed-free-legal-aid", headers=editor,
                     json={"short_description": "Новый текст", "status": "draft", "verification": "source_checked"})
    assert r.status_code == 200 and r.json()["verification"] == "needs_expert"
    draft = r.json()
    assert client.patch("/api/editor/measures/fed-free-legal-aid", headers=editor,
                        json={"status": "published"}).status_code == 403
    # служебные поля (срок проверки) редактор менять может
    # проверяющий подтверждает и публикует
    assert client.post("/api/editor/measures/fed-free-legal-aid/approve", headers=editor, json={}).status_code == 403
    r = client.post("/api/editor/measures/fed-free-legal-aid/approve", headers=reviewer,
                    json={"expected_version": draft["version"], "publish": True})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published" and r.json()["verification"] == "source_checked"
    assert r.json()["editor"] == "Тест reviewer"

    actors = {(a["actor"], a["action"]) for a in client.get("/api/editor/audit", headers=H).json()["items"]}
    assert ("ivanova", "update") in actors and ("petrov", "approve") in actors and ("admin", "staff_create") in actors


def test_staff_management_is_admin_only_and_tokens_revocable(api):
    client, _ = api
    editor = _new_staff(client, "sidorova", "editor")
    assert client.get("/api/editor/staff", headers=editor).status_code == 403
    assert client.post("/api/editor/staff", headers=editor,
                       json={"login": "hacker", "name": "x", "role": "admin"}).status_code == 403
    assert client.post("/api/editor/staff", headers=H, json={"login": "sidorova", "name": "дубль"}).status_code == 400
    assert client.post("/api/editor/staff", headers=H, json={"login": "ok.login", "name": "x", "role": "root"}).status_code == 400
    listing = client.get("/api/editor/staff", headers=H).json()["items"]
    assert all("token" not in k for item in listing for k in item)
    assert client.delete("/api/editor/staff/sidorova", headers=H).json()["status"] == "deactivated"
    assert client.get("/api/editor/me", headers=editor).status_code == 403


def test_migrations_upgrade_legacy_database_and_match_models(tmp_path):
    """База, созданная до миграций (без alembic_version), доводится до актуальной схемы без потери данных."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from sqlalchemy import create_engine, inspect, text

    from app import db

    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    legacy = create_engine(url)
    db.metadata.create_all(legacy, tables=[t for t in db.metadata.sorted_tables if t.name not in ("staff", "demand_counters")])
    with legacy.begin() as conn:
        conn.execute(text("INSERT INTO event_counters (day, event, card_id, count) VALUES ('2026-12-01', 'x', '', 7)"))
    legacy.dispose()

    engine = db.make_engine(url)
    with engine.connect() as conn:
        assert {"staff", "demand_counters"} <= set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "0005"
        assert conn.execute(text("SELECT count FROM event_counters")).scalar() == 7
        # модели и миграции не расходятся
        assert compare_metadata(MigrationContext.configure(conn), db.metadata) == []
    db.make_engine(url)  # повторный старт ничего не ломает


def test_staff_token_rotation_and_expiry(api):
    from datetime import datetime, timedelta, timezone

    from sqlalchemy import update

    from app import db

    client, _ = api
    old = _new_staff(client, "kuznetsov", "reviewer")
    r = client.post("/api/editor/staff/kuznetsov/rotate", headers=H)
    assert r.status_code == 200
    new = {"X-Editor-Token": r.json()["token"]}
    assert client.get("/api/editor/me", headers=old).status_code == 403
    assert client.get("/api/editor/me", headers=new).json()["login"] == "kuznetsov"
    assert client.post("/api/editor/staff/kuznetsov/rotate", headers=new).status_code == 403
    assert client.post("/api/editor/staff/nobody/rotate", headers=H).status_code == 404

    with client.app.state.engine.begin() as conn:
        conn.execute(update(db.staff).where(db.staff.c.login == "kuznetsov")
                     .values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    assert client.get("/api/editor/me", headers=new).status_code == 403
    listed = next(s for s in client.get("/api/editor/staff", headers=H).json()["items"] if s["login"] == "kuznetsov")
    assert listed["expired"] is True


def test_report_resolution_is_audited(api):
    client, _ = api
    assert client.post("/api/feedback/error", json={"card_id": "fed-free-legal-aid", "reason": "outdated_info",
                                                    "comment": "сумма другая"}).status_code in (200, 201)
    report = client.get("/api/editor/review-queue", headers=H).json()["open_reports"][0]
    assert client.post(f"/api/editor/reports/{report['id']}/resolve", headers=H).json()["status"] == "resolved"
    assert client.get("/api/editor/review-queue", headers=H).json()["open_reports"] == []
    assert any(a["action"] == "report_resolve" for a in client.get("/api/editor/audit", headers=H).json()["items"])


def test_default_environment_is_closed(monkeypatch):
    for name in ("APP_ENV", "EDITOR_TOKEN", "EDITOR_TOKEN_SHA256"):
        monkeypatch.delenv(name, raising=False)
    settings = load_settings()
    assert settings.app_env == "production" and settings.editor_token_sha256 is None
    client = TestClient(create_app(replace(settings, database_url="sqlite://"), legal_fetcher=FakePortal()))
    assert client.get("/api/editor/me", headers={"X-Editor-Pin": "detinashi2026"}).status_code == 403
    assert client.get("/api/demo/demand").status_code == 404
    assert "editor_demo_hint" not in client.get("/api/config").json()
    assert "max-age" in client.get("/api/health/live").headers["Strict-Transport-Security"]


def test_unknown_environment_is_rejected(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    with pytest.raises(ValueError):
        load_settings()


def test_client_address_ignores_forwarded_header_without_trusted_proxy():
    from app.security import client_address

    assert client_address("10.0.0.1", "1.2.3.4", 0) == "10.0.0.1"
    assert client_address("10.0.0.1", "1.2.3.4", 1) == "1.2.3.4"
    # клиент дописал свой адрес слева: верим только записи своего прокси
    assert client_address("10.0.0.1", "9.9.9.9, 1.2.3.4", 1) == "1.2.3.4"
    assert client_address("10.0.0.1", "9.9.9.9, 1.2.3.4, 10.0.0.2", 2) == "1.2.3.4"
    assert client_address("10.0.0.1", None, 1) == "10.0.0.1"


def test_rate_limit_is_per_client_behind_proxy():
    client, _ = make_client(rate_limit_per_minute=2, trusted_proxy_hops=1)
    for _ in range(2):
        assert client.get("/api/config", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.get("/api/config", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    assert client.get("/api/config", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200


def test_scheduled_sync_skips_when_recently_done(api):
    client, _ = api
    legal = client.app.state.legal
    assert legal.scheduled_sync(24) is not None
    assert legal.scheduled_sync(24) is None
