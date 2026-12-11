"""Приёмка перехода от демонстрации к пилоту и работа с неполной анкетой."""
import pytest

from app.config import DEMO_EDITOR_PIN, _sha256, pilot_today
from app.engine import evaluate_measures
from app.models import LegalRef, MeasureUpdate, SurveyInput
from tests.scenarios import FIXED_TODAY, _load_seed
from tests.test_api import H, _new_staff, make_client

CARD = "fed-housing-right"
PATH = f"/api/editor/measures/{CARD}"
SURVEY = dict(region="Смоленская область", registration_region="Смоленская область", age=19,
              status="orphan", study_status="full_time_budget", housing_status="no_housing")


def catalog(client):
    response = client.get("/api/catalog")
    assert response.status_code == 200
    return {i["measure"]["id"]: i for i in response.json()["items"]}


def test_catalog_is_officially_sourced_and_does_not_count_as_a_survey():
    client, _ = make_client(app_env="demo")
    cards = catalog(client)
    assert CARD in cards and "smol-transport-benefit" in cards
    assert not any(key.startswith("smol-demo-") for key in cards)
    assert all(i["match_level"] == "needs_clarification" and i["legal_basis"] for i in cards.values())
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0
    assert client.get("/api/editor/demand", headers=H).json()["totals"]["surveys"] == 0
    assert client.patch(PATH, headers=H, json={"status": "archived"}).status_code == 200
    assert CARD not in catalog(client)


def test_production_publication_requires_explicit_review_even_for_old_demo_data():
    client, _ = make_client(app_env="production")
    editor = _new_staff(client, "edition", "editor")
    reviewer = _new_staff(client, "review", "reviewer")
    queue = client.get("/api/editor/review-queue", headers=editor).json()["items"]
    assert next(item for item in queue if item["id"] == CARD)["hidden_from_users"]
    assert not catalog(client)
    result = client.post("/api/evaluate", json=SURVEY).json()
    assert result["fallback_guidance"] and not result["matched"] and not result["needs_clarification"]
    assert not result["action_plan"]["deadlines"] and not result["excluded"]

    assert client.post(PATH + "/approve", headers=editor, json={"publish": True}).status_code == 403
    response = client.post(PATH + "/approve", headers=reviewer, json={
        "publish": True, "for_pilot": True, "expected_version": client.app.state.store.get(CARD).version})
    assert response.status_code == 200, response.text
    card = response.json()
    assert not card["is_demo"] and card["verified_at"] == pilot_today().isoformat()
    assert set(catalog(client)) == {CARD}
    assert [i["measure"]["id"] for i in client.post("/api/evaluate", json=SURVEY).json()["matched"]] == [CARD]
    assert client.patch(PATH, headers=editor, json={"next_review_at": "2099-12-01"}).status_code == 403
    assert client.patch(PATH, headers=reviewer, json={"title": "Изменение без проверки"}).status_code == 403

    draft = client.patch(PATH, headers=editor, json={"status": "draft", "title": "Новая редакция",
                                                   "verification": "source_checked", "verified_at": "2026-12-11"}).json()
    assert not draft["verified_at"] and draft["verification"] == "needs_expert"
    assert not catalog(client)
    assert client.post(PATH + "/approve", headers=reviewer, json={
        "publish": True, "for_pilot": True, "expected_version": draft["version"]}).status_code == 200
    assert catalog(client)[CARD]["measure"]["title"] == "Новая редакция"
    assert client.post(PATH + "/rollback/1", headers=reviewer).json()["status"] == "draft"
    assert not catalog(client)


def test_production_creation_cannot_skip_review_or_use_unverified_second_basis():
    client, _ = make_client(app_env="production")
    card = client.app.state.store.get(CARD).model_dump()
    card.update(id="new-card", verification="source_checked", is_demo=False)
    assert client.post("/api/editor/measures", headers=H, json=card).status_code == 403
    card["status"] = "draft"
    card["legal_refs"][0]["checked_fingerprint"] = "0" * 64
    card["legal_refs"].append({"act_id": "159-FZ", "article": "999"})
    draft = client.post("/api/editor/measures", headers=H, json=card).json()
    assert draft["is_demo"] and draft["verification"] == "needs_expert"
    assert draft["legal_refs"][0]["checked_fingerprint"] == client.app.state.store.get(CARD).legal_refs[0].checked_fingerprint
    assert client.post("/api/editor/measures/new-card/approve", headers=H, json={"publish": True}).status_code == 400
    assert not catalog(client)
    edited = client.patch("/api/editor/measures/new-card", headers=H, json={"legal_refs": card["legal_refs"][:1]})
    assert edited.status_code == 200 and not catalog(client)
    approved = client.post("/api/editor/measures/new-card/approve", headers=H, json={
        "publish": True, "for_pilot": True, "expected_version": edited.json()["version"]})
    assert approved.status_code == 200 and set(catalog(client)) == {"new-card"}


def test_demo_config_never_shows_a_hint_for_custom_credentials():
    for env, secret, hint in [("demo", DEMO_EDITOR_PIN, True), ("demo", "custom", False), ("production", "custom", False)]:
        client, _ = make_client(app_env=env, editor_token_sha256=_sha256(secret))
        cfg = client.get("/api/config").json()
        assert cfg["demo"] == (env == "demo")
        assert ("editor_demo_hint" in cfg) == hint


def test_feedback_does_not_save_free_text_and_requires_published_id():
    client, _ = make_client(app_env="demo")
    text = "Посторонний текст из старой версии формы"
    body = {"reason": "other", "comment": text}
    for ref in (text, "smol-demo-draft-card"):
        assert client.post("/api/feedback/error", json={**body, "card_id": ref}).status_code == 404
    sent = client.post("/api/feedback/error", json={**body, "card_id": CARD})
    assert sent.status_code == 200 and text not in str(sent.json())
    reports = client.get("/api/editor/review-queue", headers=H).json()["open_reports"]
    assert len(reports) == 1 and reports[0]["reason"] == "other" and text not in str(reports)


@pytest.mark.parametrize("url", [
    "https://www.gosuslugi.ru.evil.example/", "http://www.gosuslugi.ru/",
    "https://example.com@www.gosuslugi.ru/", "https://example.com\\.gov.ru", "javascript:void(0)",
])
def test_instructions_must_be_https_links_to_public_agencies(url):
    with pytest.raises(ValueError):
        MeasureUpdate(instruction_url=url)
    assert MeasureUpdate(instruction_url="https://www.gosuslugi.ru/service").instruction_url


def test_best_question_is_relevant_and_respects_an_explicit_skip():
    card = next(m for m in _load_seed() if m.id == CARD)
    profile = SurveyInput(**SURVEY)
    for registration in ("unknown", "skip"):
        unknown = profile.model_copy(update={"registration_region": registration})
        result = evaluate_measures([card], unknown, today=FIXED_TODAY)
        assert not result.matched and result.needs_clarification
        assert result.action_plan.next_best_field == ("registration_region" if registration == "unknown" else None)
        assert result.action_plan.next_best_count == (1 if registration == "unknown" else 0)
    rejected = profile.model_copy(update={"registration_region": "unknown", "status": "other", "age": None})
    assert evaluate_measures([card], rejected, today=FIXED_TODAY).action_plan.next_best_question is None


def test_exact_age_boundary_requires_clarification_instead_of_confirmed_match():
    card = next(m for m in _load_seed() if m.id == "fed-free-legal-aid")
    result = evaluate_measures([card], SurveyInput(status="orphan", age=23), today=FIXED_TODAY)
    assert result.needs_clarification and not result.matched
    assert result.action_plan.deadlines[0].needs_clarification
    assert result.action_plan.next_best_field is None


def test_partial_legal_basis_cannot_enter_either_public_route():
    client, _ = make_client(app_env="demo")
    card = client.app.state.store.get(CARD)
    client.app.state.store.update(CARD, MeasureUpdate(
        legal_refs=[*card.legal_refs, LegalRef(act_id="159-FZ", article="999")]))
    assert CARD not in catalog(client)
    body = client.post("/api/evaluate", json=SURVEY).json()
    assert all(i["measure"]["id"] != CARD for i in body["matched"] + body["needs_clarification"])
    queue = client.get("/api/editor/review-queue", headers=H).json()["items"]
    assert next(item for item in queue if item["id"] == CARD)["hidden_from_users"]


def test_old_snapshot_cannot_bring_a_removed_article_back_into_publication():
    client, portal = make_client(app_env="demo")
    portal.docs["159-FZ"] = ("01.02.2027", {"6": "Другая статья."})
    assert client.post("/api/editor/legal/sync", headers=H).status_code == 200
    assert client.app.state.store.get(CARD).legal_state == "missing"
    assert client.post(PATH + "/legal-ack", headers=H, json={}).status_code == 400
    assert CARD not in catalog(client)


def test_invalid_dates_are_rejected_on_publication():
    client, _ = make_client(app_env="demo")
    for patch in ({"verified_at": "2099-01-01"}, {"data_collected_at": "не дата"},
                  {"next_review_at": "2024-01-01"}, {"legal_refs": None}):
        assert client.patch(PATH, headers=H, json=patch).status_code == 400


def test_skip_age_does_not_prompt_again():
    card = next(m for m in _load_seed() if m.id == "fed-free-legal-aid")
    for mode, field in (("unknown", "age"), ("skip", None)):
        survey = SurveyInput(age=None, age_response=mode, status="orphan")
        result = evaluate_measures([card], survey, today=FIXED_TODAY)
        assert not result.matched and result.action_plan.next_best_field == field


def test_change_in_one_source_is_not_ignored_when_another_is_down():
    client, portal = make_client(app_env="demo")
    portal.down = {"159-FZ"}
    response = client.post("/api/editor/legal/sync", headers=H).json()
    assert "159-FZ" in response["errors"]
    assert "fed-unemployment-benefit" in {i["id"] for i in response["held"]}
    assert "fed-unemployment-benefit" not in catalog(client)


def test_late_legal_sync_cannot_overwrite_a_newer_revision():
    from app.storage import VersionConflict

    client, _ = make_client(app_env="demo")
    store = client.app.state.store
    card = store.get(CARD)
    edited = store.update(CARD, MeasureUpdate(
        status="draft", legal_refs=[LegalRef(act_id="159-FZ", article="8.1")]))
    with pytest.raises(VersionConflict):
        store.set_legal_state(CARD, "changed", "Старая привязка", card.legal_refs, expected_version=card.version)
    assert store.get(CARD) == edited


def test_question_preview_only_asks_for_relevant_fields_without_counting_a_survey():
    client, _ = make_client(app_env="demo")

    def questions(**answers):
        r = client.post("/api/evaluate?preview=true", json={**SURVEY, **answers})
        assert r.status_code == 200
        return r.json()["action_plan"]["relevant_questions"]

    assert "employment_status" not in questions()
    assert "employment_status" in questions(study_status="not_studying")
    assert questions(status="other") == []
    assert questions(housing_status="has_housing", registration_region=None) == []
    assert client.get("/api/analytics/summary").json()["counters"]["survey_completed"] == 0
    assert client.get("/api/editor/demand", headers=H).json()["totals"]["surveys"] == 0
