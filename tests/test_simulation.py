from tests.test_api import H, make_client


ARTEM = {"region": "Смоленская область", "registration_region": "Смоленская область", "age": 19,
         "status": "grad_orphan", "study_status": "full_time_budget", "employment_status": "employed",
         "housing_status": "no_housing"}
GRAD = "fed-graduation-allowance"


def test_speech_example_and_simulation_do_not_change_live_counters():
    client, _ = make_client()
    end = {**ARTEM, "graduating": "yes", "continuing_budget": "no"}
    for before, after, start, finish in [
        (ARTEM, end, "needs_clarification", "matched"),
        (end, {**end, "continuing_budget": "yes"}, "matched", "excluded"),
        (end, {**end, "continuing_budget": "unknown"}, "matched", "needs_clarification"),
    ]:
        result = client.post("/api/simulate", json={"before": before, "after": after}).json()
        change, = result["changes"]
        assert change["measure_id"] == GRAD
        assert (change["before"]["level"], change["after"]["level"]) == (start, finish)
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0


def test_unreleased_cards_do_not_leak_into_comparison_or_readiness():
    client, _ = make_client(app_env="production")
    out = client.post("/api/simulate", json={"before": ARTEM, "after": {"status": "other"}}).json()
    assert out["changes"] == [] and out["coverage_notice"] and GRAD not in str(out)
    assert client.post("/api/documents/readiness", json={"survey": ARTEM, "selected": {GRAD: 1}}).status_code == 409
    assert client.get("/api/editor/quality").status_code == 403
    report = client.get("/api/editor/quality", headers=H).json()
    assert report["total"] == 13 and report["drafts"] == 2
    assert report["pilot_ready"] == 0 and len(report["blocked"]) == report["published"]


def test_checklist_reuses_passport_and_keeps_conditional_documents_separate():
    client, _ = make_client()
    body = {"survey": ARTEM, "selected": {GRAD: 1, "fed-social-stipend": 1}}
    plan = client.post("/api/plan", json=body).json()
    passport, = [d for d in plan["documents"] if d["name"] == "Паспорт"]
    assert len(passport["measure_ids"]) == 2
    key = passport["key"]
    result = client.post("/api/documents/readiness", json={**body, "states": {key: "ready"}}).json()
    assert result["ready_count"] == 1 and result["ready"] == [passport]
    assert result["clarify"] and result["prepare"]
    assert result["total"] == len(plan["documents"])
    assert client.post("/api/documents/readiness", json={**body, "states": {"old": "ready"}}).status_code == 409
    assert client.post("/api/documents/readiness", json={**body, "states": {key: "12345"}}).status_code == 422
