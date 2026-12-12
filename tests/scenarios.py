from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from app.engine import evaluate_measures
from app.models import Measure, MeasureUpdate, SurveyInput
from app.db import make_engine
from app.legal import LegalWatch, fingerprint, parse_act_html
from app.storage import MeasureStore, VersionConflict

SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "measures.json"
FIXED_TODAY = date(2026, 12, 10)


def _load_seed() -> list[Measure]:
    raw = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return [Measure(**m) for m in raw]


def _scenario_1_smolensk_student() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=19,
            status="grad_orphan",
            study_status="full_time_budget",
            employment_status="employed",
            housing_status="no_housing",
        ),
        today=FIXED_TODAY,
    )
    ids = {m.measure.id for m in res.matched}
    ok = (
        res.supported_region
        and "fed-social-stipend" in ids
        and "smol-transport-benefit" in ids
        and "fed-housing-right" in ids
        and "smol-demo-expired-card" not in ids
        and "smol-demo-draft-card" not in ids
    )
    return ok, f"Подобрано {len(res.matched)} точных мер, просроченная и черновик скрыты."


def _scenario_2_unsupported_region() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Новосибирская область",
            registration_region="Новосибирская область",
            age=20,
            status="orphan",
            study_status="full_time_budget",
        ),
        today=FIXED_TODAY,
    )
    all_ids = {m.measure.id for m in res.matched + res.needs_clarification}
    ok = (
        not res.supported_region
        and res.region_notice is not None
        and "fed-social-stipend" in all_ids
        and "smol-transport-benefit" not in all_ids
        and "smol-housing-rent-comp" not in all_ids
    )
    return ok, "Честно предупредил об отсутствии региональной базы, показал только федеральные меры."


def _scenario_3_unknown_status_not_matched() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=19,
            status="unknown",
            study_status="full_time_budget",
        ),
        today=FIXED_TODAY,
    )
    ok = len(res.matched) == 0 and len(res.needs_clarification) > 0
    return ok, f"Неизвестный статус не засчитан как совпадение: 0 точных, {len(res.needs_clarification)} требуют уточнения."


def _scenario_4_skip_answers_graceful() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="skip",
            age=None,
            status="skip",
            study_status="skip",
            employment_status="skip",
            housing_status="skip",
        ),
        today=FIXED_TODAY,
    )
    ok = len(res.matched) == 0 and len(res.needs_clarification) > 0 and res.region_notice is not None
    return ok, "При ответах «не хочу отвечать» нет ложных совпадений, предложены уточнения."


def _scenario_5_contradiction_student_unemployed() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=20,
            status="orphan",
            study_status="full_time_budget",
            employment_status="seeking_first_job",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = len(res.contradictions) >= 1 and "fed-unemployment-benefit" not in matched_ids
    return ok, "Выявлено противоречие (очник + безработный), пособие по безработице не назначено."


def _scenario_6_residence_differs_from_registration() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Москва",
            registration_region="Смоленская область",
            age=21,
            status="grad_orphan",
            study_status="not_studying",
            previously_unemployed="no",
            employment_status="seeking_first_job",
            housing_status="renting",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = (
        res.supported_region
        and "fed-unemployment-benefit" in matched_ids
        and any(m.measure.id == "fed-housing-right" and m.registration_note for m in res.matched)
        and res.region_notice is not None
    )
    return ok, "Различены регион проживания (Москва) и регистрации (Смоленская обл.)."


def _scenario_7_expired_card_filtered() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=20,
            status="orphan",
        ),
        today=FIXED_TODAY,
    )
    all_ids = {m.measure.id for m in res.matched + res.needs_clarification}
    ok = "smol-demo-expired-card" not in all_ids and res.audit.filtered_expired >= 1
    return ok, f"Просроченные карточки скрыты (отфильтровано: {res.audit.filtered_expired})."


def _scenario_8_draft_card_filtered() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=20,
            status="orphan",
        ),
        today=FIXED_TODAY,
    )
    all_ids = {m.measure.id for m in res.matched + res.needs_clarification}
    ok = "smol-demo-draft-card" not in all_ids and res.audit.filtered_draft >= 1
    return ok, f"Черновики не попадают в выдачу (отфильтровано: {res.audit.filtered_draft})."


def _scenario_9_no_matching_measures_other_status() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=20,
            status="other",
            study_status="not_studying",
            employment_status="employed",
            housing_status="has_housing",
        ),
        today=FIXED_TODAY,
    )
    ok = len(res.matched) == 0 and len(res.needs_clarification) == 0 and res.fallback_guidance is not None
    return ok, "При отсутствии подходящих мер возвращён честный fallback без выдумок."


def _scenario_10_age_23_certificate_eligible() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=24,
            status="grad_orphan",
            housing_list="yes",
            income_confirmed="yes",
            study_status="not_studying",
            employment_status="employed",
            housing_status="renting",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = (
        "fed-housing-payment" in matched_ids
        and "fed-social-stipend" not in matched_ids
        and res.age_pilot_notice is not None
    )
    return ok, "Возраст 24+: жилищный сертификат доступен, стипендия до 23 лет исключена, показано уведомление о пилоте."


def _scenario_11_age_under_18_housing_excluded() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=17,
            status="orphan",
            study_status="full_time_budget",
            housing_status="no_housing",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = "fed-housing-right" not in matched_ids and "fed-social-stipend" in matched_ids
    return ok, "В 17 лет жильё (с 18 лет) не показано, а учебная поддержка доступна."


def _scenario_12_profile_change_recalculates() -> tuple[bool, str]:
    measures = _load_seed()
    r1 = evaluate_measures(
        measures,
        SurveyInput(
            region="Смоленская область",
            registration_region="Смоленская область",
            age=20,
            status="orphan",
            study_status="full_time_budget",
        ),
        today=FIXED_TODAY,
    )
    r2 = evaluate_measures(
        measures,
        SurveyInput(
            region="Москва",
            registration_region="Москва",
            age=20,
            status="orphan",
            previously_unemployed="no",
            study_status="not_studying",
            employment_status="seeking_first_job",
        ),
        today=FIXED_TODAY,
    )
    ids1 = {m.measure.id for m in r1.matched}
    ids2 = {m.measure.id for m in r2.matched}
    ok = "smol-transport-benefit" in ids1 and "smol-transport-benefit" not in ids2 and "fed-unemployment-benefit" in ids2
    return ok, "Смена региона и статуса обучения корректно пересчитывает выдачу."


def _scenario_13_editor_publish_validation_and_rollback() -> tuple[bool, str]:
    if True:
        st = MeasureStore(make_engine("sqlite://"))
        # 1. Без привязки к закону публикация отклоняется; с привязкой — проходит
        no_ref = False
        try:
            st.update("smol-demo-draft-card", MeasureUpdate(status="published"))
        except ValueError:
            no_ref = True
        updated = st.update(
            "smol-demo-draft-card",
            MeasureUpdate(status="published", title="Обновлённый заголовок",
                          legal_refs=[{"act_id": "159-FZ", "article": "6"}]),
        )
        # 2. Verify validation rejects missing source URL
        rejected = False
        try:
            st.update(
                "smol-demo-draft-card",
                MeasureUpdate(status="published", official_source={"title": "Нет ссылки", "url": "invalid"}),
            )
        except ValueError:
            rejected = True
        # 3. Rollback to v1
        rolled = st.rollback("smol-demo-draft-card", 1)
        ok = no_ref and updated.version == 2 and rejected and rolled.status == "draft" and rolled.version == 3
        return ok, "Валидация публикации, версионирование и откат к v1 работают корректно."


def _scenario_14_disclaimer_always_present() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(region="Смоленская область", age=19, status="orphan"),
        today=FIXED_TODAY,
    )
    ok = "не являются гарантией" in res.disclaimer.lower()
    return ok, "Дисклеймер об отсутствии гарантии назначения присутствует в каждом ответе."


def _fake_act(edition: str, articles: dict[str, str]) -> str:
    body = "".join(f"<p>Статья {num}. {text}</p>" for num, text in articles.items())
    return f"<html><head><title>Федеральный закон от 01.01.2000 № 1-ФЗ от {edition}</title></head><body>{body}</body></html>"


class FakePortal:
    """Подменяет официальный портал: отдаёт законы в формате ips.pravo.gov.ru."""

    def __init__(self):
        self.docs = {
            "159-FZ": ("01.12.2026", {"6": "Образование.", "8": "Жильё.", "8<span class=\"W9\">1</span>": "Выплата.", "9": "Труд.", "10": "Суд."}),
            "565-FZ": ("01.03.2026", {"47": "Пособие назначается на срок шесть месяцев."}),
            "324-FZ": ("04.08.2026", {"20": "Категории граждан."}),
        }
        self.amendments = [("2026-03-27", "25-з", "6700202603270018")]
        self.down: set[str] = set()

    def __call__(self, act) -> str:
        if act.id in self.down:
            raise ConnectionError("портал недоступен")
        if act.tracks_amendments:
            return json.dumps([
                {"publishDateShort": f"{day}T00:00:00", "number": number, "eoNumber": eo,
                 "name": "О внесении изменений в областной закон «Об обеспечении дополнительных гарантий»"}
                for day, number, eo in self.amendments
            ] + [{"publishDateShort": "2024-06-14T00:00:00", "number": "410", "eoNumber": "6700202406140019",
                  "name": "О мерах по реализации отдельных положений областного закона"}])
        edition, articles = self.docs[act.id]
        return _fake_act(edition, articles)


def _legal_env():
    engine = make_engine("sqlite://")
    store = MeasureStore(engine)
    portal = FakePortal()
    watch = LegalWatch(engine, store, portal)
    # Базовая линия: редактор подтверждает карточки по текущим текстам фиктивного портала.
    watch.sync()
    for m in store.list_all():
        if m.legal_refs:
            watch.acknowledge(m.id, "Тест")
    return store, portal, watch


_JOB_SEEKER = dict(region="Смоленская область", registration_region="Смоленская область", age=20,
                   status="orphan", study_status="not_studying", employment_status="seeking_first_job")


def _ids(res) -> set[str]:
    return {m.measure.id for m in res.matched + res.needs_clarification}


def _scenario_15_law_change_hides_card() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    before = _ids(evaluate_measures(store.list_all(), SurveyInput(**_JOB_SEEKER), today=FIXED_TODAY))
    portal.docs["565-FZ"] = ("01.02.2027", {"47": "Пособие назначается на срок три месяца."})
    summary = watch.sync()
    res = evaluate_measures(store.list_all(), SurveyInput(**_JOB_SEEKER), today=FIXED_TODAY)
    diff = watch.card_diff(store.get("fed-unemployment-benefit"))
    ok = (
        "fed-unemployment-benefit" in before
        and "fed-unemployment-benefit" not in _ids(res)
        and res.audit.filtered_legal_hold == 1
        and res.legal_hold_notice is not None
        and [h["id"] for h in summary["held"]] == ["fed-unemployment-benefit"]
        and any("три месяца" in line for d in diff for line in d["diff"])
    )
    return ok, "Статья закона изменилась → карточка снята с показа, редактор видит, что именно поменялось."


def _scenario_16_editor_ack_returns_card() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    portal.docs["565-FZ"] = ("01.02.2027", {"47": "Пособие назначается на срок три месяца."})
    watch.sync()
    watch.acknowledge("fed-unemployment-benefit", "Юрист фонда")
    again = watch.sync()
    res = evaluate_measures(store.list_all(), SurveyInput(**_JOB_SEEKER), today=FIXED_TODAY)
    card = store.get("fed-unemployment-benefit")
    ok = (
        "fed-unemployment-benefit" in _ids(res)
        and card.legal_state == "ok"
        and card.legal_refs[0].checked_edition == "2027-02-01"
        and not again["held"]
    )
    return ok, "После подтверждения редактором карточка возвращается, новая редакция становится эталоном."


def _scenario_17_unrelated_amendment_keeps_card() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    # Новая редакция закона: поменялась другая статья и добавилась служебная пометка в нашей.
    portal.docs["565-FZ"] = ("01.02.2027", {
        "46": "Новая статья.",
        "47": "Пособие назначается на срок шесть месяцев. (В редакции Федерального закона от 01.02.2027 № 1-ФЗ)",
    })
    summary = watch.sync()
    card = store.get("fed-unemployment-benefit")
    ok = not summary["held"] and card.legal_state == "ok" and card.legal_refs[0].checked_edition == "2027-02-01"
    return ok, "Поправки в других статьях не дают ложной тревоги: сравнивается текст конкретной статьи."


def _scenario_18_portal_down_is_safe() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    portal.down = {"159-FZ", "565-FZ", "324-FZ"}
    summary = watch.sync()
    res = evaluate_measures(store.list_all(), SurveyInput(**_JOB_SEEKER), today=FIXED_TODAY)
    ok = len(summary["errors"]) == 3 and not summary["held"] and "fed-unemployment-benefit" in _ids(res) \
        and watch.last_runs(1)[0]["ok"] is False
    return ok, "Портал недоступен → сбой записан, карточки не меняются и ложно не скрываются."


def _scenario_19_article_removed() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    portal.docs["565-FZ"] = ("01.02.2027", {"48": "Другая статья."})
    watch.sync()
    card = store.get("fed-unemployment-benefit")
    res = evaluate_measures(store.list_all(), SurveyInput(**_JOB_SEEKER), today=FIXED_TODAY)
    ok = card.legal_state == "missing" and "fed-unemployment-benefit" not in _ids(res)
    return ok, "Статья исчезла из закона → карточка снята с показа с пометкой «не найдена»."


def _scenario_20_version_conflict() -> tuple[bool, str]:
    st = MeasureStore(make_engine("sqlite://"))
    st.update("smol-demo-draft-card", MeasureUpdate(title="Правка первого редактора", expected_version=1))
    conflict = False
    try:
        st.update("smol-demo-draft-card", MeasureUpdate(title="Правка второго редактора", expected_version=1))
    except VersionConflict:
        conflict = True
    actions = [a["action"] for a in st.audit_log()]
    ok = conflict and st.get("smol-demo-draft-card").title == "Правка первого редактора" and actions.count("update") == 1
    return ok, "Два редактора правят одну версию → вторая правка отклонена, первая не затёрта, действие в журнале."


def _scenario_21_seed_matches_law_mapping() -> tuple[bool, str]:
    seed = {m.id: m for m in _load_seed()}
    job = seed["fed-unemployment-benefit"]
    ok = (
        [(r.act_id, r.article) for r in job.legal_refs][0] == ("565-FZ", "47")
        and job.rules.employment_status == ["seeking_first_job"]
        and seed["smol-housing-rent-comp"].status == "draft"
        and all(m.legal_refs and all(r.checked_fingerprint for r in m.legal_refs)
                for m in seed.values() if m.scope == "federal")
        and seed["fed-housing-payment"].rules.age_min == 23
    )
    return ok, "Пособие по безработице привязано к ст. 47 закона 565-ФЗ; неподтверждённая карточка не опубликована."


def _scenario_22_age_over_limit_retained_right() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(region="Смоленская область", age=24, status="orphan", study_status="full_time_budget"),
        today=FIXED_TODAY,
    )
    clar = {m.measure.id for m in res.needs_clarification}
    matched = {m.measure.id for m in res.matched}
    ok = "fed-social-stipend" in clar and "fed-social-stipend" not in matched
    return ok, "24 года и очная учёба: гособеспечение не обещаем, но и не отсекаем — «нужно уточнить»."


def _scenario_23_excluded_reasons_and_plan() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(region="Смоленская область", registration_region="Смоленская область", age=19,
                    status="grad_orphan", study_status="full_time_budget", housing_status="no_housing"),
        today=FIXED_TODAY,
    )
    excluded = {e.id: e.reason for e in res.excluded}
    college = next((s for s in res.action_plan.steps if s.where.startswith("Учебное заведение")), None)
    ok = (
        "fed-housing-payment" in excluded and "23" in excluded["fed-housing-payment"]
        and college is not None and len(college.measures) >= 2
        and "Паспорт" in res.action_plan.documents_checklist
        and res.action_plan.documents_checklist.count("Паспорт") == 1
    )
    return ok, "Каждой отсечённой мере — понятная причина; план группирует меры по месту обращения без дублей документов."


def _scenario_24_parser_handles_real_markup() -> tuple[bool, str]:
    raw = _fake_act("30.11.2026", {"8": "Жильё.", "8<span class=\"W9\">1</span>": "Выплата. (В редакции Федерального закона от 01.01.2025 № 5-ФЗ)"})
    act = parse_act_html(raw)
    ok = (
        act.edition == "2026-11-30"
        and set(act.articles) == {"8", "8.1"}
        and fingerprint(act.articles["8.1"]) == fingerprint("Статья 8.1. Выплата.")
    )
    return ok, "Парсер портала: дата редакции, статьи с индексом (8.1), служебные пометки не влияют на отпечаток."


_SMOL_STUDENT = dict(region="Смоленская область", registration_region="Смоленская область", age=19,
                     status="orphan", study_status="full_time_budget")


def _scenario_25_regional_amendment_hides_card() -> tuple[bool, str]:
    store, portal, watch = _legal_env()
    before = _ids(evaluate_measures(store.list_all(), SurveyInput(**_SMOL_STUDENT), today=FIXED_TODAY))
    portal.amendments.append(("2026-11-26", "101-з", "6700202611260007"))
    summary = watch.sync()
    after = _ids(evaluate_measures(store.list_all(), SurveyInput(**_SMOL_STUDENT), today=FIXED_TODAY))
    diff = watch.card_diff(store.get("smol-transport-benefit"))
    ok = (
        "smol-transport-benefit" in before
        and "smol-transport-benefit" not in after
        and [h["id"] for h in summary["held"]] == ["smol-transport-benefit"]
        and any("101-з" in line for d in diff for line in d["diff"])
        and not any("410" in line for d in diff for line in d["diff"])
    )
    return ok, "Опубликован закон об изменении регионального акта → региональная карточка снята с показа."


SCENARIOS: list[tuple[str, str, Callable[[], tuple[bool, str]]]] = [
    ("S01", "Выпускник 19 лет, Смоленская обл., очное обучение", _scenario_1_smolensk_student),
    ("S02", "Неподдерживаемый регион (Новосибирская обл.)", _scenario_2_unsupported_region),
    ("S03", "Ответ «Не знаю» по социальному статусу", _scenario_3_unknown_status_not_matched),
    ("S04", "Ответы «Не хочу отвечать» по всей анкете", _scenario_4_skip_answers_graceful),
    ("S05", "Противоречие: очник на бюджете + поиск работы как безработный", _scenario_5_contradiction_student_unemployed),
    ("S06", "Регион проживания (Москва) ≠ регистрации (Смоленская обл.)", _scenario_6_residence_differs_from_registration),
    ("S07", "Авто-скрытие просроченной карточки (next_review_at < today)", _scenario_7_expired_card_filtered),
    ("S08", "Скрытие черновика (status = draft) из выдачи пользователю", _scenario_8_draft_card_filtered),
    ("S09", "Отсутствие подходящих мер (другой статус) → честный fallback", _scenario_9_no_matching_measures_other_status),
    ("S10", "Возраст 24 года: жилищный сертификат 23+ и уведомление о пилоте", _scenario_10_age_23_certificate_eligible),
    ("S11", "Возраст 17 лет: жильё с 18 лет исключено, учёба доступна", _scenario_11_age_under_18_housing_excluded),
    ("S12", "Смена профиля и региона запускает пересчёт результатов", _scenario_12_profile_change_recalculates),
    ("S13", "Кабинет редактора: валидация публикации, версии и откат", _scenario_13_editor_publish_validation_and_rollback),
    ("S14", "Юридический дисклеймер в каждом ответе (без обещания выплат)", _scenario_14_disclaimer_always_present),
    ("S15", "Закон изменился → карточка скрыта и попала на проверку", _scenario_15_law_change_hides_card),
    ("S16", "Редактор подтвердил новую редакцию → карточка возвращена", _scenario_16_editor_ack_returns_card),
    ("S17", "Поправка в другой статье закона не скрывает карточку", _scenario_17_unrelated_amendment_keeps_card),
    ("S18", "Портал законодательства недоступен → безопасный отказ", _scenario_18_portal_down_is_safe),
    ("S19", "Статья удалена из закона → карточка скрыта", _scenario_19_article_removed),
    ("S20", "Одновременная правка двумя редакторами → конфликт версий", _scenario_20_version_conflict),
    ("S21", "Привязка карточек к статьям законов (565-ФЗ ст. 47 и др.)", _scenario_21_seed_matches_law_mapping),
    ("S22", "Старше 23 лет на очной учёбе → «нужно уточнить»", _scenario_22_age_over_limit_retained_right),
    ("S23", "Причины отсечения мер и план действий", _scenario_23_excluded_reasons_and_plan),
    ("S24", "Разбор разметки официального портала", _scenario_24_parser_handles_real_markup),
    ("S25", "Изменение регионального закона (официальная публикация)", _scenario_25_regional_amendment_hides_card),
]


def run_all_scenarios() -> dict:
    results = []
    passed = 0
    for code, name, fn in SCENARIOS:
        try:
            ok, detail = fn()
        except Exception as exc:  # pragma: no cover
            ok, detail = False, f"Ошибка: {exc}"
        if ok:
            passed += 1
        results.append({"code": code, "name": name, "passed": ok, "detail": detail})
    return {
        "total": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "all_passed": passed == len(results),
        "results": results,
    }
