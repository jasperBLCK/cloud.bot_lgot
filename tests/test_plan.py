from datetime import date

from app.engine import evaluate_measures
from app.models import SurveyInput
from tests.scenarios import _load_seed

TODAY = date(2026, 12, 10)
BASE = dict(region="Смоленская область", registration_region="Смоленская область", status="grad_orphan",
            study_status="full_time_budget", employment_status="employed", housing_status="no_housing")


def plan(**answers):
    return evaluate_measures(_load_seed(), SurveyInput(**{**BASE, **answers}), today=TODAY).action_plan


def by_id(p, kind):
    return {d.measure_id: d for d in p.deadlines if d.kind == kind}


def test_age_limit_without_birth_month_is_honest_interval():
    d = by_id(plan(age=22), "age_limit")["fed-free-legal-aid"]
    assert (d.months_min, d.months_max, d.exact, d.urgency) == (0, 12, False, "soon")
    assert "меньше 12 месяцев" in d.text and d.boundary_age == 23 and not d.retained


def test_birth_month_gives_months_left():
    d = by_id(plan(age=22, birth_month=5), "age_limit")["fed-free-legal-aid"]
    assert (d.months_min, d.months_max, d.exact) == (5, 5, True) and "примерно 5 месяцев" in d.text
    far = by_id(plan(age=19, birth_month=3), "age_limit")["fed-free-legal-aid"]
    assert far.months_min == 3 + 36 and far.urgency == "later"


def test_birthday_in_current_month_stays_interval():
    d = by_id(plan(age=22, birth_month=12), "age_limit")["fed-free-legal-aid"]
    assert not d.exact and (d.months_min, d.months_max) == (0, 12)


def test_boundary_age_is_urgent_and_retained_right_is_mentioned():
    limits = by_id(plan(age=23), "age_limit")
    assert limits["fed-free-legal-aid"].urgency == "now"
    assert limits["fed-social-stipend"].retained and "может сохраняться" in limits["fed-social-stipend"].text
    assert plan(age=22).deadlines[0].kind == "age_limit"


def test_no_deadline_for_measures_without_age_limit():
    ids = {d.measure_id for d in plan(age=20).deadlines}
    assert "fed-housing-right" not in ids and "fed-graduation-allowance" not in ids


def test_future_measure_only_when_other_conditions_fit():
    start = by_id(plan(age=21), "age_start")["fed-housing-payment"]
    assert start.boundary_age == 23 and (start.months_min, start.months_max) == (12, 24)
    assert "от 1 года до 2 лет" in start.text
    assert "fed-housing-payment" not in by_id(plan(age=21, housing_status="has_housing"), "age_start")
    assert "fed-housing-right" in by_id(plan(age=17), "age_start")


def test_unknown_age_gives_no_deadlines_and_steps_keep_card_text():
    p = plan(age=None)
    assert p.deadlines == []
    college = next(s for s in p.steps if s.where.startswith("Учебное заведение"))
    assert [i.title for i in college.items] == college.measures
    stipend = next(i for i in college.items if i.measure_id == "fed-social-stipend")
    assert stipend.deadline_note and stipend.actions and stipend.clarify


def test_api_accepts_birth_month_and_rejects_bad_one():
    from tests.test_api import make_client

    client, _ = make_client(app_env="demo")
    ok = client.post("/api/evaluate", json={**BASE, "age": 22, "birth_month": 5})
    assert ok.status_code == 200 and ok.json()["action_plan"]["deadlines"]
    assert client.post("/api/evaluate", json={"birth_month": 13}).status_code == 422
    assert client.post("/api/analytics/event", json={"event": "plan_printed"}).status_code == 200
