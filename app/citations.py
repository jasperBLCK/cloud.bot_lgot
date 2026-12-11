"""Что из юридических ссылок можно показать пользователю.

Правило одно: ссылка на норму попадает в выдачу только из структурной привязки
`legal_refs`, а её реквизиты и цитата берутся из сохранённого официального текста.
Свободный текст карточки (описание, шаги, условия) не может ссылаться на статью
или акт, которых нет в привязках: такая карточка не публикуется и не показывается.

Всё здесь детерминировано: регулярные выражения и сравнение строк, без языковых моделей.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable, Iterator, Optional

from app.legal import ACTS, WHOLE_ACT, _ANNOTATION, fingerprint
from app.models import LegalCitation, LegalRef, Measure, OfficialSource

# Поля, которые видит пользователь и которые редактор заполняет свободным текстом.
# `official_source` сюда не входит: в выдаче он заменяется источником, собранным из привязок.
FREE_TEXT_FIELDS = (
    "title", "short_description", "amount_or_calc", "deadlines", "where_to_apply",
    "exceptions", "clarifying_questions", "target_groups", "documents", "how_to_apply", "editor",
)

QUOTE_LIMIT = 600

_NUM = r"\d+(?:[.\-]\d+)*"
_ARTICLES = re.compile(rf"\bст(?:\.|ать[а-я]+)\s*({_NUM}(?:\s*(?:,|и|или)\s*{_NUM})*)")
_CLAUSES = re.compile(
    rf"(?<!\d )\b(?:пп\.|п\.|ч\.|подпункт[а-я]*|пункт[а-я]*|част[а-я]+)\s*({_NUM}(?:\s*(?:,|и|или)\s*{_NUM})*)"
)
# Номер акта: «159-ФЗ», «№ 89-з» либо «№ 123» рядом со словом «закон / постановление / приказ / указ».
# Просто «№ 5» (форма справки, общежитие) ссылкой на акт не считается.
_ACT_NUMBER = re.compile(
    r"(?:№\s*|\b)(\d+(?:\s*-\s*|-?)(?:фкз|фз|оз|з|пп|п))\b"
    r"|\b(?:закон|постановлени|распоряжени|приказ|указ)[^.;№]{0,80}№\s*(\d[\d\-/]*(?:[а-я]{1,3}\b)?)"
)
_OTHER_ACT = re.compile(
    r"\bкодекс[а-я]*|\b(?:жк|тк|гк|нк|ск|бк|гпк|упк|ук|кас|коап)\s+рф\b|\bконституци[а-я]+"
    r"|\b(?:постановлени[а-я]+|распоряжени[а-я]+|указ[а-я]*)\s+(?:правительств|президент|губернатор|администраци|министерств)[а-я]*"
    r"|\bприказ[а-я]*\s+мин[а-я]+"
)
_CLAUSE_HEAD = re.compile(rf"^({_NUM})\.(?: |$)")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().replace("ё", "е").replace("\xa0", " "))


def _numbers(group: str) -> list[str]:
    return [n.replace("-", ".") for n in re.findall(_NUM, group)]


def _act_number(raw: str) -> str:
    return re.sub(r"\s+", "", raw).rstrip(".,;")


def free_texts(measure: Measure) -> Iterator[tuple[str, str]]:
    for name in FREE_TEXT_FIELDS:
        value = getattr(measure, name)
        for text in value if isinstance(value, list) else [value]:
            if text:
                yield name, text


def unbacked_mentions(measure: Measure) -> list[str]:
    """Упоминания актов, статей и пунктов в свободном тексте, не подтверждённые привязками карточки."""
    refs = tuple((ref.act_id, ref.article, ref.clause) for ref in measure.legal_refs)
    return list(_check_texts(refs, tuple(free_texts(measure))))


@lru_cache(maxsize=128)
def _check_texts(refs: tuple[tuple[str, str, Optional[str]], ...],
                 texts: tuple[tuple[str, str], ...]) -> tuple[str, ...]:
    """Повторные расчёты (в том числе карта спроса) не сканируют неизменённый текст заново.

    Ключ зависит от самих текстов и привязок, даже если версия не поменялась.
    Анкета и решение о доступности карточки в кэш не попадают.
    """
    by_act: dict[str, list[LegalRef]] = {}
    for act_id, article, clause in refs:
        act = ACTS.get(act_id)
        if act:
            ref = LegalRef(act_id=act_id, article=article, clause=clause)
            by_act.setdefault(act.number.lower(), []).append(ref)

    problems: list[str] = []
    for name, original in texts:
        text = _norm(original)
        found: list[str] = [f"акт «{m.group(0)}» не входит в справочник сверяемых законов"
                            for m in _OTHER_ACT.finditer(text)]
        mentioned_acts = []
        for m in _ACT_NUMBER.finditer(text):
            number = _act_number(m.group(1) or m.group(2))
            if number in by_act:
                mentioned_acts.append(number)
            else:
                found.append(f"акт № {number} не привязан к карточке")
        scope = [r for n in mentioned_acts for r in by_act[n]] or [r for refs in by_act.values() for r in refs]
        articles = {r.article for r in scope if r.article != WHOLE_ACT}
        clauses = {r.clause for r in scope if r.clause}
        for m in _ARTICLES.finditer(text):
            found += [f"статья {n} не привязана к карточке" for n in _numbers(m.group(1)) if n not in articles]
        for m in _CLAUSES.finditer(text):
            found += [f"пункт (часть) {n} не указан в привязке" for n in _numbers(m.group(1)) if n not in clauses]
        problems += [f"{name}: {p} («{original[:80]}»)" for p in dict.fromkeys(found)]
    return tuple(problems)


def publication_problems(measure: Measure) -> list[str]:
    """Почему карточку нельзя показывать пользователю с точки зрения ссылок на нормы."""
    if not measure.legal_refs:
        return ["Нет привязки к закону (legal_refs): ссылку на норму нечем подтвердить."]
    return [f"Ссылка на норму в тексте не подтверждена привязкой — {p}" for p in unbacked_mentions(measure)]


def has_displayable_ref(measure: Measure) -> bool:
    """Каждая привязка ведёт на сверенную статью или на зарегистрированный региональный акт."""
    return bool(measure.legal_refs) and all(
        r.act_id in ACTS and (
            (r.article == WHOLE_ACT and ACTS[r.act_id].tracks_amendments) or
            (r.article != WHOLE_ACT and r.checked_fingerprint)
        )
        for r in measure.legal_refs
    )


# --- работа с сохранённым официальным текстом ---

def _clean_lines(article_text: str) -> list[str]:
    lines = (re.sub(r"\s+", " ", _ANNOTATION.sub("", line)).strip() for line in article_text.split("\n"))
    return [line for line in lines if line]


def article_heading(article_text: str) -> str:
    lines = _clean_lines(article_text)
    return lines[0] if lines else ""


def clause_text(article_text: str, clause: str) -> Optional[str]:
    """Дословный текст пункта (части) статьи или None, если такого пункта в статье нет.

    Редакционные пометки портала («В редакции Федерального закона…») из текста убраны.
    Пункт, утративший силу (от него остался один номер), считается отсутствующим.
    """
    out: list[str] = []
    for line in _clean_lines(article_text)[1:]:
        head = _CLAUSE_HEAD.match(line)
        if head:
            if out:
                break
            if head.group(1) == clause:
                out.append(line)
        elif out:
            out.append(line)
    text = " ".join(out)
    return text if text and text.rstrip(".") != clause else None


def _shorten(text: str) -> tuple[str, bool]:
    if len(text) <= QUOTE_LIMIT:
        return text, False
    return text[:QUOTE_LIMIT].rsplit(" ", 1)[0], True


Snapshots = Callable[[str, str, str], Optional[dict]]  # (act_id, article, fingerprint) -> запись legal_articles


def build_citations(measure: Measure, snapshot: Snapshots) -> list[LegalCitation]:
    """Ссылки на нормы для показа пользователю: только из привязок и сохранённого официального текста."""
    out: list[LegalCitation] = []
    for ref in measure.legal_refs:
        act = ACTS.get(ref.act_id)
        if not act:
            continue
        base = dict(act_id=act.id, act_title=act.title, url=act.url)
        if ref.article == WHOLE_ACT:
            if not act.tracks_amendments:
                continue
            out.append(LegalCitation(
                **base, status="act_only", edition=ref.checked_edition,
                note="Указан закон целиком: сводного официального текста на портале нет, поэтому статья и цитата "
                     "не приводятся, а текст нормы автоматически не сверяется. Отслеживается только появление "
                     "законов, которые его изменяют"
                     + (f" (последний учтённый — от {ref.checked_edition})." if ref.checked_edition else
                        "; первая сверка ещё не выполнена."),
            ))
            continue
        row = snapshot(ref.act_id, ref.article, ref.checked_fingerprint) if ref.checked_fingerprint else None
        if not row or fingerprint(row["text"]) != ref.checked_fingerprint:
            continue  # статья не подтверждена сохранённым официальным текстом — пользователю не показываем
        body = clause_text(row["text"], ref.clause) if ref.clause else None
        lines = _clean_lines(row["text"])
        quote, truncated = _shorten(body or " ".join(lines[1:2]))
        fetched = row["fetched_at"]
        out.append(LegalCitation(
            **base, status="verified", article=ref.article, clause=ref.clause if body else None,
            heading=lines[0], edition=ref.checked_edition, quote=quote or None, quote_truncated=truncated,
            text_fetched_at=fetched.date().isoformat() if fetched else None,
            note=None if body or not ref.clause else
            f"Пункт {ref.clause} в сохранённом тексте статьи не найден — показано начало статьи.",
        ))
    return out


def citation_label(c: LegalCitation) -> str:
    parts = [c.act_title]
    if c.article:
        parts.append(f"статья {c.article}")
    if c.clause:
        parts.append(f"пункт (часть) {c.clause}")
    return ", ".join(parts)


def derived_source(citations: list[LegalCitation]) -> Optional[OfficialSource]:
    """Источник для кнопки «Открыть официальный источник»: из привязки, а не из текста редактора."""
    if not citations:
        return None
    first = citations[0]
    return OfficialSource(title=citation_label(first), url=first.url)
