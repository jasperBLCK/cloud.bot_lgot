import pytest

from app.models import DEMO_CHECKS, Measure
from tests.scenarios import _load_seed
from tests.test_api import H, make_client


STUDENT = {"region": "Смоленская область", "age": 20, "status": "grad_orphan",
           "study_status": "full_time_budget", "employment_status": "employed", "housing_status": "renting"}
GRAD = "fed-graduation-allowance"
PAY = "fed-housing-payment"
JOB = "fed-unemployment-benefit"


def test_legacy_demo_has_same_checks_as_fresh_seed():
    for card in _load_seed():
        if card.id in DEMO_CHECKS:
            data = card.model_dump()
            del data["rules"]["checks"]
            assert Measure(**data).rules.checks == card.rules.checks == DEMO_CHECKS[card.id]


@pytest.mark.parametrize("card,profile,first,answer,second,expected", [
    (GRAD, STUDENT, "graduating", "yes", "continuing_budget", "no"),
    (PAY, {**STUDENT, "age": 24}, "housing_list", "yes", "income_confirmed", "yes"),
])
def test_only_ask_next_relevant_question(card, profile, first, answer, second, expected):
    client, _ = make_client()

    def fields(**extra):
        result = client.post("/api/survey/questions", json={**profile, **extra}).json()
        return [q["field"] for q in result if card in q["measure_ids"]]

    assert fields() == [first]
    assert fields(**{first: "skip"}) == []
    assert fields(**{first: "no"}) == []
    assert fields(**{first: answer}) == [second]
    for value, group in (("unknown", "needs_clarification"), (expected, "matched")):
        out = client.post("/api/evaluate", json={**profile, first: answer, second: value}).json()
        assert card in {i["measure"]["id"] for i in out[group]}


def test_previous_unemployment_is_not_first_registration():
    client, _ = make_client()
    profile = {**STUDENT, "study_status": "not_studying", "employment_status": "seeking_first_job"}
    for answer, group in (("unknown", "needs_clarification"), ("yes", "excluded"), ("no", "matched")):
        out = client.post("/api/evaluate", json={**profile, "previously_unemployed": answer}).json()
        assert JOB in {i.get("measure", i)["id"] for i in out[group]}
    assert client.post("/api/evaluate", json={"income_confirmed": "12345"}).status_code == 422


def test_selected_plan_groups_visit_and_rechecks_versions():
    client, _ = make_client()
    survey = {**STUDENT, "registration_region": "Не включать в памятку"}
    payload = {"selected": {GRAD: 1, "fed-social-stipend": 1}, "survey": survey}
    result = client.post("/api/plan", json=payload).json()
    assert len(result["action_plan"]["steps"]) == 1
    assert result["first_visit"].startswith("Учебное заведение")
    assert survey["registration_region"] not in result["memo"]
    assert any(d["confirm_first"] for d in result["documents"])
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0
    denied = {**payload, "survey": {**survey, "graduating": "no"}}
    assert client.post("/api/plan", json=denied).status_code == 409
    client.patch(f"/api/editor/measures/{GRAD}", headers=H, json={"priority": 90})
    assert client.post("/api/plan", json=payload).status_code == 409
    assert client.post("/api/plan", json={**payload, "selected": {"smol-demo-draft-card": 1}}).status_code == 409


def test_preview_compares_without_writing():
    client, _ = make_client()
    path = f"/api/editor/measures/{PAY}/preview"
    body = {"expected_version": 1, "changes": {"age_min": 24}}
    assert client.post(path, json=body).status_code == 403
    result = client.post(path, headers=H, json=body).json()
    assert result["synthetic"] and result["tested"] >= 12
    assert result["rules"]["checks"] == DEMO_CHECKS[PAY]
    assert any(d["before"]["level"] == "matched" and d["after"]["level"] == "excluded"
               for d in result["differences"] if d["profile"]["age"] == 23)
    assert client.post(path, headers=H, json={**body, "expected_version": 2}).status_code == 409
    assert client.post(path, headers=H, json={**body, "changes": {"age_max": 18}}).status_code == 400
    assert client.post(path, headers=H, json={**body, "changes": {}}).json()["differences"] == []
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0
    cards = client.get("/api/editor/measures", headers=H).json()["items"]
    assert next(c for c in cards if c["id"] == PAY)["version"] == 1
