"""Ссылки на нормы в выдаче: только из привязок и сохранённого официального текста."""
import json
from datetime import date, datetime, timezone

import pytest

from app.citations import (
    FREE_TEXT_FIELDS, _clean_lines, build_citations, clause_text, has_displayable_ref, publication_problems, unbacked_mentions,
)
from app.config import DATA_DIR
from app.db import make_engine
from app.engine import evaluate_measures
from app.legal import ACTS, WHOLE_ACT, LegalWatch, fingerprint
from app.models import LegalRef, Measure, MeasureUpdate, SurveyInput
from app.storage import MeasureStore
from tests.scenarios import FakePortal
from tests.test_api import H as STAFF, make_client

SEED = [Measure(**m) for m in json.loads((DATA_DIR / "measures.json").read_text(encoding="utf-8"))]
SNAPSHOTS = json.loads((DATA_DIR / "legal_snapshots.json").read_text(encoding="utf-8"))
TODAY = date(2026, 12, 11)
PROFILE = SurveyInput(region="Смоленская область", registration_region="Смоленская область", age=19,
                      status="orphan", study_status="full_time_budget")


def _env():
    engine = make_engine("sqlite://")
    store = MeasureStore(engine)
    return store, LegalWatch(engine, store, FakePortal())


def _card(**changes) -> Measure:
    return next(m for m in SEED if m.id == "fed-housing-right").model_copy(update=changes)


# --- все карточки из data/measures.json ---

@pytest.mark.parametrize("card", SEED, ids=lambda m: m.id)
def test_seed_card_legal_references(card):
    _, watch = _env()
    assert all(r.act_id in ACTS for r in card.legal_refs)
    assert unbacked_mentions(card) == []
    citations = build_citations(card, watch.snapshot)
    if card.status == "published" and card.next_review_at >= TODAY.isoformat():
        assert publication_problems(card) == []
        # каждая привязка опубликованной карточки подтверждена и показывается
        assert len(citations) == len(card.legal_refs) > 0
    for ref, c in zip(card.legal_refs, citations):
        assert c.url == ACTS[ref.act_id].url and c.act_title == ACTS[ref.act_id].title
        if ref.article == WHOLE_ACT:
            assert c.status == "act_only" and c.article is None and c.quote is None and "не сверяется" in c.note
            continue
        snap = next(s for s in SNAPSHOTS if (s["act_id"], s["article"]) == (ref.act_id, ref.article))
        assert fingerprint(snap["text"]) == ref.checked_fingerprint == snap["fingerprint"]
        assert c.status == "verified" and c.article == ref.article and c.edition == ref.checked_edition
        assert c.heading.startswith(f"Статья {ref.article}.")
        assert c.clause == ref.clause and c.note is None
        # цитата дословно содержится в сохранённом официальном тексте
        flat = " ".join(_clean_lines(snap["text"]))  # без редакционных пометок портала
        assert c.quote and c.quote in flat
        if ref.clause:
            assert c.quote.startswith(f"{ref.clause}. ")


def test_seed_public_output_uses_only_structured_sources():
    _, watch = _env()
    res = evaluate_measures(SEED, PROFILE, today=TODAY, legal_basis=lambda m: build_citations(m, watch.snapshot))
    shown = res.matched + res.needs_clarification
    assert shown
    for item in shown:
        assert item.legal_basis
        assert item.measure.official_source.url == item.legal_basis[0].url
        assert item.measure.official_source.title.startswith(item.legal_basis[0].act_title)
    assert all(m.legal_refs for m in SEED if m.id in {i.measure.id for i in shown})


# --- свободный текст ---

@pytest.mark.parametrize("field,text", [
    ("short_description", "Положено по ст. 15 закона."),
    ("how_to_apply", ["Сошлитесь на статью 109.1 Жилищного кодекса."]),
    ("exceptions", ["См. Федеральный закон № 181-ФЗ."]),
    ("deadlines", "Срок установлен постановлением Правительства РФ № 397."),
    ("amount_or_calc", "Размер — по п. 9 ст. 8."),
    ("title", "Жильё по ЖК РФ"),
])
def test_unbacked_reference_in_free_text_is_detected(field, text):
    card = _card(**{field: text})
    assert unbacked_mentions(card)
    assert publication_problems(card)
    res = evaluate_measures([card], PROFILE, today=TODAY)
    assert not res.matched and not res.needs_clarification
    assert res.audit.filtered_unconfirmed_legal == 1 and res.legal_basis_notice


@pytest.mark.parametrize("text", [
    "По статье 8 закона № 159-ФЗ жильё дают один раз.",
    "См. п. 1 ст. 8 Федерального закона от 21.12.1996 № 159-ФЗ.",
    "Справка по форме № 5, общежитие № 3, 2 части заявления, в 3 пункта выдачи.",
])
def test_backed_or_non_legal_text_is_allowed(text):
    assert unbacked_mentions(_card(short_description=text)) == []


def test_all_public_free_text_fields_are_scanned():
    public = set(Measure.model_fields) - {
        "id", "category", "scope", "regions", "requires_registration_region", "rules", "status", "version",
        "priority", "is_demo", "pilot_approved", "data_collected_at", "verified_at", "next_review_at", "verification",
        "legal_refs", "legal_state", "legal_note", "official_source", "instruction_url",
    }
    assert public <= set(FREE_TEXT_FIELDS), public - set(FREE_TEXT_FIELDS)


# --- публикация и выдача ---

def test_publish_requires_structured_reference():
    store, _ = _env()
    with pytest.raises(ValueError, match="legal_refs"):
        store.update("smol-demo-draft-card", MeasureUpdate(status="published"))
    with pytest.raises(ValueError, match="не подтверждена привязкой"):
        store.update("smol-demo-draft-card", MeasureUpdate(
            status="published", legal_refs=[LegalRef(act_id="159-FZ", article="6")],
            short_description="Положено по статье 7 закона."))
    with pytest.raises(ValueError):
        store.update("smol-demo-draft-card", MeasureUpdate(legal_refs=[LegalRef(act_id="999-FZ", article="1")]))


def test_unverified_reference_is_not_shown():
    _, watch = _env()
    fresh = _card(legal_refs=[LegalRef(act_id="159-FZ", article="8")])  # привязка есть, сверки ещё не было
    assert not has_displayable_ref(fresh) and build_citations(fresh, watch.snapshot) == []
    forged = _card(legal_refs=[LegalRef(act_id="159-FZ", article="8", checked_fingerprint="0" * 64,
                                        checked_edition="2099-01-01")])
    assert build_citations(forged, watch.snapshot) == []
    res = evaluate_measures([forged], PROFILE, today=TODAY, legal_basis=lambda m: build_citations(m, watch.snapshot))
    assert not res.matched and res.audit.filtered_unconfirmed_legal == 1


def test_missing_clause_is_flagged_not_invented():
    _, watch = _env()
    ref = _card().legal_refs[0].model_copy(update={"clause": "99"})
    (c,) = build_citations(_card(legal_refs=[ref]), watch.snapshot)
    assert c.clause is None and "не найден" in c.note and c.quote


def test_clause_text_extraction():
    text = "Статья 1. Заголовок\n1. Первый.\nабзац\n1.1. Вставной.\n2. Второй:\n1) подпункт;\n3. Третий."
    assert clause_text(text, "1") == "1. Первый. абзац"
    assert clause_text(text, "1.1") == "1.1. Вставной."
    assert clause_text(text, "2") == "2. Второй: 1) подпункт;"
    assert clause_text(text, "4") is None
    assert clause_text("Статья 1. З\n1. Первый.\n2. (Утратил силу - Федеральный закон от 01.01.2020 № 1-ФЗ)\n3. Т.", "2") is None


def test_corrupted_seed_snapshot_is_rejected(tmp_path):
    bad = [dict(SNAPSHOTS[0], text=SNAPSHOTS[0]["text"] + " подмена")]
    path = tmp_path / "s.json"
    path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    engine = make_engine("sqlite://")
    watch = LegalWatch(engine, MeasureStore(engine), FakePortal(), seed_snapshots=path)
    assert watch.snapshot(bad[0]["act_id"], bad[0]["article"], bad[0]["fingerprint"]) is None


# --- API ---

def test_api_returns_legal_basis_and_ignores_editor_source():
    client, _ = make_client(app_env="demo")
    card = client.get("/api/editor/measures", headers=STAFF).json()
    card = next(m for m in (card["items"] if isinstance(card, dict) else card) if m["id"] == "fed-housing-right")
    body = {"official_source": {"title": "ст. 99 выдуманного закона", "url": "https://example.com/fake"},
            "expected_version": card["version"]}
    assert client.patch("/api/editor/measures/fed-housing-right", json=body, headers=STAFF).status_code == 200
    out = client.post("/api/evaluate", json={"region": "Смоленская область", "age": 19, "status": "orphan",
                                             "housing_status": "no_housing"}).json()
    items = {i["measure"]["id"]: i for i in out["matched"] + out["needs_clarification"]}
    item = items["fed-housing-right"]
    assert item["legal_basis"][0]["article"] == "8" and item["legal_basis"][0]["status"] == "verified"
    assert "pravo.gov.ru" in item["measure"]["official_source"]["url"]
    assert "example.com" not in json.dumps(out) and "ст. 99" not in json.dumps(out, ensure_ascii=False)


def test_migration_adds_clauses_to_cards_seeded_before_upgrade(tmp_path):
    """База, заполненная до появления `clause`: миграция 0004 дописывает пункт, чужие правки не трогает."""
    from sqlalchemy import create_engine, insert, select

    from app import db

    url = f"sqlite:///{tmp_path / 'old.db'}"
    old = create_engine(url)
    db.metadata.create_all(old, tables=[t for t in db.metadata.sorted_tables if t.name not in ("staff", "demand_counters")])
    with old.begin() as conn:
        for card in SEED:
            payload = card.model_dump()
            for ref in payload["legal_refs"]:
                ref["clause"] = "2" if card.id == "fed-housing-right" else None  # одну привязку редактор уже задал сам
            conn.execute(insert(db.measures).values(id=card.id, status=card.status, version=card.version,
                                                    payload=payload, updated_at=datetime.now(timezone.utc)))
    old.dispose()

    engine = db.make_engine(url)
    with engine.connect() as conn:
        stored = {i: p for i, p in conn.execute(select(db.measures.c.id, db.measures.c.payload))}
    for card in SEED:
        got = [r["clause"] for r in stored[card.id]["legal_refs"]]
        want = ["2"] if card.id == "fed-housing-right" else [r.clause for r in card.legal_refs]
        assert got == want, card.id
