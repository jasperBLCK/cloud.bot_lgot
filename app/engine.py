from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional

from app.citations import derived_source, has_displayable_ref, publication_problems
from app.config import pilot_today
from app.models import (
    ActionPlan,
    AuditTrace,
    EvaluatedMeasure,
    EvaluationResponse,
    ExcludedMeasure,
    FollowUp,
    LegalCitation,
    Measure,
    PlanDeadline,
    PlanStep,
    PlanStepItem,
    SurveyInput,
)
from app.pilot import pilot_blockers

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
            "Вы учитесь очно и ищете работу. Для пособия важно, признает ли вас центр занятости "
            "безработным. Если вы уже закончили учёбу, измените ответ об обучении."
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
    ruleset_version: str = "",
    legal_basis: Optional[Callable[[Measure], list[LegalCitation]]] = None,
    pilot_only: bool = False,
    *,
    catalog: bool = False,
) -> EvaluationResponse:
    """`legal_basis` собирает для карточки ссылки на нормы из привязок и сохранённых официальных
    текстов. Карточка, для которой он ничего не вернул, пользователю не показывается."""
    eval_date = today or pilot_today()
    basis_by_id: dict[str, list[LegalCitation]] = {}

    filtered_draft = 0
    filtered_archived = 0
    filtered_expired = 0
    filtered_legal_hold = 0
    filtered_unconfirmed_legal = 0
    filtered_pilot = 0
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
        if m.legal_state != "ok":
            # Закон, на который ссылается карточка, изменился — до проверки редактором не показываем.
            filtered_legal_hold += 1
            continue
        if publication_problems(m) or not has_displayable_ref(m):
            # Ссылку на норму нечем подтвердить (нет привязки, она не сверена или в тексте
            # упомянута статья вне привязок) — такую карточку пользователю не показываем.
            filtered_unconfirmed_legal += 1
            continue
        if legal_basis is not None:
            basis_by_id[m.id] = legal_basis(m)
            if len(basis_by_id[m.id]) != len(m.legal_refs):
                filtered_unconfirmed_legal += 1
                continue
        if pilot_only and pilot_blockers(m, basis_by_id.get(m.id, []), eval_date):
            filtered_pilot += 1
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
            "Регион не указан — региональные меры требуют уточнения. Укажите регион проживания или регистрации, "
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
    excluded: list[ExcludedMeasure] = []
    unknown_fields = Counter()
    questions: dict[str, FollowUp] = {}

    upcoming: list[tuple[Measure, bool]] = []

    for m in sorted(active_measures, key=lambda x: (-x.priority, x.id)):
        verdict = _evaluate_one(m, survey, residence_region, reg_region, catalog=catalog)
        if verdict.reject_reason:
            excluded.append(ExcludedMeasure(id=m.id, title=m.title, reason=verdict.reject_reason))
            # Мера отсечена только из-за того, что возраст ещё не наступил? Тогда это будущий шаг плана.
            if survey.age is not None and m.rules.age_min is not None and survey.age < m.rules.age_min:
                probe = _evaluate_one(
                    m, survey.model_copy(update={"age": m.rules.age_min}), residence_region, reg_region
                )
                if not probe.reject_reason:
                    upcoming.append((m, bool(probe.clarify)))
            continue
        # Старая анкета предлагает вернуться к неизвестному ответу в готовом плане.
        # API уточнений задаёт вопрос один раз и только после всех условий, от которых он зависит.
        missing = [key for key in verdict.causes if key in QUESTION_BY_FIELD]
        for key in missing:
            answer = survey.age_response if key == "age" else getattr(survey, key)
            if answer == "skip":
                continue
            if key not in m.rules.checks:
                unknown_fields[key] += 1
            if answer == "unknown" or (key == "age" and key in survey.model_fields_set):
                continue
            if key in m.rules.checks and key != missing[0]:
                continue
            if key not in questions:
                questions[key] = FollowUp(field=key, question=QUESTION_BY_FIELD[key], measure_ids=[], resolves=0,
                                          options=CHECK_OPTIONS if key in m.rules.checks else {})
            questions[key].measure_ids.append(m.id)
            if len(verdict.clarify) == 1:
                questions[key].resolves += 1
        basis = basis_by_id.get(m.id, [])
        source = derived_source(basis)
        item = EvaluatedMeasure(
            # Источник в выдаче собран из привязки к закону, а не из текста, введённого редактором.
            measure=m.model_copy(update={"official_source": source}) if source else m,
            legal_basis=basis,
            match_level="needs_clarification" if verdict.clarify or catalog else "matched",
            reasons=verdict.reasons,
            missing_or_clarify=verdict.clarify,
            registration_note=verdict.reg_note,
        )
        (needs_clarification if item.match_level == "needs_clarification" else matched).append(item)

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

    legal_hold_notice: Optional[str] = None
    if filtered_legal_hold:
        legal_hold_notice = (
            f"Часть мер ({filtered_legal_hold}) временно скрыта: закон, на который они опираются, изменился, "
            "и мы перепроверяем условия. Загляните позже или уточните в органе опеки."
        )

    legal_basis_notice: Optional[str] = None
    if filtered_unconfirmed_legal:
        legal_basis_notice = (
            f"Часть мер ({filtered_unconfirmed_legal}) не показана: ссылку на закон в них пока не удалось "
            "подтвердить по официальному тексту. Уточните доступные меры в органе опеки или соцзащите."
        )

    coverage_notice = None
    if not active_measures:
        region_notice = None
        coverage_notice = "Сейчас в базе нет доступных проверенных карточек. Это не означает, что вам не положена поддержка."
        fallback_guidance = coverage_notice + " Уточните меры в соцзащите своего региона или на Госуслугах (gosuslugi.ru)."
    elif filtered_pilot or filtered_expired:
        coverage_notice = "Часть карточек пока не прошла проверку или требует обновления. Список может быть неполным."

    audit = AuditTrace(
        total_in_db=len(measures),
        active_evaluated=len(active_measures),
        filtered_draft=filtered_draft,
        filtered_archived=filtered_archived,
        filtered_expired=filtered_expired,
        filtered_pilot=filtered_pilot,
        filtered_legal_hold=filtered_legal_hold,
        filtered_unconfirmed_legal=filtered_unconfirmed_legal,
        ruleset_version=ruleset_version,
        supported_regions=SUPPORTED_REGIONS,
        evaluation_date=eval_date.isoformat(),
    )

    return EvaluationResponse(
        disclaimer=("Учебные примеры, не рекомендации. " if any(m.is_demo for m in active_measures) else "") + DISCLAIMER_TEXT,
        coverage_notice=coverage_notice,
        supported_region=supported_region,
        region_notice=region_notice,
        contradictions=contradictions,
        age_pilot_notice=age_pilot_notice,
        matched=matched,
        needs_clarification=needs_clarification,
        fallback_guidance=fallback_guidance,
        legal_hold_notice=legal_hold_notice,
        legal_basis_notice=legal_basis_notice,
        excluded=excluded,
        action_plan=build_action_plan(
            matched, needs_clarification, list(questions.values()), survey=survey, today=eval_date,
            upcoming=upcoming, unknown_fields=unknown_fields,
        ),
        audit=audit,
    )


CHECK_OPTIONS = {"yes": "Да", "no": "Нет", "unknown": "Не знаю", "skip": "Не хочу отвечать"}

QUESTION_BY_FIELD = {
    "graduating": "Вы заканчиваете очную бюджетную программу в этом учебном году?",
    "continuing_budget": "После выпуска вы сразу продолжаете учиться очно на бюджете по другой программе?",
    "housing_list": "Вы включены в региональный список на получение жилья?",
    "income_confirmed": "Можете подтвердить доход не ниже МРОТ за последние 12 месяцев? Сумму указывать не нужно.",
    "previously_unemployed": "До нынешнего поиска работы вас уже признавали безработным в центре занятости?",
    "region": "В каком регионе вы сейчас живёте?",
    "age": "Сколько вам полных лет?",
    "status": "Есть ли у вас статус ребёнка-сироты или лица из числа детей-сирот? Если не уверены — спросите в органе опеки.",
    "study_status": "Вы учитесь очно на бюджете?",
    "employment_status": "Вы сейчас работаете официально или ищете работу?",
    "housing_status": "Есть ли у вас своё жильё, пригодное для жизни?",
    "registration_region": "В каком регионе у вас постоянная регистрация (прописка)?",
}


@dataclass
class _Verdict:
    reasons: list[str] = field(default_factory=list)
    clarify: list[str] = field(default_factory=list)
    causes: list[str] = field(default_factory=list)
    reg_note: Optional[str] = None
    reject_reason: Optional[str] = None


def _evaluate_one(
    m: Measure,
    survey: SurveyInput,
    residence_region: Optional[str],
    reg_region: Optional[str],
    *,
    catalog: bool = False,
) -> _Verdict:
    """Трёхзначная логика: подходит / нужно уточнить / не подходит (с объяснением причины)."""
    v = _Verdict()

    def unknown(field_name: str, text: str) -> None:
        v.clarify.append(text)
        v.causes.append(field_name)

    # 1. Регион
    if m.scope == "regional":
        region_label = ", ".join(m.regions)
        not_here = f"Мера действует только в регионе: {region_label}."
        if catalog:
            v.reasons.append(f"Регион действия — {region_label}")
            v.clarify.append(f"Проверьте регион {'регистрации' if m.requires_registration_region else 'проживания'}.")
        elif m.requires_registration_region:
            if reg_region:
                if reg_region not in m.regions:
                    v.reject_reason = f"{not_here} Важна регистрация, а вы зарегистрированы в другом регионе."
                    return v
                if residence_region and residence_region != reg_region:
                    v.reasons.append(f"Регион регистрации подходит: {reg_region}")
                    v.reg_note = (
                        f"Вы живёте в другом регионе ({residence_region}), обращаться нужно по месту регистрации ({reg_region})."
                    )
                else:
                    v.reasons.append(f"Действует в регионе: {reg_region}")
            else:
                unknown(
                    "registration_region",
                    f"Уточните, есть ли постоянная регистрация в регионе действия меры: {region_label}.",
                )
                v.reg_note = "Требуется регистрация в регионе действия меры."
        else:
            if not residence_region:
                unknown("region", f"Уточните, живёте ли вы в регионе действия меры: {region_label}.")
            elif residence_region not in m.regions:
                v.reject_reason = not_here
                return v
            else:
                v.reasons.append(f"Действует в регионе: {residence_region}")
    else:
        v.reasons.append("Федеральная мера — действует по всей России")
        if m.requires_registration_region and reg_region and residence_region and reg_region != residence_region:
            v.reg_note = "Вы живёте и зарегистрированы в разных регионах. Уточните, где можно подать заявление."
        elif m.requires_registration_region and not reg_region:
            # Короткая анкета может не включать прописку. У федеральной меры
            # тогда остаётся заметка о месте обращения. Если вопрос был задан,
            # отсутствие ответа требует уточнения и не подтверждает условие.
            if "registration_region" in survey.model_fields_set:
                unknown("registration_region", "Уточните регион постоянной регистрации и где подать заявление.")
            else:
                v.reg_note = "Уточните, где можно подать заявление с учётом места постоянной регистрации."

    rules = m.rules

    # 2. Возраст
    if rules.age_min is not None or rules.age_max is not None:
        if survey.age is None:
            bounds = " ".join(
                part
                for part in [
                    f"от {rules.age_min} лет" if rules.age_min is not None else "",
                    f"до {rules.age_max} лет" if rules.age_max is not None else "",
                ]
                if part
            )
            unknown("age", f"Укажите возраст (для этой меры: {bounds}).")
        elif rules.age_min is not None and survey.age < rules.age_min:
            v.reject_reason = f"Мера действует с {rules.age_min} лет."
            return v
        elif rules.age_max is not None and survey.age == rules.age_max and rules.age_max < 99:
            unknown("age_boundary", f"Вам уже {rules.age_max}. Уточните, действует ли мера в вашем возрасте.")
        elif rules.age_max is not None and survey.age > rules.age_max:
            if not rules.retained_after_age_max:
                v.reject_reason = f"Мера действует до {rules.age_max} лет."
                return v
            unknown("age_retained",
                f"Право возникает до {rules.age_max} лет. Если оно появилось у вас раньше "
                "(например, вы начали учёбу до этого возраста), оно может сохраняться — уточните это при обращении."
            )
        else:
            v.reasons.append(f"Возраст подходит — {survey.age} {_plural(survey.age, 'год', 'года', 'лет')}")

    # 3–6. Статус, учёба, занятость, жильё
    checks = [
        ("status", rules.statuses, survey.status, STATUS_LABELS, "Статус подходит",
         "Необходимо подтвердить социальный статус (ребёнок-сирота / оставшийся без попечения родителей / выпускник организации).",
         "Мера предназначена для детей-сирот, детей, оставшихся без попечения родителей, и лиц из их числа."),
        ("study_status", rules.study_status, survey.study_status, STUDY_LABELS, "Обучение",
         "Уточните форму обучения (очное бюджетное обучение в колледже/вузе или нет).",
         "Не подходит по учёбе: нужно — {need}."),
        ("employment_status", rules.employment_status, survey.employment_status, EMPLOYMENT_LABELS, "Занятость",
         "Уточните статус занятости (первый поиск работы, официальная работа или без работы).",
         "Не подходит по занятости: нужно — {need}."),
        ("housing_status", rules.housing_status, survey.housing_status, HOUSING_LABELS, "Жильё",
         "Уточните жилищную ситуацию (есть ли своё пригодное жильё, снимаете ли квартиру).",
         "Не подходит по жилищной ситуации: нужно — {need}."),
    ]
    for field_name, allowed, value, labels, ok_prefix, ask, reject in checks:
        if not allowed:
            continue
        if _is_unknown(value):
            unknown(field_name, ask)
        elif value not in allowed:
            v.reject_reason = reject.format(need=" или ".join(labels.get(a, a) for a in allowed))
            return v
        else:
            v.reasons.append(f"{ok_prefix}: {labels.get(value, value)}")
    for key, expected in rules.checks.items():
        answer = getattr(survey, key)
        question = QUESTION_BY_FIELD[key]
        if _is_unknown(answer):
            unknown(key, question)
        elif answer != expected:
            v.reject_reason = f"Для этой меры на вопрос «{question}» нужен ответ «{CHECK_OPTIONS[expected]}»."
            return v
        else:
            v.reasons.append(f"{question} — {CHECK_OPTIONS[answer]}")
    return v


def clarify_causes(m: Measure, survey: SurveyInput) -> list[str]:
    """Ключи для счётчиков не содержат самих ответов или текста объяснений."""
    residence = None if _is_unknown(survey.region) else survey.region
    registration = None if _is_unknown(survey.registration_region) else survey.registration_region
    verdict = _evaluate_one(m, survey, residence, registration)
    return [] if verdict.reject_reason else verdict.causes


def _plural(n: int, one: str, few: str, many: str) -> str:
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    if 2 <= n % 10 <= 4:
        return few
    return many


def _months_text(n: int) -> str:
    return f"{n} {_plural(n, 'месяц', 'месяца', 'месяцев')}"


def _years_genitive(n: int) -> str:
    return f"{n} {_plural(n, 'года', 'лет', 'лет')}"


def _months_until_birthday(
    age: int, target_age: int, birth_month: Optional[int], today: date
) -> tuple[int, int, bool]:
    """Сколько месяцев до дня рождения target_age: (минимум, максимум, известно ли точно).

    Знаем только полные годы и, если человек захотел, месяц рождения. Без месяца честно отдаём интервал.
    """
    years = target_age - age
    if birth_month is not None:
        ahead = (birth_month - today.month) % 12
        if ahead:  # день рождения в текущем месяце мог уже пройти — тогда считаем интервалом
            months = ahead + 12 * (years - 1)
            return months, months, True
    return 12 * (years - 1), 12 * years, False


def _time_left_phrase(months_min: int, months_max: int, exact: bool) -> str:
    if exact:
        return f"примерно {_months_text(months_min)}"
    if months_min == 0:
        return f"меньше {months_max} месяцев"
    return f"от {_years_genitive(months_min // 12)} до {_years_genitive(months_max // 12)}"


def build_deadlines(
    items: list[EvaluatedMeasure],
    upcoming: list[tuple[Measure, bool]],
    survey: SurveyInput,
    today: date,
) -> list[PlanDeadline]:
    """Сроки, зависящие от возраста. Берутся только из правил карточки: age_max и age_min."""
    age = survey.age
    if age is None:
        return []
    out: list[PlanDeadline] = []
    for item in items:
        m = item.measure
        limit = m.rules.age_max
        if limit is None or limit >= 99 or age > limit:
            continue
        retained_note = (
            " Если право появилось раньше (например, вы уже учитесь), оно может сохраняться и дальше — уточните при обращении."
            if m.rules.retained_after_age_max
            else ""
        )
        if age == limit:
            out.append(PlanDeadline(
                measure_id=m.id, title=m.title, where=m.where_to_apply, kind="age_limit", boundary_age=limit,
                urgency="now", months_min=0, months_max=0, retained=m.rules.retained_after_age_max,
                needs_clarification=item.match_level != "matched",
                text=(
                    f"Вам уже {limit} — это возрастная граница меры. Обратитесь как можно скорее "
                    f"и спросите, действует ли право сейчас.{retained_note}"
                ),
            ))
            continue
        lo, hi, exact = _months_until_birthday(age, limit, survey.birth_month, today)
        out.append(PlanDeadline(
            measure_id=m.id, title=m.title, where=m.where_to_apply, kind="age_limit", boundary_age=limit,
            urgency="soon" if hi <= 12 else "later", months_min=lo, months_max=hi, exact=exact,
            retained=m.rules.retained_after_age_max, needs_clarification=item.match_level != "matched",
            text=(
                f"Мера рассчитана на возраст до {limit} лет. До вашего {limit}-летия — "
                f"{_time_left_phrase(lo, hi, exact)}. Лучше обратиться до этого.{retained_note}"
            ),
        ))
    for m, needs_clarify in upcoming:
        start = m.rules.age_min
        lo, hi, exact = _months_until_birthday(age, start, survey.birth_month, today)
        out.append(PlanDeadline(
            measure_id=m.id, title=m.title, where=m.where_to_apply, kind="age_start", boundary_age=start,
            urgency="soon" if hi <= 12 else "later", months_min=lo, months_max=hi, exact=exact,
            needs_clarification=needs_clarify,
            text=(
                f"Сейчас по возрасту не подходит, но с {start} лет эту меру стоит проверить. "
                f"До вашего {start}-летия — {_time_left_phrase(lo, hi, exact)}."
            ),
        ))
    order = {"now": 0, "soon": 1, "later": 2}
    out.sort(key=lambda d: (d.kind != "age_limit", order[d.urgency], d.months_max))
    return out


def build_action_plan(
    matched: list[EvaluatedMeasure],
    needs_clarification: list[EvaluatedMeasure],
    follow_ups: list[FollowUp],
    survey: Optional[SurveyInput] = None,
    today: Optional[date] = None,
    upcoming: Optional[list[tuple[Measure, bool]]] = None,
    *,
    unknown_fields: Counter[str],
) -> ActionPlan:
    """Группирует меры по месту обращения: один визит — несколько мер, общий список документов."""
    steps: dict[str, PlanStep] = {}
    checklist: list[str] = []
    for item in [*matched, *needs_clarification]:
        m = item.measure
        where = m.where_to_apply or "Орган социальной защиты по месту жительства"
        step = steps.get(where)
        if not step:
            step = steps[where] = PlanStep(
                where=where,
                measures=[],
                documents=[],
                first_action=m.how_to_apply[0] if m.how_to_apply else "Уточните порядок оформления.",
                needs_clarification=True,
            )
        step.measures.append(m.title)
        step.items.append(PlanStepItem(
            measure_id=m.id,
            title=m.title,
            match_level=item.match_level,
            actions=list(m.how_to_apply),
            clarify=list(item.missing_or_clarify),
            deadline_note=m.deadlines,
            registration_note=item.registration_note,
        ))
        if item.match_level == "matched":
            step.needs_clarification = False
        for doc in m.documents:
            if item.match_level != "matched" and doc not in step.documents:
                step.documents_to_confirm.append(doc)
            if doc not in step.documents:
                step.documents.append(doc)
            if doc not in checklist:
                checklist.append(doc)
    ordered = sorted(steps.values(), key=lambda s: s.needs_clarification)
    for step in ordered:
        titles = "; ".join(step.measures)
        step.visit_script = (
            f"Здравствуйте! Хочу уточнить, могу ли я обратиться за поддержкой: {titles}. "
            "Какие условия нужно подтвердить, какие документы принести и есть ли срок подачи?"
        )
    follow_ups.sort(key=lambda q: (-q.resolves, -len(q.measure_ids), q.field))
    top = max(unknown_fields, key=unknown_fields.get, default=None)
    deadlines = (
        build_deadlines([*matched, *needs_clarification], upcoming or [], survey, today or pilot_today())
        if survey is not None
        else []
    )
    return ActionPlan(steps=ordered, documents_checklist=checklist, next_best_question=QUESTION_BY_FIELD.get(top),
                      next_best_field=top, next_best_count=unknown_fields.get(top, 0),
                      relevant_questions=list(unknown_fields), follow_ups=follow_ups, deadlines=deadlines)
