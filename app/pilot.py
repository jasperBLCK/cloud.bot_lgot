from datetime import date

from app.citations import publication_problems
from app.models import LegalCitation, Measure


def pilot_problems(card: Measure, basis: list[LegalCitation], today: date) -> list[str]:
    """Проверки содержания общие для допуска, очереди редактора и выдачи."""
    problems = publication_problems(card)
    if card.legal_state != "ok":
        problems.append("Разберите изменение закона.")
    if not basis or len(basis) != len(card.legal_refs) or any(
        not ref.checked_fingerprint or (ref.clause and ref.clause != citation.clause)
        for ref, citation in zip(card.legal_refs, basis)
    ):
        problems.append("Сверьте все привязки и пункты с официальным источником.")
    if not all(value and value.strip() for value in (
        card.title, card.category, card.short_description, card.amount_or_calc,
        card.where_to_apply, card.editor, *card.how_to_apply,
    )) or not card.how_to_apply:
        problems.append("Заполните описание, категорию, размер или расчёт, место и порядок обращения, редактора.")
    if card.scope == "regional" and not any(r.strip() for r in card.regions):
        problems.append("Укажите регион действия.")
    lo, hi = card.rules.age_min, card.rules.age_max
    if not 0 <= (lo if lo is not None else 0) <= (hi if hi is not None else 120) <= 120:
        problems.append("Проверьте возрастные границы.")
    try:
        collected = date.fromisoformat(card.data_collected_at)
        verified = date.fromisoformat(card.verified_at or "")
        review = date.fromisoformat(card.next_review_at or "")
        if not collected <= verified <= today <= review:
            problems.append("Проверьте последовательность дат сбора, проверки и следующего пересмотра.")
    except ValueError:
        problems.append("Укажите даты сбора, проверки и пересмотра в формате ГГГГ-ММ-ДД.")
    return problems


def pilot_blockers(card: Measure, basis: list[LegalCitation], today: date) -> list[str]:
    problems = pilot_problems(card, basis, today)
    if card.is_demo or not card.pilot_approved or card.verification != "source_checked":
        problems.append("Требуется явный допуск проверяющего к пилоту.")
    return problems
