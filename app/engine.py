from __future__ import annotations

from datetime import date
from typing import Optional

from app.models import AuditTrace, EvaluatedMeasure, EvaluationResponse, Measure, SurveyInput

SUPPORTED_REGIONS = ["Смоленская область"]
UNKNOWN_VALUES = {None, "", "unknown", "skip"}

DISCLAIMER_TEXT = (
    "Результаты носят информационный характер и не являются гарантией назначения выплаты. "
    "Окончательное решение принимают государственные органы после проверки документов."
)

STATUS_LABELS = {
    "orphan": "ребёнок-сирота / лицо из числа детей-сирот",
    "left_without_parental_care": "оставшийся без попечения родителей",
    "grad_orphan": "выпускник организации для детей-сирот",
    "other": "другой статус",
    "unknown": "статус не уточнён",
    "skip": "предпочёл не указывать статус",
}

STUDY_LABELS = {
    "full_time_budget": "очное обучение на бюджете",
    "part_time": "заочное / очно-заочное или платное обучение",
    "not_studying": "сейчас не учусь",
}

EMPLOYMENT_LABELS = {
    "seeking_first_job": "ищу первую официальную работу",
    "unemployed": "временно без работы (уже работал официально)",
    "employed": "официально работаю / самозанятый",
}

HOUSING_LABELS = {
    "no_housing": "нет своего пригодного жилья",
    "renting": "снимаю жильё",
    "unsuitable_housing": "закреплённое жильё непригодно для жизни",
    "has_housing": "есть собственное пригодное жильё",
}


def is_expired(measure: Measure, today: date) -> bool:
    if not measure.next_review_at:
        return True
    try:
        review_date = date.fromisoformat(measure.next_review_at)
    except ValueError:
        return True
    return review_date < today


def _is_unknown(val: Optional[str]) -> bool:
    return val in UNKNOWN_VALUES


def detect_contradictions(survey: SurveyInput) -> list[str]:
    issues: list[str] = []
    if survey.study_status == "full_time_budget" and survey.employment_status in {
        "seeking_first_job",
        "unemployed",
    }:
        issues.append(
            "Вы указали одновременно очное обучение на бюджете и поиск работы как безработный. "
            "По закону студенты-очники не могут получить статус безработного в Центре занятости — "
            "уточните, завершили ли вы очное обучение."
        )
    if (
        survey.age is not None
        and survey.age < 18
        and survey.housing_status == "renting"
    ):
        issues.append(
            "Указан возраст до 18 лет и самостоятельная аренда жилья: часть жилищных мер "
            "действует с 18 лет или требует участия законного представителя / органа опеки."
        )
    return issues


def evaluate_measures(
    measures: list[Measure],
    survey: SurveyInput,
    today: Optional[date] = None,
) -> EvaluationResponse:
    eval_date = today or date.today()

    filtered_draft = 0
    filtered_archived = 0
    filtered_expired = 0
    active_measures: list[Measure] = []

    for m in measures:
        if m.status == "draft":
            filtered_draft += 1
            continue
        if m.status == "archived":
            filtered_archived += 1
            continue
        if is_expired(m, eval_date):
            filtered_expired += 1
            continue
        active_measures.append(m)

    residence_region = None if _is_unknown(survey.region) else survey.region
    reg_region = (
        None
        if _is_unknown(survey.registration_region)
        else survey.registration_region
    )

    effective_regions_known = [r for r in [residence_region, reg_region] if r]
    supported_region = True
    region_notice: Optional[str] = None

    if residence_region and residence_region not in SUPPORTED_REGIONS:
        if reg_region and reg_region in SUPPORTED_REGIONS:
            supported_region = True
            region_notice = (
                f"Вы проживаете в регионе «{residence_region}», но зарегистрированы в регионе «{reg_region}». "
                "Показаны федеральные меры и меры по месту регистрации, где важна прописка."
            )
        else:
            supported_region = False
            region_notice = (
                f"По региону «{residence_region}» региональная база пока не подключена "
                f"(сейчас в пилоте: {', '.join(SUPPORTED_REGIONS)}). "
                "Показаны федеральные меры, действующие по всей России, и официальный способ уточнить региональные выплаты."
            )
    elif not effective_regions_known:
        region_notice = (
            "Регион не указан — показаны федеральные меры. Укажите регион проживания или регистрации, "
            "чтобы проверить региональные доплаты."
        )

    age_pilot_notice: Optional[str] = None
    if survey.age is not None and (survey.age < 18 or survey.age > 23):
        age_pilot_notice = (
            "Навигатор в пилоте рассчитан прежде всего на выпускников 18–23 лет. "
            "Мы всё равно проверили доступные меры с учётом вашего возраста, но часть условий стоит уточнить в органе опеки или соцзащите."
        )

    contradictions = detect_contradictions(survey)

    matched: list[EvaluatedMeasure] = []
    needs_clarification: list[EvaluatedMeasure] = []

    for m in active_measures:
        reasons: list[str] = []
        clarify: list[str] = []
        reg_note: Optional[str] = None
        is_mismatch = False

        # 1. Region rule
        if m.scope == "regional":
            check_region = reg_region if (m.requires_registration_region and reg_region) else residence_region
            if m.requires_registration_region and residence_region and not reg_region:
                if residence_region in m.regions:
                    clarify.append(
                        f"Мера привязана к постоянной регистрации в регионе «{m.regions[0]}» — уточните, совпадает ли прописка с регионом проживания."
                    )
                    reg_note = "Требуется регистрация в регионе действия меры."
                else:
                    is_mismatch = True
            elif not check_region:
                is_mismatch = True
            elif check_region not in m.regions:
                # If residence doesn't match, maybe registration matches for registration-bound measures
                if m.requires_registration_region and reg_region in m.regions:
                    reasons.append(f"Регион регистрации совпадает: {reg_region}")
                    reg_note = f"Оформляется по месту регистрации ({reg_region})."
                else:
                    is_mismatch = True
            else:
                if m.requires_registration_region and reg_region and residence_region and reg_region != residence_region:
                    reasons.append(f"Регион регистрации подходит: {reg_region}")
                    reg_note = f"Вы живёте в другом регионе ({residence_region}), обращаться нужно по месту регистрации ({reg_region})."
                else:
                    reasons.append(f"Действует в регионе: {check_region}")
        else:
            reasons.append("Федеральная мера — действует по всей России")
            if m.requires_registration_region and reg_region and residence_region and reg_region != residence_region:
                reg_note = f"Оформляется по месту постоянной регистрации ({reg_region})."
            elif m.requires_registration_region and not reg_region and residence_region:
                reg_note = "Обычно оформляется по месту постоянной регистрации — уточните, если прописка в другом регионе."

        if is_mismatch:
            continue

        rules = m.rules

        # 2. Age rule
        if rules.age_min is not None or rules.age_max is not None:
            if survey.age is None:
                clarify.append(
                    f"Укажите возраст (для этой меры ориентир: от {rules.age_min or 0} до {rules.age_max or 'без верхнего порога'} лет)."
                )
            else:
                if rules.age_min is not None and survey.age < rules.age_min:
                    is_mismatch = True
                if rules.age_max is not None and survey.age > rules.age_max:
                    is_mismatch = True
                if not is_mismatch:
                    reasons.append(f"Возраст ({survey.age} лет) подходит под условия")

        if is_mismatch:
            continue

        # 3. Social status rule
        if rules.statuses:
            if _is_unknown(survey.status):
                clarify.append(
                    "Необходимо подтвердить социальный статус (ребёнок-сирота / оставшийся без попечения родителей / выпускник организации)."
                )
            elif survey.status not in rules.statuses:
                is_mismatch = True
            else:
                reasons.append(f"Статус подходит: {STATUS_LABELS.get(survey.status, survey.status)}")

        if is_mismatch:
            continue

        # 4. Study status rule
        if rules.study_status:
            if _is_unknown(survey.study_status):
                clarify.append("Уточните форму обучения (очное бюджетное обучение в колледже/вузе или нет).")
            elif survey.study_status not in rules.study_status:
                is_mismatch = True
            else:
                reasons.append(f"Обучение: {STUDY_LABELS.get(survey.study_status, survey.study_status)}")

        if is_mismatch:
            continue

        # 5. Employment status rule
        if rules.employment_status:
            if _is_unknown(survey.employment_status):
                clarify.append("Уточните статус занятости (первый поиск работы, официальная работа или без работы).")
            elif survey.employment_status not in rules.employment_status:
                is_mismatch = True
            else:
                reasons.append(
                    f"Занятость: {EMPLOYMENT_LABELS.get(survey.employment_status, survey.employment_status)}"
                )

        if is_mismatch:
            continue

        # 6. Housing status rule
        if rules.housing_status:
            if _is_unknown(survey.housing_status):
                clarify.append("Уточните жилищную ситуацию (есть ли своё пригодное жильё, снимаете ли квартиру).")
            elif survey.housing_status not in rules.housing_status:
                is_mismatch = True
            else:
                reasons.append(f"Жильё: {HOUSING_LABELS.get(survey.housing_status, survey.housing_status)}")

        if is_mismatch:
            continue

        if clarify:
            needs_clarification.append(
                EvaluatedMeasure(
                    measure=m,
                    match_level="needs_clarification",
                    reasons=reasons,
                    missing_or_clarify=clarify,
                    registration_note=reg_note,
                )
            )
        else:
            matched.append(
                EvaluatedMeasure(
                    measure=m,
                    match_level="matched",
                    reasons=reasons,
                    missing_or_clarify=[],
                    registration_note=reg_note,
                )
            )

    fallback_guidance: Optional[str] = None
    if not matched and not needs_clarification:
        fallback_guidance = (
            "По введённым ответам в текущей пилотной базе не нашлось подходящих мер. "
            "Это не значит, что поддержки нет: проверьте ответы анкеты или уточните доступные меры на портале Госуслуг "
            "(gosuslugi.ru) и в отделе социальной защиты вашего региона."
        )
    elif not supported_region:
        fallback_guidance = (
            "Чтобы проверить региональные меры в вашем субъекте, откройте портал Госуслуг (раздел «Социальная поддержка») "
            "или обратитесь в МФЦ / соцзащиту по месту постоянной регистрации."
        )

    audit = AuditTrace(
        total_in_db=len(measures),
        active_evaluated=len(active_measures),
        filtered_draft=filtered_draft,
        filtered_archived=filtered_archived,
        filtered_expired=filtered_expired,
        supported_regions=SUPPORTED_REGIONS,
        evaluation_date=eval_date.isoformat(),
    )

    return EvaluationResponse(
        disclaimer=DISCLAIMER_TEXT,
        supported_region=supported_region,
        region_notice=region_notice,
        contradictions=contradictions,
        age_pilot_notice=age_pilot_notice,
        matched=matched,
        needs_clarification=needs_clarification,
        fallback_guidance=fallback_guidance,
        audit=audit,
    )
