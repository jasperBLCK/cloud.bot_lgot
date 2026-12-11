"""Синтетический демо-набор для карты спроса.

Нужен, чтобы показать карту без реального трафика. Это не статистика: ответы «посетителей»
придуманы генератором с фиксированным зерном, реальных людей за ними нет. Настоящие здесь только
карточки и правила подбора — каждый придуманный расчёт проходит через тот же движок и ту же функцию
учёта (`app.demand.observe`), что и живой запрос.

Набор собирается в памяти и в базу не пишется, поэтому смешаться с живыми счётчиками не может.
Подключается только при APP_ENV != production.
"""
from __future__ import annotations

import random
from collections import Counter
from datetime import date, timedelta
from typing import Any

from app.demand import CARD_EVENTS, FIELDS, REPORT_REASONS, Row, build_report, clamp_days, observe
from app.engine import SUPPORTED_REGIONS, evaluate_measures, is_expired
from app.models import Measure, SurveyInput

SEED = 2026
SESSIONS_PER_DAY = 60
NOTICE = (
    "Синтетические данные — не статистика. Ответы посетителей сгенерированы программой (зерно {seed}), реальных людей за ними нет. "
    "Цифры показывают, как выглядит карта и какие выводы она умеет делать, но о реальном спросе ничего не говорят."
)

# Придуманные доли ответов. Регионы — только те, что есть в анкете.
ANSWERS: dict[str, list[tuple[Any, float]]] = {
    "region": [("Смоленская область", 46), ("Москва", 21), ("Ярославская область", 14),
               ("Новосибирская область", 8), ("unknown", 5), ("skip", 6)],
    "age": [(17, 5), (18, 16), (19, 18), (20, 16), (21, 13), (22, 11), (23, 10), (24, 6), (None, 5)],
    "status": [("orphan", 33), ("left_without_parental_care", 19), ("grad_orphan", 15), ("other", 6),
               ("unknown", 21), ("skip", 6)],
    "study_status": [("full_time_budget", 45), ("part_time", 12), ("not_studying", 35), ("unknown", 4), ("skip", 4)],
    "employment_status": [("seeking_first_job", 30), ("unemployed", 15), ("employed", 35), ("unknown", 7),
                          ("skip", 13)],
    "housing_status": [("no_housing", 30), ("renting", 25), ("unsuitable_housing", 8), ("has_housing", 20),
                       ("unknown", 12), ("skip", 5)],
}
EMPLOYMENT_OF_STUDENTS = [("seeking_first_job", 6), ("unemployed", 3), ("employed", 40), ("unknown", 7), ("skip", 13)]
# Доля тех, кто закрывает анкету, не ответив на вопрос.
DROP = {"region": 0.07, "registration_region": 0.03, "age": 0.03, "status": 0.16, "study_status": 0.04,
        "employment_status": 0.05, "housing_status": 0.05}
DROP_AFTER_UNSUPPORTED_REGION = 0.22   # увидели «региональной базы пока нет» и ушли
HOLD_WINDOW = (5, 11)                  # сколько дней назад карточка была снята после изменения закона
REPORT_WEIGHTS_PROBLEM = [("unclear_text", 60), ("outdated_info", 20), ("wrong_match", 10), ("broken_link", 5),
                          ("other", 5)]

_cache: dict[tuple, list[Row]] = {}


def _pick(rng: random.Random, options: list[tuple[Any, float]]) -> Any:
    return rng.choices([o for o, _ in options], weights=[w for _, w in options])[0]


def _registration(rng: random.Random, region: str) -> str:
    if region in ("unknown", "skip"):
        return _pick(rng, [("Смоленская область", 40), ("Другой регион", 20), ("unknown", 25), ("skip", 15)])
    options = [(region, 80), ("Другой регион", 6), ("unknown", 4), ("skip", 3)]
    if region != "Смоленская область":
        options.append(("Смоленская область", 7))
    return _pick(rng, options)


def _stable(tag: str, card_id: str) -> float:
    return random.Random(f"{SEED}:{tag}:{card_id}").random()


def _day_counts(day: date, measures: list[Measure], today: date, roles: dict[str, str]) -> Counter:
    rng = random.Random(f"{SEED}:{day.isoformat()}")
    out: Counter = Counter()
    sessions = int(SESSIONS_PER_DAY * (0.7 if day.weekday() >= 5 else 1.0) * rng.uniform(0.8, 1.2))
    for _ in range(sessions):
        out[("step", "start", "")] += 1
        answers: dict[str, Any] = {}
        for field in FIELDS:
            leave = DROP[field]
            if field == "registration_region" and answers["region"] not in (*SUPPORTED_REGIONS, "unknown", "skip"):
                leave += DROP_AFTER_UNSUPPORTED_REGION
            if rng.random() < leave:
                break
            if field == "registration_region":
                answers[field] = _registration(rng, answers["region"])
            elif field == "employment_status" and answers["study_status"] == "full_time_budget":
                answers[field] = _pick(rng, EMPLOYMENT_OF_STUDENTS)
            else:
                answers[field] = _pick(rng, ANSWERS[field])
            if field != FIELDS[-1]:
                # Анкета пересчитывает результат после каждого ответа — повторяем это.
                out.update(observe(SurveyInput(**answers), None, measures, today))
        else:
            survey = SurveyInput(**answers)
            result = evaluate_measures(measures, survey, today=today)
            out.update(observe(survey, result, measures, today))
            for item in [*result.matched, *result.needs_clarification]:
                card = item.measure.id
                open_rate = 0.07 if card == roles.get("low_open") else 0.3 + 0.3 * _stable("open", card)
                if rng.random() >= open_rate:
                    continue
                out[("card", card, CARD_EVENTS["card_viewed"])] += 1
                if rng.random() < 0.35:
                    out[("card", card, CARD_EVENTS["instruction_clicked"])] += 1
                if card == roles.get("problem"):
                    if rng.random() < 0.1:
                        out[("report", card, _pick(rng, REPORT_WEIGHTS_PROBLEM))] += 1
                elif rng.random() < 0.012:
                    out[("report", card, rng.choice(list(REPORT_REASONS)))] += 1
    return out


def _roles(measures: list[Measure], today: date) -> dict[str, str]:
    """Каким карточкам в демо отведена роль: снята после изменения закона, непонятный текст, не открывают."""
    active = sorted(m.id for m in measures
                    if m.status == "published" and m.legal_state == "ok" and not is_expired(m, today))
    roles: dict[str, str] = {}
    with_law = [c for c in active if next(m for m in measures if m.id == c).legal_refs]
    if with_law:
        roles["held"] = with_law[0]
    for role in ("problem", "low_open"):
        free = [c for c in active if c not in roles.values()]
        if free:
            roles[role] = max(free, key=lambda c: _stable(role, c))
    return roles


def demo_rows(measures: list[Measure], days: int, today: date) -> list[Row]:
    """Суточные счётчики демо-набора в том же виде, в каком живые лежат в таблице demand_counters."""
    days = clamp_days(days)
    key = (today, days, tuple((m.id, m.version, m.status, m.legal_state, m.next_review_at) for m in measures))
    if key in _cache:
        return _cache[key]
    roles = _roles(measures, today)
    held_on = [m.model_copy(update={"legal_state": "changed"}) if m.id == roles.get("held") else m for m in measures]
    rows: list[Row] = []
    for back in range(days):
        day = today - timedelta(days=back)
        base = held_on if HOLD_WINDOW[0] <= back <= HOLD_WINDOW[1] else measures
        rows += [(day.isoformat(), m, k, d, n) for (m, k, d), n in _day_counts(day, base, today, roles).items()]
    if len(_cache) >= 6:
        _cache.clear()
    _cache[key] = rows
    return rows


def demo_report(measures: list[Measure], days: int, today: date) -> dict[str, Any]:
    report = build_report(demo_rows(measures, days, today), measures, days, today)
    report.update({"source": "demo", "synthetic": True, "notice": NOTICE.format(seed=SEED)})
    return report
