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
    settings = replace(
        load_settings(),
        app_env="production",
        database_url="sqlite://",
        editor_token_sha256=hashlib.sha256(TOKEN.encode()).hexdigest(),
        **overrides,
    )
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
