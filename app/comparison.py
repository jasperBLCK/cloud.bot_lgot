from app.models import EvaluationResponse, SimulationInput, SurveyInput


def _outcomes(result: EvaluationResponse) -> dict:
    outcomes = {}
    for item in [*result.matched, *result.needs_clarification]:
        outcomes[item.measure.id] = {
            "title": item.measure.title, "level": item.match_level,
            "clarify": item.missing_or_clarify, "where": item.measure.where_to_apply,
        }
    for excluded in result.excluded:
        outcomes[excluded.id] = {"title": excluded.title, "level": "excluded", "reason": excluded.reason}
    return outcomes


def compare(body: SimulationInput, before: EvaluationResponse, after: EvaluationResponse) -> dict:
    old, new = _outcomes(before), _outcomes(after)
    changes = []
    for key, current in new.items():
        previous = old[key]
        if previous == current or previous["level"] == current["level"] == "excluded":
            continue
        changes.append({"measure_id": key, "before": previous, "after": current})
    return {
        "changed_fields": [k for k in SurveyInput.model_fields if getattr(body.before, k) != getattr(body.after, k)],
        "changes": changes,
        "before": {"matched": len(before.matched), "clarify": len(before.needs_clarification)},
        "after": {"matched": len(after.matched), "clarify": len(after.needs_clarification)},
        "contradictions": after.contradictions, "region_notice": after.region_notice,
        "fallback_guidance": after.fallback_guidance, "coverage_notice": after.coverage_notice,
        "ruleset_version": after.audit.ruleset_version, "evaluation_date": after.audit.evaluation_date,
        "notice": "Сравнение по одной версии правил на сегодня. Изменение подбора не означает приобретение или потерю права.",
        "disclaimer": after.disclaimer,
    }
