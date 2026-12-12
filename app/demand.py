"""Карта спроса для сотрудников фонда: на что люди приходят и чего им не хватает.

Правила приватности, на которых держится модуль:

* в базу пишутся только суточные счётчики с ключами из закрытых словарей
  (регион из перечня субъектов РФ, идентификатор карточки, имя вопроса анкеты, тип ответа);
* свободный текст, значения ответов, сочетания ответов, идентификаторы человека или сессии,
  адреса и время запроса не сохраняются;
* в отчёте ячейки меньше MIN_CELL не показываются, а период берётся только из PERIODS.
"""
from __future__ import annotations

import logging
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from app import db
from app.engine import QUESTION_BY_FIELD, SUPPORTED_REGIONS, UNKNOWN_VALUES, evaluate_measures, is_expired
from app.models import EvaluationResponse, Measure, SurveyInput

log = logging.getLogger("navigator")

MIN_CELL = 5      # ячейка меньше этого числа в отчёте скрывается
PERIODS = (7, 30, 90)
MIN_BASE = 30     # меньше этого числа расчётов выводы по долям не делаются

Key = tuple[str, str, str]            # (metric, key, detail)
Row = tuple[str, str, str, str, int]  # (day, metric, key, detail, count)

# Порядок вопросов анкеты.
FIELDS = ["region", "registration_region", "age", "status", "study_status", "employment_status", "housing_status"]
FIELD_LABELS = {
    "region": "Регион проживания",
    "registration_region": "Регион регистрации",
    "age": "Возраст",
    "status": "Социальный статус",
    "study_status": "Учёба",
    "employment_status": "Работа",
    "housing_status": "Жильё",
}
FUNNEL_LABELS = {
    "region": "Регион проживания",
    "age": "Регистрация и возраст",
    "status": "Социальный статус",
    "study_status": "Учёба",
    "employment_status": "Работа",
    "housing_status": "Жильё",
}
# Причина «нужно уточнить», которая не связана с пропущенным ответом.
AGE_RETAINED = "age_retained"
CAUSE_LABELS = {**QUESTION_BY_FIELD, **FIELD_LABELS, AGE_RETAINED: "Возраст выше порога (право могло сохраниться)"}

REGION_OTHER = "other"                  # текст не из перечня субъектов РФ
REGION_NOT_SPECIFIED = "not_specified"  # «не знаю» / «не хочу отвечать»
REGION_LABELS = {REGION_OTHER: "Регион не из перечня", REGION_NOT_SPECIFIED: "Регион не указан"}

REGIONS = [
    "Республика Адыгея", "Республика Алтай", "Республика Башкортостан", "Республика Бурятия", "Республика Дагестан",
    "Донецкая Народная Республика", "Республика Ингушетия", "Кабардино-Балкарская Республика", "Республика Калмыкия",
    "Карачаево-Черкесская Республика", "Республика Карелия", "Республика Коми", "Республика Крым",
    "Луганская Народная Республика", "Республика Марий Эл", "Республика Мордовия", "Республика Саха (Якутия)",
    "Республика Северная Осетия — Алания", "Республика Татарстан", "Республика Тыва", "Удмуртская Республика",
    "Республика Хакасия", "Чеченская Республика", "Чувашская Республика",
    "Алтайский край", "Забайкальский край", "Камчатский край", "Краснодарский край", "Красноярский край",
    "Пермский край", "Приморский край", "Ставропольский край", "Хабаровский край",
    "Амурская область", "Архангельская область", "Астраханская область", "Белгородская область", "Брянская область",
    "Владимирская область", "Волгоградская область", "Вологодская область", "Воронежская область",
    "Запорожская область", "Ивановская область", "Иркутская область", "Калининградская область", "Калужская область",
    "Кемеровская область", "Кировская область", "Костромская область", "Курганская область", "Курская область",
    "Ленинградская область", "Липецкая область", "Магаданская область", "Московская область", "Мурманская область",
    "Нижегородская область", "Новгородская область", "Новосибирская область", "Омская область",
    "Оренбургская область", "Орловская область", "Пензенская область", "Псковская область", "Ростовская область",
    "Рязанская область", "Самарская область", "Саратовская область", "Сахалинская область", "Свердловская область",
    "Смоленская область", "Тамбовская область", "Тверская область", "Томская область", "Тульская область",
    "Тюменская область", "Ульяновская область", "Херсонская область", "Челябинская область", "Ярославская область",
    "Москва", "Санкт-Петербург", "Севастополь",
    "Еврейская автономная область", "Ненецкий автономный округ", "Ханты-Мансийский автономный округ — Югра",
    "Чукотский автономный округ", "Ямало-Ненецкий автономный округ",
]
_REGION_BY_FOLD = {r.casefold(): r for r in REGIONS}

FLAGS = {
    "unsupported_region": "Регион вне пилота",
    "no_result": "Ни одной меры не нашлось",
    "reg_differs": "Живут не там, где зарегистрированы",
    "contradiction": "Противоречие в ответах",
    "hold_affected": "Расчёты, в которых не хватило снятой карточки",
}
ANSWER_TYPES = ("known", "unknown", "skip")
LOST_REASONS = {"law_changed": "изменился закон", "review_overdue": "истёк срок проверки"}
CARD_EVENTS = {"card_viewed": "viewed", "instruction_clicked": "source_clicked"}
REPORT_REASONS = {
    "outdated_info": "устарело",
    "broken_link": "не работает ссылка",
    "unclear_text": "непонятный текст",
    "wrong_match": "мера не подходит",
    "other": "другое",
}
# По какой жалобе что делать с карточкой.
REPORT_ACTIONS = {
    "outdated_info": "Сверить суммы и сроки с первоисточником.",
    "broken_link": "Заменить ссылку на официальный источник.",
    "unclear_text": "Переписать текст карточки простыми словами.",
    "wrong_match": "Проверить условия подбора в карточке.",
    "other": "Прочитать сообщения в очереди редактора.",
}

# Закрытый словарь: что вообще может оказаться в столбцах key и detail (кроме id карточек).
_VOCAB: dict[str, tuple[set[str], set[str]]] = {
    "step": ({"start", *FIELDS}, {""}),
    "region": ({*REGIONS, REGION_OTHER, REGION_NOT_SPECIFIED}, {"start", "done"}),
    "survey": ({"total"}, {""}),
    "flag": (set(FLAGS), {""}),
    "answer": (set(FIELDS), set(ANSWER_TYPES)),
}
_CARD_VOCAB: dict[str, set[str]] = {
    "measure": {"matched", "clarify"},
    "cause": set(CAUSE_LABELS),
    "lost": set(LOST_REASONS),
    "card": set(CARD_EVENTS.values()),
    "report": set(REPORT_REASONS),
}


def normalize_region(value: Optional[str]) -> str:
    """Регион приходит от клиента строкой; в счётчики попадает только название из перечня субъектов."""
    if value in UNKNOWN_VALUES:
        return REGION_NOT_SPECIFIED
    return _REGION_BY_FOLD.get(str(value).strip().casefold(), REGION_OTHER)


def answer_type(field: str, value: Any) -> str:
    """Тип ответа без самого ответа. Пропущенный возраст приходит как null."""
    if value is None:
        return "skip"
    if field != "age" and value in ("unknown", "skip"):
        return value
    return "known"


def furthest_step(survey: SurveyInput) -> Optional[str]:
    """Последний вопрос, на который есть ответ: анкета пересчитывает результат после каждого шага."""
    answered = [f for f in FIELDS if getattr(survey, f) is not None]
    return answered[-1] if answered else None


def is_complete(survey: SurveyInput) -> bool:
    return all(getattr(survey, f) is not None for f in FIELDS if f != "age")


def clarify_causes(m: Measure, survey: SurveyInput) -> list[str]:
    """Из-за каких вопросов мера ушла в «нужно уточнить» (повторяет условия app.engine._evaluate_one)."""
    causes: list[str] = []
    residence = None if survey.region in UNKNOWN_VALUES else survey.region
    registration = None if survey.registration_region in UNKNOWN_VALUES else survey.registration_region
    if m.scope == "regional":
        if m.requires_registration_region and not registration:
            causes.append("registration_region")
        elif not m.requires_registration_region and not residence:
            causes.append("region")
    rules = m.rules
    if rules.age_min is not None or rules.age_max is not None:
        if survey.age is None:
            causes.append("age")
        elif rules.age_max is not None and survey.age > rules.age_max and rules.retained_after_age_max:
            causes.append(AGE_RETAINED)
    for field, allowed in (("status", rules.statuses), ("study_status", rules.study_status),
                           ("employment_status", rules.employment_status), ("housing_status", rules.housing_status)):
        if allowed and getattr(survey, field) in UNKNOWN_VALUES:
            causes.append(field)
    causes.extend(key for key in rules.checks if getattr(survey, key) in UNKNOWN_VALUES)
    return causes


def lost_impressions(measures: list[Measure], survey: SurveyInput, today: date) -> dict[str, str]:
    """Карточки, которые человек увидел бы, если бы они не были сняты с показа: id -> причина снятия."""
    held: dict[str, str] = {}
    shadow: list[Measure] = []
    for m in measures:
        if m.status != "published":
            continue
        expired = is_expired(m, today)
        if m.legal_state == "ok" and not expired:
            continue
        held[m.id] = "law_changed" if m.legal_state != "ok" else "review_overdue"
        shadow.append(m.model_copy(update={"legal_state": "ok",
                                           "next_review_at": today.isoformat() if expired else m.next_review_at}))
    if not shadow:
        return {}
    would = evaluate_measures(shadow, survey, today=today)
    return {i.measure.id: held[i.measure.id] for i in [*would.matched, *would.needs_clarification]}


def observe(survey: SurveyInput, result: Optional[EvaluationResponse], measures: list[Measure],
            today: Optional[date] = None) -> Counter:
    """Что один расчёт добавляет в счётчики. Чистая функция: её же использует демо-набор."""
    out: Counter = Counter()
    step = furthest_step(survey)
    if step is None:
        return out
    out[("step", step, "")] += 1
    region = normalize_region(survey.region)
    if step == "region":
        out[("region", region, "start")] += 1
    if not is_complete(survey) or result is None:
        return out

    out[("survey", "total", "")] += 1
    out[("region", region, "done")] += 1
    for field in FIELDS:
        out[("answer", field, answer_type(field, getattr(survey, field)))] += 1
    if not result.supported_region:
        out[("flag", "unsupported_region", "")] += 1
    if not result.matched and not result.needs_clarification:
        out[("flag", "no_result", "")] += 1
    if result.contradictions:
        out[("flag", "contradiction", "")] += 1
    registration = normalize_region(survey.registration_region)
    if REGION_NOT_SPECIFIED not in (region, registration) and region != registration:
        out[("flag", "reg_differs", "")] += 1
    for item in result.matched:
        out[("measure", item.measure.id, "matched")] += 1
    for item in result.needs_clarification:
        out[("measure", item.measure.id, "clarify")] += 1
        for cause in clarify_causes(item.measure, survey):
            out[("cause", item.measure.id, cause)] += 1
    lost = lost_impressions(measures, survey, today or date.today())
    for card_id, reason in lost.items():
        out[("lost", card_id, reason)] += 1
    if lost:
        out[("flag", "hold_affected", "")] += 1
    return out


def _allowed(key: Key, card_ids: set[str]) -> bool:
    metric, k, detail = key
    if metric in _VOCAB:
        keys, details = _VOCAB[metric]
        return k in keys and detail in details
    return metric in _CARD_VOCAB and k in card_ids and detail in _CARD_VOCAB[metric]


class DemandMap:
    """Запись суточных счётчиков спроса и отчёт по ним."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @staticmethod
    def _today() -> date:
        return datetime.now(timezone.utc).date()

    def record(self, increments: Counter, card_ids: Iterable[str]) -> int:
        """Пишет приращения одной командой. Всё, чего нет в закрытом словаре, отбрасывается."""
        known = set(card_ids)
        day = self._today().isoformat()
        rows = [{"day": day, "metric": m, "key": k, "detail": d, "count": int(n)}
                for (m, k, d), n in sorted(increments.items()) if n > 0 and _allowed((m, k, d), known)]
        if not rows:
            return 0
        t = db.demand_counters
        if self._engine.dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import insert
        else:
            from sqlalchemy.dialects.sqlite import insert
        stmt = insert(t)
        stmt = stmt.on_conflict_do_update(index_elements=[t.c.day, t.c.metric, t.c.key, t.c.detail],
                                          set_={"count": t.c.count + stmt.excluded.count})
        with self._engine.begin() as conn:
            conn.execute(stmt, rows)
        return len(rows)

    def _safely(self, increments: Counter, card_ids: Iterable[str]) -> None:
        # Сбой аналитики не должен мешать человеку получить результат.
        try:
            self.record(increments, card_ids)
        except Exception:
            log.exception("demand_record_failed")

    def record_evaluation(self, survey: SurveyInput, result: EvaluationResponse, measures: list[Measure]) -> None:
        try:
            increments = observe(survey, result, measures)
        except Exception:
            log.exception("demand_observe_failed")
            return
        self._safely(increments, [m.id for m in measures])

    def record_session_start(self) -> None:
        self._safely(Counter({("step", "start", ""): 1}), [])

    def record_card_event(self, event: str, card_id: Optional[str], card_ids: Iterable[str]) -> None:
        if event in CARD_EVENTS and card_id:
            self._safely(Counter({("card", card_id, CARD_EVENTS[event]): 1}), card_ids)

    def record_report(self, card_id: str, reason: str, card_ids: Iterable[str]) -> None:
        self._safely(Counter({("report", card_id, reason): 1}), card_ids)

    def rows(self, days: int, today: Optional[date] = None) -> list[Row]:
        today = today or self._today()
        start = (today - timedelta(days=clamp_days(days) - 1)).isoformat()
        t = db.demand_counters
        with self._engine.connect() as conn:
            found = conn.execute(
                select(t.c.day, t.c.metric, t.c.key, t.c.detail, func.sum(t.c.count))
                .where(t.c.day >= start, t.c.day <= today.isoformat())
                .group_by(t.c.day, t.c.metric, t.c.key, t.c.detail)
            ).all()
        return [(d, m, k, x, int(n)) for d, m, k, x, n in found]

    def report(self, measures: list[Measure], days: int = 30) -> dict[str, Any]:
        today = self._today()
        return build_report(self.rows(days, today), measures, days, today)


def clamp_days(days: int) -> int:
    """Период — только из PERIODS. Иначе отчёты за N и N+1 дней вычитанием дали бы счётчики одного дня."""
    return min(PERIODS, key=lambda p: (abs(p - int(days)), p))


# --- защита малых чисел ---

def one(n: int, k: int = MIN_CELL) -> Optional[int]:
    """Одиночная ячейка: 0 показываем, 1..k-1 скрываем."""
    return None if 0 < n < k else n


def mask(values: dict[str, int], k: int = MIN_CELL) -> dict[str, Optional[int]]:
    """Скрывает малые ячейки в разбивке так, чтобы их нельзя было получить вычитанием из итога.

    Если скрытые ячейки в сумме меньше k, к ним добавляется наименьшая из видимых — и так,
    пока скрытая сумма не дойдёт до k или не кончатся ячейки.
    """
    hidden = {key for key, n in values.items() if 0 < n < k}
    visible = sorted((key for key, n in values.items() if n >= k), key=lambda key: (values[key], key))
    while hidden and sum(values[key] for key in hidden) < k and visible:
        hidden.add(visible.pop(0))
    return {key: (None if key in hidden else n) for key, n in values.items()}


def _share(part: Optional[int], whole: Optional[int]) -> Optional[float]:
    if part is None or not whole:
        return None
    return round(part / whole, 3)


def _pct(share: float) -> str:
    return f"{round(share * 100)}%"


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


# --- отчёт ---

def build_report(rows: list[Row], measures: list[Measure], days: int, today: date,
                 k: int = MIN_CELL) -> dict[str, Any]:
    """Собирает отчёт из суточных счётчиков. Одинаково работает для живых данных и демо-набора."""
    days = clamp_days(days)
    start = today - timedelta(days=days - 1)
    agg: Counter = Counter()
    daily: Counter = Counter()
    for day, metric, key, detail, n in rows:
        if not (start.isoformat() <= day <= today.isoformat()):
            continue
        agg[(metric, key, detail)] += n
        if metric == "survey":
            daily[day] += n

    def g(metric: str, key: str, detail: str = "") -> int:
        return agg.get((metric, key, detail), 0)

    cards = {m.id: m for m in measures}
    card_ids = sorted({key for (metric, key, _), n in agg.items() if metric in _CARD_VOCAB and n} | set(cards))

    surveys_raw = g("survey", "total")
    surveys = one(surveys_raw, k)
    lost_by_card = mask({c: sum(g("lost", c, r) for r in LOST_REASONS) for c in card_ids}, k)
    lost_total_raw = sum(g("lost", c, r) for c in card_ids for r in LOST_REASONS)
    totals = {
        "sessions": one(g("step", "start"), k),
        "surveys": surveys,
        "lost_impressions": one(lost_total_raw, k),
        **{flag: one(g("flag", flag), k) for flag in FLAGS},
    }

    # Воронка: сколько раз дошли до каждого вопроса. Анкета пересчитывает результат после каждого ответа,
    # поэтому шаг виден по последнему заполненному полю. Пропуск возраста приходит как null и неотличим от
    # «ещё не ответил», поэтому регистрация и возраст идут одним шагом, а счётчик шага не меньше следующего.
    reached: dict[str, int] = {}
    floor = surveys_raw
    for field in reversed(list(FUNNEL_LABELS)):
        floor = max(floor, g("step", field))
        reached[field] = floor
    reached["region"] = max(reached["region"], sum(g("region", r, "start") for r in _VOCAB["region"][0]))
    funnel = []
    if g("step", "start"):
        funnel.append({"step": "start", "label": "Открыли навигатор",
                       "n": one(max(g("step", "start"), reached["region"]), k)})
    funnel += [{"step": f, "label": FUNNEL_LABELS[f], "n": one(reached[f], k)} for f in FUNNEL_LABELS]
    for prev, cur in zip(funnel, funnel[1:]):
        cur["lost_share"] = (None if prev["n"] is None or cur["n"] is None or not prev["n"]
                             else round(1 - cur["n"] / prev["n"], 3))

    # Регионы: малые объединяются в одну строку.
    region_keys = sorted({key for (metric, key, _), n in agg.items() if metric == "region" and n})
    demand = {r: max(g("region", r, "start"), g("region", r, "done")) for r in region_keys}
    shown_regions = mask(demand, k)
    listed = [r for r in region_keys if shown_regions[r] is not None]
    small = [r for r in region_keys if shown_regions[r] is None]
    cells = {**{r: g("region", r, "done") for r in listed}, "": sum(g("region", r, "done") for r in small)}
    done = mask(cells, k)
    regions = [{
        "region": r, "label": REGION_LABELS.get(r, r),
        "supported": None if r in REGION_LABELS else r in SUPPORTED_REGIONS,
        "requests": demand[r], "completed": done[r],
        "completion": _share(done[r], demand[r]) if g("region", r, "start") >= g("region", r, "done") else None,
        "share": round(demand[r] / sum(demand.values()), 3),
    } for r in sorted(listed, key=lambda r: -demand[r])]
    small_total = sum(demand[r] for r in small)
    regions_small = {"hidden": bool(small), "requests": one(small_total, k)} if small else None

    # Вопросы: доля «не знаю» / «не хочу отвечать» и цена вопроса в показах «нужно уточнить».
    cause_by_card = {c: mask({f: g("cause", c, f) for f in CAUSE_LABELS}, k) for c in card_ids}
    questions = []
    for field in FIELDS:
        types = mask({t: g("answer", field, t) for t in ANSWER_TYPES}, k)
        unsure = None if types["unknown"] is None or types["skip"] is None else types["unknown"] + types["skip"]
        questions.append({
            "field": field, "label": FIELD_LABELS[field], **types,
            "unknown_share": _share(types["unknown"], surveys), "skip_share": _share(types["skip"], surveys),
            "unsure_share": _share(unsure, surveys),
            "clarify_impressions": sum(cause_by_card[c][field] or 0 for c in card_ids),
        })

    # Карточки: показы -> открытия -> переход к источнику -> жалобы, плюс потерянные показы.
    measure_rows = []
    for c in card_ids:
        m = cards.get(c)
        shown_raw = g("measure", c, "matched") + g("measure", c, "clarify")
        parts = mask({"matched": g("measure", c, "matched"), "clarify": g("measure", c, "clarify")}, k)
        reports = mask({r: g("report", c, r) for r in REPORT_REASONS}, k)
        reports_total_raw = sum(g("report", c, r) for r in REPORT_REASONS)
        views = one(g("card", c, "viewed"), k)
        causes = sorted(({"field": f, "label": CAUSE_LABELS[f], "n": n}
                         for f, n in cause_by_card[c].items() if n), key=lambda x: -x["n"])
        # Если сумма по карточке скрыта (в том числе ради чужой редкой ячейки), разбивка её выдать не должна.
        lost_reasons = (dict.fromkeys(LOST_REASONS) if lost_by_card[c] is None
                        else mask({r: g("lost", c, r) for r in LOST_REASONS}, k))
        visible = bool(m and m.status == "published" and m.legal_state == "ok" and not is_expired(m, today))
        row = {
            "id": c, "title": m.title if m else c, "scope": m.scope if m else None,
            "hidden_now": not visible, "published": bool(m and m.status == "published"),
            "shown": one(shown_raw, k), **parts,
            "clarify_share": _share(parts["clarify"], one(shown_raw, k)),
            "causes": causes,
            "views": views, "source_clicks": one(g("card", c, "source_clicked"), k),
            "open_rate": _share(views, one(shown_raw, k)) if views is not None and views <= shown_raw else None,
            "reports": one(reports_total_raw, k),
            "report_reasons": sorted(({"reason": r, "label": REPORT_REASONS[r], "n": n}
                                      for r, n in reports.items() if n), key=lambda x: -x["n"]),
            "report_rate": _share(one(reports_total_raw, k), views),
            "lost": lost_by_card[c], "lost_reasons": lost_reasons,
            "lost_reason": max(LOST_REASONS, key=lambda r: g("lost", c, r)) if lost_by_card[c] else None,
        }
        if any(row[f] != 0 for f in ("shown", "views", "reports", "lost")):
            measure_rows.append(row)
    measure_rows.sort(key=lambda r: -((r["shown"] or 0) + (r["lost"] or 0)))

    day_list = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    daily_masked = mask({d: daily.get(d, 0) for d in day_list}, k)

    report = {
        "period": {"days": days, "from": start.isoformat(), "to": today.isoformat()},
        "min_cell": k, "min_base": MIN_BASE,
        "totals": totals,
        "daily": [{"day": d, "surveys": daily_masked[d]} for d in day_list],
        "funnel": funnel,
        "regions": regions, "regions_small": regions_small,
        "questions": questions,
        "measures": measure_rows,
        "privacy": {
            "stored": "Только суточные счётчики: регион из перечня субъектов РФ, номер карточки, название вопроса "
                      "и тип ответа («ответил», «не знаю», «не хочу отвечать»).",
            "not_stored": "Сами ответы и их сочетания, свободный текст, идентификаторы человека или сессии, "
                          "IP-адреса, время запроса.",
            "small_numbers": f"Числа меньше {k} скрыты и не восстанавливаются вычитанием из итога; "
                             f"период отчёта — только {', '.join(map(str, PERIODS))} дней.",
            "counting": "Считаются расчёты, а не люди: если человек изменил ответ или открыл страницу заново, "
                        "расчёт учитывается ещё раз.",
        },
    }
    report["insights"] = build_insights(report)
    return report


def build_insights(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Выводы для сотрудников фонда. Строятся только из чисел, которые уже прошли защиту малых чисел."""
    days = report["period"]["days"]
    surveys = report["totals"]["surveys"]
    if not surveys or surveys < MIN_BASE:
        return [{
            "kind": "not_enough_data", "title": "Для выводов пока мало данных",
            "evidence": f"За {days} дн. расчётов меньше {MIN_BASE}. Выводы по долям на таком объёме ненадёжны, "
                        "поэтому мы их не показываем.",
            "action": "Дождаться трафика или увеличить период.", "target": None,
        }]
    out: list[dict[str, Any]] = []

    candidates = [r for r in report["regions"] if r["supported"] is False]
    if candidates:
        top = candidates[0]
        pilot = next((r for r in report["regions"] if r["supported"]), None)
        evidence = f"{_num(top['requests'])} запросов за {days} дн. — {_pct(top['share'])} всех обращений. " \
                   "Этим людям сейчас показываются только федеральные меры."
        if top["completion"] is not None and pilot and pilot["completion"] is not None:
            evidence += f" До конца анкеты доходят {_pct(top['completion'])} против {_pct(pilot['completion'])} " \
                        f"в регионе пилота ({pilot['label']})."
        out.append({"kind": "next_region", "title": f"Следующий регион — {top['label']}", "evidence": evidence,
                    "action": f"Собрать и проверить региональные карточки: {top['label']}.", "target": top["region"]})

    for reason, title in (("law_changed", "Карточка снята после изменения закона, а её ждут"),
                          ("review_overdue", "Карточка скрыта из-за просроченной проверки, а её ждут")):
        lost = [m for m in report["measures"] if m["lost"] and m["lost_reasons"][reason]]
        if not lost:
            continue
        top = max(lost, key=lambda m: m["lost_reasons"][reason])
        if not top["hidden_now"]:
            action = "Карточка уже возвращена. Чем быстрее проверка после изменения закона, тем меньше потерь."
        elif top["published"]:
            action = "Проверить эту карточку первой и вернуть в выдачу."
        else:
            action = "Карточка снята с публикации. Решить, чем закрыть этот запрос."
        out.append({
            "kind": "lost_impressions", "title": title,
            "evidence": f"«{top['title']}»: {_num(top['lost_reasons'][reason])} раз за {days} дн. человек подходил под условия, "
                        "но карточку не увидел.",
            "action": action,
            "target": top["id"],
        })

    asked = [q for q in report["questions"] if q["unsure_share"] is not None and (q["unknown"] or q["skip"])]
    if asked:
        top = max(asked, key=lambda q: q["unsure_share"])
        if top["unsure_share"] >= 0.1:
            mostly_unknown = (top["unknown"] or 0) >= (top["skip"] or 0)
            evidence = f"На вопросе «{top['label']}» {_pct(top['unknown_share'])} выбирают «не знаю» " \
                       f"и {_pct(top['skip_share'])} — «не хочу отвечать»."
            if top["clarify_impressions"]:
                evidence += f" Из-за него {_num(top['clarify_impressions'])} показов мер ушли в «нужно уточнить»."
            out.append({
                "kind": "question", "title": f"Переформулировать вопрос «{top['label']}»", "evidence": evidence,
                "action": "Упростить формулировку и подсказать, где это узнать." if mostly_unknown
                          else "Объяснить рядом с вопросом, зачем он нужен и что ответ не сохраняется.",
                "target": top["field"],
            })

    complained = [m for m in report["measures"] if m["report_rate"] is not None and m["reports"]]
    if complained:
        top = max(complained, key=lambda m: m["report_rate"])
        reason = top["report_reasons"][0] if top["report_reasons"] else None
        out.append({
            "kind": "rewrite_card", "title": "Карточка, на которую жалуются чаще всего",
            "evidence": f"«{top['title']}»: {_num(top['reports'])} сообщений на {_num(top['views'])} открытий "
                        f"({_pct(top['report_rate'])})"
                        + (f", чаще всего — «{reason['label']}»." if reason else "."),
            "action": REPORT_ACTIONS[reason["reason"]] if reason else REPORT_ACTIONS["other"], "target": top["id"],
        })

    unclear = [m for m in report["measures"] if m["clarify_share"] is not None and m["shown"] >= MIN_BASE
               and m["causes"]]
    if unclear:
        top = max(unclear, key=lambda m: m["clarify_share"])
        if top["clarify_share"] >= 0.3:
            cause = top["causes"][0]
            out.append({
                "kind": "clarify_card", "title": "Мера, которая чаще всего остаётся под вопросом",
                "evidence": f"«{top['title']}»: {_pct(top['clarify_share'])} показов — «нужно уточнить», "
                            f"чаще всего из-за вопроса «{cause['label']}» ({_num(cause['n'])}).",
                "action": "Написать в карточке, как человеку самому проверить это условие.", "target": top["id"],
            })

    drops = [s for s in report["funnel"][1:] if s.get("lost_share")]
    if drops:
        idx = max(range(1, len(report["funnel"])), key=lambda i: report["funnel"][i].get("lost_share") or 0)
        step = report["funnel"][idx]
        if step["lost_share"] >= 0.1 and step["step"] in FUNNEL_LABELS:
            out.append({
                "kind": "drop_off", "title": f"Анкету чаще всего бросают на шаге «{FUNNEL_LABELS[step['step']]}»",
                "evidence": f"До него доходят {_num(report['funnel'][idx - 1]['n'])}, отвечают {_num(step['n'])}: "
                            f"теряется {_pct(step['lost_share'])}.",
                "action": "Проверить формулировку и варианты ответа на этом шаге.", "target": step["step"],
            })

    opened = [m for m in report["measures"] if m["open_rate"] is not None and m["shown"] >= MIN_BASE]
    if len(opened) >= 2:
        low = min(opened, key=lambda m: m["open_rate"])
        best = max(opened, key=lambda m: m["open_rate"])
        if low["open_rate"] <= best["open_rate"] / 2:
            out.append({
                "kind": "low_open", "title": "Карточку показывают, но не открывают",
                "evidence": f"«{low['title']}»: показана {_num(low['shown'])} раз, открыта {_num(low['views'])} "
                            f"({_pct(low['open_rate'])}; у самой открываемой — {_pct(best['open_rate'])}).",
                "action": "Переписать заголовок и короткое описание: по ним не видно, что это за помощь.",
                "target": low["id"],
            })

    no_result = report["totals"]["no_result"]
    if no_result and no_result / surveys >= 0.1:
        out.append({
            "kind": "no_result", "title": "Многим нечего показать",
            "evidence": f"{_num(no_result)} расчётов из {_num(surveys)} ({_pct(no_result / surveys)}) "
                        "закончились без единой меры.",
            "action": "Посмотреть, для каких ситуаций в базе нет карточек.", "target": None,
        })
    return out
