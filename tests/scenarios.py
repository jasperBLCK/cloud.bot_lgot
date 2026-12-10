from __future__ import annotations

import json
import tempfile
from datetime import date
from pathlib import Path
from typing import Callable

from app.engine import evaluate_measures
from app.models import Measure, MeasureUpdate, SurveyInput
from app.storage import MeasureStore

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
            employment_status="seeking_first_job",
            housing_status="renting",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = (
        res.supported_region
        and "smol-housing-rent-comp" in matched_ids
        and "fed-unemployment-benefit" in matched_ids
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
            study_status="not_studying",
            employment_status="employed",
            housing_status="renting",
        ),
        today=FIXED_TODAY,
    )
    matched_ids = {m.measure.id for m in res.matched}
    ok = (
        "smol-housing-certificate" in matched_ids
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
    with tempfile.TemporaryDirectory() as tmp:
        st = MeasureStore(seed_path=SEED_PATH, runtime_path=Path(tmp) / "state.json")
        # 1. Try publishing draft -> succeeds because demo draft has source & verified_at
        updated = st.update("smol-demo-draft-card", MeasureUpdate(status="published", title="Обновлённый заголовок"))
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
        ok = updated.version == 2 and rejected and rolled.status == "draft" and rolled.version == 3
        return ok, "Валидация публикации, версионирование и откат к v1 работают корректно."


def _scenario_14_disclaimer_always_present() -> tuple[bool, str]:
    res = evaluate_measures(
        _load_seed(),
        SurveyInput(region="Смоленская область", age=19, status="orphan"),
        today=FIXED_TODAY,
    )
    ok = "не являются гарантией" in res.disclaimer.lower()
    return ok, "Дисклеймер об отсутствии гарантии назначения присутствует в каждом ответе."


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
