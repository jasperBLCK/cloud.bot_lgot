"""Предпросмотр только правил, без публикации, сбора анкет и записи событий."""
from collections import Counter

from pydantic import BaseModel

from app.engine import UNKNOWN_VALUES, _evaluate_one
from app.models import Measure, MeasureRules, SurveyInput


class RuleChanges(MeasureRules, extra="forbid"):
    pass


class PreviewInput(BaseModel):
    expected_version: int
    changes: RuleChanges


def profiles(before: Measure, after: Measure):
    region = before.regions[0] if before.scope == "regional" and before.regions else "Смоленская область"
    base = SurveyInput(region=region, registration_region=region, age=20, status="grad_orphan",
                       study_status="full_time_budget", employment_status="employed", housing_status="renting",
                       graduating="yes", continuing_budget="no", previously_unemployed="no",
                       housing_list="yes", income_confirmed="yes")
    ages = {17, 18, 22, 23, 24}
    for rules in (before.rules, after.rules):
        for limit in (rules.age_min, rules.age_max):
            if limit is not None and 0 <= limit < 99:
                ages.update(n for n in (limit - 1, limit, limit + 1) if 0 <= n <= 120)
    for age in sorted(ages):
        yield f"Учёба и работа, {age}", base.model_copy(update={"age": age})
        yield f"Первый поиск работы, {age}", base.model_copy(update={
            "age": age, "study_status": "not_studying", "employment_status": "seeking_first_job",
            "graduating": None, "continuing_budget": None,
        })
    other = "Москва" if region != "Москва" else "Смоленская область"
    for name, changes in (
        ("Другой статус", {"status": "other"}),
        ("Не знает статус", {"status": "unknown"}),
        ("Живёт в другом регионе", {"region": other}),
        ("Регистрация в другом регионе", {"registration_region": other}),
        ("Есть жильё", {"housing_status": "has_housing"}),
        ("До выпуска ещё несколько лет", {"graduating": "no"}),
        ("Продолжит учёбу", {"continuing_budget": "yes"}),
        ("Не знает о списке", {"age": 24, "housing_list": "unknown"}),
        ("Не подтверждает доход", {"age": 24, "income_confirmed": "no"}),
        ("Уже был признан безработным", {"previously_unemployed": "yes", "study_status": "not_studying",
                                        "employment_status": "seeking_first_job"}),
    ):
        yield name, base.model_copy(update=changes)


def outcome(card: Measure, survey: SurveyInput) -> dict:
    residence = None if survey.region in UNKNOWN_VALUES else survey.region
    registration = None if survey.registration_region in UNKNOWN_VALUES else survey.registration_region
    verdict = _evaluate_one(card, survey, residence, registration)
    if verdict.reject_reason:
        return {"level": "excluded", "reason": verdict.reject_reason}
    return {"level": "needs_clarification" if verdict.clarify else "matched", "clarify": verdict.clarify}


def preview(card: Measure, changes: RuleChanges) -> dict:
    rules = MeasureRules(**{**card.rules.model_dump(), **changes.model_dump(exclude_unset=True)})
    lo = 0 if rules.age_min is None else rules.age_min
    hi = 120 if rules.age_max is None else rules.age_max
    if not 0 <= lo <= hi <= 120:
        raise ValueError("Проверьте возрастные границы.")
    candidate = card.model_copy(update={"rules": rules})
    before, after = Counter(), Counter()
    differences = []
    for name, survey in profiles(card, candidate):
        old, new = outcome(card, survey), outcome(candidate, survey)
        before[old["level"]] += 1
        after[new["level"]] += 1
        if old != new:
            differences.append({"scenario": name, "profile": survey.model_dump(exclude_none=True),
                                "before": old, "after": new})
    return {
        "synthetic": True, "tested": before.total(), "before": before, "after": after,
        "differences": differences, "rules": rules, "expected_version": card.version,
        "notice": "Сравниваются только условия, независимо от публикации и актуальности. Это не прогноз спроса.",
    }
