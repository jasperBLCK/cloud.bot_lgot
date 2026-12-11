"""Карта спроса: агрегация, защита малых чисел и отсутствие персональных данных в базе."""
import itertools
from collections import Counter
from datetime import date

from sqlalchemy import inspect, select

from app import db
from app.demand import (
    _CARD_VOCAB, _VOCAB, FIELDS, MIN_BASE, MIN_CELL, DemandMap, build_report, clamp_days, clarify_causes, mask,
    normalize_region, observe,
)
from app.engine import evaluate_measures
from app.models import SurveyInput
from tests.scenarios import FIXED_TODAY, _load_seed
from tests.test_api import H, make_client

FULL = {"region": "Смоленская область", "registration_region": "Смоленская область", "age": 20,
        "status": "orphan", "study_status": "not_studying", "employment_status": "seeking_first_job",
        "housing_status": "no_housing"}


def send(client, n=1, **changes):
    for _ in range(n):
        assert client.post("/api/evaluate", json={**FULL, **changes}).status_code == 200


def live(client, days=30):
    r = client.get(f"/api/editor/demand?days={days}", headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def table_rows(client, table):
    with client.app.state.engine.connect() as conn:
        return conn.execute(select(table)).all()


# --- защита малых чисел ---

def test_mask_hides_small_cells_and_blocks_subtraction():
    assert mask({"a": 100, "b": 0}) == {"a": 100, "b": 0}
    # одна малая ячейка: вместе с ней скрывается наименьшая видимая, иначе её дал бы итог минус видимые
    assert mask({"a": 100, "b": 40, "c": 3}) == {"a": 100, "b": None, "c": None}
    # две малые ячейки в сумме не меньше порога — остальные можно показывать
    assert mask({"a": 100, "b": 3, "c": 4}) == {"a": 100, "b": None, "c": None}
    assert mask({"a": 2, "b": 1}) == {"a": None, "b": None}
    for values in ({"a": 50, "b": 7, "c": 1}, {"a": 9, "b": 4, "c": 4, "d": 0}, {"a": 5, "b": 1}, {"a": 1}):
        shown = mask(values)
        hidden = [key for key, n in shown.items() if n is None]
        assert all(n is None or n == 0 or n >= MIN_CELL for n in shown.values())
        # скрытое нельзя получить вычитанием: либо скрыто всё ненулевое, либо скрытая сумма не меньше порога
        everything = len(hidden) == sum(1 for n in values.values() if n)
        assert not hidden or everything or (len(hidden) >= 2 and sum(values[key] for key in hidden) >= MIN_CELL)


def test_report_hides_small_numbers_and_refuses_conclusions():
    client, _ = make_client()
    send(client, MIN_CELL - 2)
    report = live(client)
    assert report["totals"]["surveys"] is None and report["regions"] == []
    assert report["regions_small"] == {"hidden": True, "requests": None}
    assert all(q["known"] is None for q in report["questions"])
    assert [i["kind"] for i in report["insights"]] == ["not_enough_data"]


def test_rare_region_is_not_listed_and_cannot_be_derived():
    client, _ = make_client()
    send(client, 40)
    send(client, 12, region="Москва", registration_region="Москва")
    send(client, 2, region="Чукотский автономный округ", registration_region="Чукотский автономный округ")
    report = live(client)
    listed = {r["region"]: r for r in report["regions"]}
    assert "Чукотский автономный округ" not in listed and "Чукотский" not in str(report)
    # вместе с редким регионом скрыт наименьший из остальных, поэтому вычитание из итога даёт сумму двух
    assert set(listed) == {"Смоленская область"} and listed["Смоленская область"]["requests"] == 40
    assert report["regions_small"]["requests"] == 14 and report["totals"]["surveys"] == 54


# --- агрегация ---

def test_clarify_causes_match_engine_for_every_answer_combination():
    measures = _load_seed()
    grid = itertools.product(
        ["Смоленская область", "Москва", "unknown"], ["Смоленская область", "Другой регион", "skip"],
        [None, 17, 20, 24], ["orphan", "other", "unknown"], ["full_time_budget", "not_studying", "skip"],
        ["seeking_first_job", "employed", "unknown"], ["no_housing", "has_housing", "skip"],
    )
    checked = 0
    for values in grid:
        survey = SurveyInput(**dict(zip(FIELDS, values)))
        result = evaluate_measures(measures, survey, today=FIXED_TODAY)
        for item in result.needs_clarification:
            assert len(clarify_causes(item.measure, survey)) == len(item.missing_or_clarify), (values, item.measure.id)
            checked += 1
        for item in result.matched:
            assert clarify_causes(item.measure, survey) == []
    assert checked > 1000


def test_report_counts_measures_causes_and_answer_types():
    client, _ = make_client(app_env="demo")
    send(client, 30)
    send(client, 10, status="unknown")
    send(client, 6, employment_status="skip")
    report = live(client)
    assert report["totals"]["surveys"] == 46
    aid = next(m for m in report["measures"] if m["id"] == "fed-free-legal-aid")
    assert (aid["matched"], aid["clarify"], aid["shown"]) == (36, 10, 46)
    assert aid["causes"] == [{"field": "status", "label": "Социальный статус", "n": 10}]
    status = next(q for q in report["questions"] if q["field"] == "status")
    assert (status["known"], status["unknown"], status["skip"]) == (36, 10, 0)
    assert status["unknown_share"] == round(10 / 46, 3) and status["clarify_impressions"] >= 10
    work = next(q for q in report["questions"] if q["field"] == "employment_status")
    assert work["skip"] == 6 and work["unknown"] == 0
    kinds = {i["kind"]: i for i in report["insights"]}
    assert kinds["question"]["target"] == "status"


def test_unsupported_region_becomes_next_region_recommendation():
    client, _ = make_client()
    send(client, 20)
    for region, n in (("Ярославская область", 14), ("Москва", 9)):
        for _ in range(n):
            # анкета считает результат после первого же ответа — так регион виден, даже если человек ушёл
            client.post("/api/evaluate", json={"region": region})
        send(client, 6, region=region, registration_region=region)
    report = live(client)
    regions = {r["region"]: r for r in report["regions"]}
    assert regions["Ярославская область"]["requests"] == 14 and regions["Ярославская область"]["completed"] == 6
    assert regions["Ярославская область"]["supported"] is False and regions["Смоленская область"]["supported"] is True
    assert report["totals"]["unsupported_region"] == 12
    first = report["insights"][0]
    assert first["kind"] == "next_region" and first["target"] == "Ярославская область"


def test_partial_answers_feed_the_funnel_but_not_the_totals():
    client, _ = make_client()
    for _ in range(40):
        client.post("/api/analytics/event", json={"event": "session_started"})
    for _ in range(30):
        client.post("/api/evaluate", json={"region": "Смоленская область"})
    for _ in range(12):
        client.post("/api/evaluate", json={k: FULL[k] for k in ("region", "registration_region", "age", "status")})
    client.post("/api/evaluate", json={})
    report = live(client)
    assert report["totals"]["surveys"] == 0 and report["totals"]["sessions"] == 40
    steps = {s["step"]: s["n"] for s in report["funnel"]}
    assert (steps["start"], steps["region"], steps["age"], steps["status"], steps["study_status"]) == (40, 30, 12, 12, 0)
    assert "registration_region" not in steps  # пропуск возраста неотличим от «ещё не ответил»


def test_cards_views_and_complaints():
    client, _ = make_client(app_env="demo")
    send(client, 40)
    for _ in range(20):
        client.post("/api/analytics/event", json={"event": "card_viewed", "card_id": "fed-housing-right"})
    for _ in range(6):
        client.post("/api/analytics/event", json={"event": "instruction_clicked", "card_id": "fed-housing-right"})
        client.post("/api/feedback/error", json={"card_id": "fed-housing-right", "reason": "unclear_text",
                                                 "comment": "ничего не понял"})
    card = next(m for m in live(client)["measures"] if m["id"] == "fed-housing-right")
    assert (card["shown"], card["views"], card["source_clicks"], card["reports"]) == (40, 20, 6, 6)
    assert card["open_rate"] == 0.5 and card["report_rate"] == 0.3
    assert card["report_reasons"] == [{"reason": "unclear_text", "label": "непонятный текст", "n": 6}]


def test_lost_impressions_after_law_change():
    client, _ = make_client(app_env="demo")
    held = client.post("/api/editor/legal/sync", headers=H).json()["held"]
    assert "fed-unemployment-benefit" in [h["id"] for h in held]
    send(client, 35)
    report = live(client)
    card = next(m for m in report["measures"] if m["id"] == "fed-unemployment-benefit")
    assert card["lost"] == 35 and card["lost_reason"] == "law_changed" and card["shown"] == 0 and card["hidden_now"]
    assert report["totals"]["hold_affected"] == 35
    assert any(i["kind"] == "lost_impressions" and i["target"] in [h["id"] for h in held]
               for i in report["insights"])


def test_lost_impressions_are_split_by_reason_and_archived_card_is_not_called_restored():
    measures = _load_seed()
    card = "fed-housing-right"
    rows = [("2026-12-10", "survey", "total", "", 60), ("2026-12-01", "lost", card, "law_changed", 8),
            ("2026-12-09", "lost", card, "review_overdue", 40)]
    report = build_report(rows, measures, 30, date(2026, 12, 10))
    row = next(m for m in report["measures"] if m["id"] == card)
    assert row["lost"] == 48 and row["lost_reasons"] == {"law_changed": 8, "review_overdue": 40}
    by_title = {i["title"]: i for i in report["insights"] if i["kind"] == "lost_impressions"}
    assert "8 раз" in by_title["Карточка снята после изменения закона, а её ждут"]["evidence"]
    assert "40 раз" in by_title["Карточка скрыта из-за просроченной проверки, а её ждут"]["evidence"]

    archived = [m.model_copy(update={"status": "archived"}) if m.id == card else m for m in measures]
    report = build_report(rows, archived, 30, date(2026, 12, 10))
    row = next(m for m in report["measures"] if m["id"] == card)
    assert row["hidden_now"] and not row["published"]
    assert all("возвращена" not in i["action"] for i in report["insights"])


def test_reason_breakdown_does_not_reveal_a_hidden_card_total():
    rows = [("2026-12-10", "survey", "total", "", 60), ("2026-12-10", "lost", "fed-housing-right", "law_changed", 3),
            ("2026-12-10", "lost", "fed-social-stipend", "law_changed", 20),
            ("2026-12-10", "lost", "fed-free-legal-aid", "law_changed", 50)]
    report = build_report(rows, _load_seed(), 30, date(2026, 12, 10))
    cards = {m["id"]: m for m in report["measures"]}
    # редкая ячейка скрыта вместе с наименьшей соседней; разбивка по причинам не должна выдать ни одну из них
    for card in ("fed-housing-right", "fed-social-stipend"):
        assert cards[card]["lost"] is None and set(cards[card]["lost_reasons"].values()) == {None}
    assert cards["fed-free-legal-aid"]["lost_reasons"]["law_changed"] == 50 and report["totals"]["lost_impressions"] == 73
    assert "20" not in str([i for i in report["insights"] if i["kind"] == "lost_impressions"])


def test_periods_cannot_be_subtracted_down_to_one_day():
    assert [clamp_days(d) for d in (-3, 1, 7, 8, 18, 19, 30, 31, 60, 61, 500)] == [7, 7, 7, 7, 7, 30, 30, 30, 30, 90, 90]
    client, _ = make_client()
    assert {live(client, d)["period"]["days"] for d in range(1, 120)} == {7, 30, 90}


def test_period_is_never_shorter_than_a_week_and_old_days_drop_out():
    measures = _load_seed()
    rows = [("2026-12-10", "survey", "total", "", 50), ("2026-11-01", "survey", "total", "", 70)]
    week = build_report(rows, measures, 1, date(2026, 12, 10))
    assert week["period"] == {"days": 7, "from": "2026-12-04", "to": "2026-12-10"}
    assert week["totals"]["surveys"] == 50
    assert build_report(rows, measures, 90, date(2026, 12, 10))["totals"]["surveys"] == 120


# --- приватность ---

SECRETS = ["Иванов Иван Иванович", "паспорт 6601 123456", "+7 900 123-45-67", "ivanov@example.com"]


def test_nothing_personal_reaches_the_counters():
    client, _ = make_client(app_env="demo")
    hostile = {"region": SECRETS[0], "registration_region": SECRETS[1], "age": 19, "status": SECRETS[2],
               "study_status": SECRETS[3], "employment_status": "employed", "housing_status": "renting"}
    headers = {"X-Forwarded-For": "203.0.113.77", "User-Agent": "secret-agent/1.0", "Cookie": "sid=abc123"}
    for _ in range(8):
        assert client.post("/api/evaluate", json=hostile, headers=headers).status_code == 200
        client.post("/api/analytics/event", json={"event": "card_viewed", "card_id": SECRETS[0]}, headers=headers)
        client.post("/api/analytics/event", json={"event": "instruction_clicked", "card_id": SECRETS[3]})
        client.post("/api/feedback/error", json={"card_id": SECRETS[1], "reason": "other", "comment": SECRETS[2]})
    send(client, 8)

    columns = {c["name"] for c in inspect(client.app.state.engine).get_columns("demand_counters")}
    assert columns == {"day", "metric", "key", "detail", "count"}
    card_ids = {m.id for m in _load_seed()}
    rows = table_rows(client, db.demand_counters)
    assert rows
    for day, metric, key, detail, count in rows:
        date.fromisoformat(day)
        if metric in _VOCAB:
            assert key in _VOCAB[metric][0] and detail in _VOCAB[metric][1], (metric, key, detail)
        else:
            assert key in card_ids and detail in _CARD_VOCAB[metric], (metric, key, detail)
    dump = repr(rows) + repr(table_rows(client, db.event_counters)) + repr(table_rows(client, db.error_reports)) + repr(live(client))
    for needle in [*SECRETS, "203.0.113.77", "testclient", "secret-agent", "abc123"]:
        assert needle not in dump, needle
    # текст вместо региона учтён как «не из перечня», а не сохранён
    assert ("region", "other", "done") in {(m, k, d) for _, m, k, d, _ in rows}


def test_counters_grow_in_place_one_row_per_cell_per_day():
    client, _ = make_client()
    send(client, 3)
    before = table_rows(client, db.demand_counters)
    send(client, 25)
    after = table_rows(client, db.demand_counters)
    assert len(after) == len(before)  # строк столько же: отдельный расчёт в базе не различим
    assert {r[:4]: r[4] for r in after}[(before[0][0], "survey", "total", "")] == 28


def test_record_drops_anything_outside_the_vocabulary():
    client, _ = make_client()
    demand = DemandMap(client.app.state.engine)
    written = demand.record(Counter({
        ("answer", "status", "orphan"): 1,          # значение ответа вместо типа
        ("region", "деревня Простоквашино", "done"): 1,
        ("measure", "нет-такой-карточки", "matched"): 1,
        ("free_text", "что угодно", ""): 1,
        ("survey", "total", ""): 1,
    }), ["fed-housing-right"])
    assert written == 1 and [r[1:4] for r in table_rows(client, db.demand_counters)] == [("survey", "total", "")]
    assert normalize_region(" москва ") == "Москва" and normalize_region("skip") == "not_specified"


def test_observe_keeps_answers_apart():
    """В счётчиках нет ни одной ячейки, которая связывает два ответа одного человека."""
    measures = _load_seed()
    survey = SurveyInput(**FULL)
    keys = observe(survey, evaluate_measures(measures, survey, today=FIXED_TODAY), measures, FIXED_TODAY)
    values = {str(v) for v in FULL.values()} - {"Смоленская область"}
    assert not any(part in values for key in keys for part in key)
    assert all(sum(f in key for f in FIELDS) <= 1 for key in keys)


def test_live_map_is_for_staff_only():
    client, _ = make_client()
    assert client.get("/api/editor/demand").status_code == 403
    assert live(client)["synthetic"] is False


# --- демо-набор ---

def test_demo_set_is_marked_reproducible_and_never_stored():
    from app import demand_demo

    client, _ = make_client(app_env="demo")
    first = client.get("/api/demo/demand?days=30").json()
    assert first["synthetic"] is True and first["source"] == "demo" and "Синтетические данные" in first["notice"]
    assert first["totals"]["surveys"] > MIN_BASE and len(first["insights"]) >= 4
    demand_demo._cache.clear()
    assert client.get("/api/demo/demand?days=30").json() == first
    assert table_rows(client, db.demand_counters) == []
    real = live(client)
    assert real["synthetic"] is False and real["totals"]["surveys"] == 0
    assert [i["kind"] for i in real["insights"]] == ["not_enough_data"]


def test_demo_set_is_absent_in_production():
    client, _ = make_client(app_env="production")
    assert client.get("/api/demo/demand").status_code == 404
