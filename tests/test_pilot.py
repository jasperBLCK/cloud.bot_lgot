from datetime import date, timedelta

from tests.test_api import H, make_client


CARD = "/api/editor/measures/fed-housing-right"
PROFILE = {"age": 19, "status": "orphan", "housing_status": "renting", "region": "Москва"}


def test_production_requires_explicit_versioned_release_and_invalidates_changes():
    client, _ = make_client(app_env="production")

    def result():
        return client.post("/api/evaluate", json=PROFILE).json()

    empty = result()
    assert empty["coverage_notice"] and empty["audit"]["active_evaluated"] == 0
    assert not empty["excluded"] and not empty["action_plan"]["deadlines"]
    assert client.post("/api/survey/questions", json={}).json() == []
    assert client.post(CARD + "/approve", headers=H, json={"for_pilot": True}).status_code == 409
    today = date.today()
    updated = client.patch(CARD, headers=H, json={
        "data_collected_at": (today - timedelta(days=2)).isoformat(),
        "next_review_at": (today + timedelta(days=60)).isoformat(),
        "pilot_approved": True, "is_demo": False,
    }).json()
    assert not updated["pilot_approved"]
    ordinary = client.post(CARD + "/approve", headers=H, json={"publish": True}).json()
    assert not result()["matched"]
    release = {"for_pilot": True, "expected_version": ordinary["version"], "publish": True}
    assert client.post(CARD + "/approve", headers=H, json=release).status_code == 200
    assert client.post(CARD + "/approve", headers=H, json=release).status_code == 409
    assert [i["measure"]["id"] for i in result()["matched"]] == ["fed-housing-right"]
    client.patch(CARD, headers=H, json={"short_description": "Исправление порядка подачи."})
    assert not result()["matched"]


def test_pilot_rejects_future_collection_date():
    client, _ = make_client(app_env="production")
    card = client.patch(CARD, headers=H, json={"data_collected_at": "2099-01-01"}).json()
    answer = client.post(CARD + "/approve", headers=H,
                         json={"expected_version": card["version"], "for_pilot": True})
    assert answer.status_code == 400 and "дат" in answer.json()["detail"]


def test_follow_ups_respect_refusals_and_rejections_without_counting_completion():
    client, _ = make_client()
    profile = {**PROFILE, "study_status": "skip", "housing_status": "unknown"}
    assert client.post("/api/survey/questions", json={**profile, "status": "other"}).json() == []
    questions = client.post("/api/survey/questions", json=profile).json()
    assert [q["field"] for q in questions] == ["employment_status"]
    skipped = client.post("/api/survey/questions", json={**profile, "age": None}).json()
    assert "age" not in {q["field"] for q in skipped}
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0
    plan = client.post("/api/evaluate", json=profile).json()["action_plan"]
    assert plan["follow_ups"] == questions
    assert all(step["visit_script"] and step["measures"][0] in step["visit_script"] for step in plan["steps"])
    assert any(step["documents_to_confirm"] for step in plan["steps"])


def test_free_text_does_not_enter_feedback_queue():
    client, _ = make_client()
    payload = {"card_id": "fed-housing-right", "comment": "private@example.org", "reason": "wrong_match"}
    assert client.post("/api/feedback/error", json=payload).json()["report"]["comment"] == ""
    assert client.post("/api/feedback/error", json={**payload, "card_id": payload["comment"]}).status_code == 404
    reports = client.get("/api/editor/review-queue", headers=H).json()["open_reports"]
    assert len(reports) == 1 and reports[0]["comment"] == ""
