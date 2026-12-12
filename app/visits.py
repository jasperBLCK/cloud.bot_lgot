from hashlib import sha256

from app.models import DocumentUse, EvaluationResponse, ReadinessInput, SelectedPlan


def prepare_visits(result: EvaluationResponse) -> SelectedPlan:
    plan = result.action_plan
    items = [*result.matched, *result.needs_clarification]
    documents: dict[str, DocumentUse] = {}
    for item in items:
        for name in item.measure.documents:
            key = sha256(name.encode("utf-8")).hexdigest()[:24]
            doc = documents.setdefault(name, DocumentUse(name=name, key=key))
            if item.measure.id not in doc.measure_ids:
                doc.measure_ids.append(item.measure.id)
            if item.match_level == "matched":
                doc.confirm_first = False

    urgency = {"now": 0, "soon": 1, "later": 2}
    deadlines = {d.measure_id: d for d in plan.deadlines}

    def order(step):
        dates = [deadlines[i.measure_id] for i in step.items if i.measure_id in deadlines]
        rank = min(((urgency[d.urgency], d.months_max) for d in dates), default=(3, 0))
        return (*rank, step.needs_clarification)

    plan.steps.sort(key=order)
    # В памятке нет ответов, причин совпадения, региона регистрации или возраста.
    lines = [f"План обращения на {result.audit.evaluation_date}", result.disclaimer]
    for n, step in enumerate(plan.steps, 1):
        lines.extend(["", f"{n}. {step.where}", step.visit_script])
        for item in step.items:
            label = "Сначала уточнить" if item.match_level == "needs_clarification" else "Проверить при обращении"
            lines.append(f"{label}: {item.title}")
            lines.extend(f"- {action}" for action in item.actions)
            if item.deadline_note:
                lines.append(f"Сроки: {item.deadline_note}")
        for name in step.documents:
            label = "Уточнить, нужен ли документ" if name in step.documents_to_confirm else "Подготовить"
            lines.append(f"{label}: {name}")
    return SelectedPlan(disclaimer=result.disclaimer, date=result.audit.evaluation_date, action_plan=plan,
                        first_visit=plan.steps[0].where if plan.steps else None,
                        documents=list(documents.values()), memo="\n".join(lines))


def readiness(plan: SelectedPlan, request: ReadinessInput) -> dict:
    if request.states.keys() - {doc.key for doc in plan.documents}:
        raise ValueError("Список изменился. Получите план заново.")
    groups = {"ready": [], "prepare": [], "clarify": []}
    for doc in plan.documents:
        state = request.states.get(doc.key, "missing")
        if state == "ready":
            groups["ready"].append(doc)
        elif doc.confirm_first or state == "unsure":
            groups["clarify"].append(doc)
        else:
            groups["prepare"].append(doc)
    return {
        **groups, "total": len(plan.documents), "ready_count": len(groups["ready"]),
        "notice": "Это отметки по списку, а не проверка документов или прогноз назначения. Перечень уточните при обращении.",
    }
