from __future__ import annotations

from typing import Literal, Optional
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator


MeasureStatus = Literal["draft", "published", "archived"]
ScopeType = Literal["federal", "regional"]


class OfficialSource(BaseModel):
    title: str = Field(..., min_length=2)
    url: str = Field(..., min_length=8)


class LegalRef(BaseModel):
    """Привязка карточки к статье закона и редакции, по которой её сверяли."""

    act_id: str
    article: str
    # Пункт (часть) статьи, на который опирается карточка: из него берётся цитата.
    clause: Optional[str] = Field(default=None, pattern=r"^\d+(\.\d+)*$")
    checked_edition: Optional[str] = None
    checked_fingerprint: Optional[str] = None


class LegalCitation(BaseModel):
    """Ссылка на норму в том виде, в каком её видит пользователь. Собирается сервером из привязки
    и сохранённого официального текста; свободный текст редактора сюда не попадает."""

    act_id: str
    act_title: str
    url: str
    # verified — статья найдена в официальном тексте, отпечаток совпал с проверенным;
    # act_only — известен только акт, текст нормы автоматически не сверяется.
    status: Literal["verified", "act_only"]
    article: Optional[str] = None
    clause: Optional[str] = None
    heading: Optional[str] = None
    edition: Optional[str] = None
    quote: Optional[str] = None
    quote_truncated: bool = False
    text_fetched_at: Optional[str] = None
    note: Optional[str] = None


LegalState = Literal["ok", "changed", "missing"]
Verification = Literal["source_checked", "needs_expert"]


CheckKey = Literal["graduating", "continuing_budget", "housing_list", "income_confirmed", "previously_unemployed"]
CheckAnswer = Literal["yes", "no", "unknown", "skip"]

# Старые учебные записи в JSON не содержат checks. Явный {} оставляем без изменений.
DEMO_CHECKS = {
    "fed-graduation-allowance": {"graduating": "yes", "continuing_budget": "no"},
    "fed-housing-payment": {"housing_list": "yes", "income_confirmed": "yes"},
    "fed-unemployment-benefit": {"previously_unemployed": "no"},
}


class MeasureRules(BaseModel):
    age_min: Optional[int] = None
    age_max: Optional[int] = None
    # Право возникает до age_max, но может сохраняться позже (например, до конца учёбы).
    retained_after_age_max: bool = False
    statuses: Optional[list[str]] = None
    study_status: Optional[list[str]] = None
    employment_status: Optional[list[str]] = None
    housing_status: Optional[list[str]] = None
    checks: dict[CheckKey, Literal["yes", "no"]] = Field(default_factory=dict)


class _Instruction(BaseModel):
    """Памятка ведомства дополняет правовой источник, который сервис собирает по привязкам."""

    instruction_url: Optional[str] = Field(default=None, max_length=2048)

    @field_validator("instruction_url")
    @classmethod
    def official_instruction(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        url = urlsplit(value)
        allowed = ("gov.ru", "gosuslugi.ru", "trudvsem.ru", "admin-smolensk.ru")
        host = url.hostname or ""
        if (
            url.scheme != "https"
            or url.netloc.lower() != host
            or any(ord(char) <= 32 or char == "\\" for char in value)
            or not any(host == domain or host.endswith("." + domain) for domain in allowed)
        ):
            raise ValueError("Укажите защищённую ссылку на инструкцию официального ведомства.")
        return value


class Measure(_Instruction):
    @model_validator(mode="before")
    @classmethod
    def legacy_demo_checks(cls, data):
        if isinstance(data, dict) and data.get("is_demo") is True and isinstance(data.get("rules"), dict):
            key = data.get("id")
            if isinstance(key, str) and key in DEMO_CHECKS and "checks" not in data["rules"]:
                return {**data, "rules": {**data["rules"], "checks": DEMO_CHECKS[key]}}
        return data

    id: str = Field(..., min_length=2)
    title: str = Field(..., min_length=3)
    category: str
    scope: ScopeType
    regions: list[str]
    requires_registration_region: bool = False
    target_groups: list[str] = Field(default_factory=list)
    rules: MeasureRules
    exceptions: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    short_description: str
    amount_or_calc: str
    documents: list[str] = Field(default_factory=list)
    how_to_apply: list[str] = Field(default_factory=list)
    deadlines: Optional[str] = None
    official_source: OfficialSource
    data_collected_at: str
    verified_at: Optional[str] = None
    next_review_at: Optional[str] = None
    editor: str
    status: MeasureStatus = "draft"
    is_demo: bool = True
    pilot_approved: bool = False
    version: int = 1
    where_to_apply: Optional[str] = None
    priority: int = Field(default=50, ge=0, le=100)
    verification: Verification = "needs_expert"
    legal_refs: list[LegalRef] = Field(default_factory=list)
    legal_state: LegalState = "ok"
    legal_note: Optional[str] = None


class MeasureUpdate(_Instruction):
    title: Optional[str] = None
    category: Optional[str] = None
    scope: Optional[ScopeType] = None
    regions: Optional[list[str]] = None
    requires_registration_region: Optional[bool] = None
    target_groups: Optional[list[str]] = None
    rules: Optional[MeasureRules] = None
    exceptions: Optional[list[str]] = None
    clarifying_questions: Optional[list[str]] = None
    short_description: Optional[str] = None
    amount_or_calc: Optional[str] = None
    documents: Optional[list[str]] = None
    how_to_apply: Optional[list[str]] = None
    deadlines: Optional[str] = None
    official_source: Optional[OfficialSource] = None
    data_collected_at: Optional[str] = None
    verified_at: Optional[str] = None
    next_review_at: Optional[str] = None
    editor: Optional[str] = None
    status: Optional[MeasureStatus] = None
    where_to_apply: Optional[str] = None
    priority: Optional[int] = Field(default=None, ge=0, le=100)
    verification: Optional[Verification] = None
    legal_refs: Optional[list[LegalRef]] = None
    # Версия, которую редактор видел при открытии формы (защита от затирания чужих правок).
    expected_version: Optional[int] = None


class SurveyInput(BaseModel):
    region: Optional[str] = Field(default=None, max_length=80)
    registration_region: Optional[str] = Field(default=None, max_length=80)
    age: Optional[int] = Field(default=None, ge=0, le=120)
    age_response: Optional[Literal["skip", "unknown"]] = None
    status: Optional[str] = None
    study_status: Optional[str] = None
    employment_status: Optional[str] = None
    housing_status: Optional[str] = None
    graduating: Optional[CheckAnswer] = None
    continuing_budget: Optional[CheckAnswer] = None
    housing_list: Optional[CheckAnswer] = None
    income_confirmed: Optional[CheckAnswer] = None
    previously_unemployed: Optional[CheckAnswer] = None
    # Необязательно: только месяц рождения (без дня и года) — чтобы точнее посчитать срок до возрастной границы.
    birth_month: Optional[int] = Field(default=None, ge=1, le=12)


class EvaluatedMeasure(BaseModel):
    measure: Measure
    match_level: Literal["matched", "needs_clarification"]
    reasons: list[str]
    missing_or_clarify: list[str]
    registration_note: Optional[str] = None
    legal_basis: list[LegalCitation] = Field(default_factory=list)


class ExcludedMeasure(BaseModel):
    id: str
    title: str
    reason: str


class PlanStepItem(BaseModel):
    """Одна мера внутри визита: что по ней сделать и что сказано в карточке о сроках."""

    measure_id: str
    title: str
    match_level: Literal["matched", "needs_clarification"]
    actions: list[str] = Field(default_factory=list)
    clarify: list[str] = Field(default_factory=list)
    deadline_note: Optional[str] = None
    registration_note: Optional[str] = None


class PlanStep(BaseModel):
    where: str
    measures: list[str]
    documents: list[str]
    first_action: str
    needs_clarification: bool = False
    items: list[PlanStepItem] = Field(default_factory=list)
    visit_script: str = ""
    documents_to_confirm: list[str] = Field(default_factory=list)


class PlanDeadline(BaseModel):
    """Срок, который следует из возрастного правила карточки (age_min / age_max), а не из догадок."""

    measure_id: str
    title: str
    where: Optional[str] = None
    kind: Literal["age_limit", "age_start"]
    boundary_age: int
    urgency: Literal["now", "soon", "later"]
    months_min: int
    months_max: int
    exact: bool = False
    retained: bool = False
    needs_clarification: bool = False
    text: str


class FollowUp(BaseModel):
    field: str
    question: str
    measure_ids: list[str]
    resolves: int
    options: dict[str, str] = Field(default_factory=dict)


class ActionPlan(BaseModel):
    steps: list[PlanStep] = Field(default_factory=list)
    documents_checklist: list[str] = Field(default_factory=list)
    next_best_question: Optional[str] = None
    next_best_field: Optional[str] = None
    next_best_count: int = 0
    relevant_questions: list[str] = Field(default_factory=list)
    follow_ups: list[FollowUp] = Field(default_factory=list)
    deadlines: list[PlanDeadline] = Field(default_factory=list)


class PlanSelection(BaseModel):
    survey: SurveyInput
    # id -> версия из результата подбора
    selected: dict[str, int] = Field(min_length=1, max_length=30)


class DocumentUse(BaseModel):
    key: str
    name: str
    measure_ids: list[str] = Field(default_factory=list)
    confirm_first: bool = True


class ReadinessInput(PlanSelection):
    states: dict[str, Literal["ready", "missing", "unsure"]] = Field(default_factory=dict, max_length=300)


class SimulationInput(BaseModel, extra="forbid"):
    before: SurveyInput
    after: SurveyInput


class SelectedPlan(BaseModel):
    disclaimer: str
    date: str
    action_plan: ActionPlan
    first_visit: Optional[str]
    documents: list[DocumentUse]
    memo: str


class AuditTrace(BaseModel):
    total_in_db: int
    active_evaluated: int
    filtered_draft: int
    filtered_archived: int
    filtered_expired: int
    filtered_legal_hold: int = 0
    filtered_unconfirmed_legal: int = 0
    filtered_pilot: int = 0
    ruleset_version: str = ""
    supported_regions: list[str]
    evaluation_date: str


class EvaluationResponse(BaseModel):
    disclaimer: str
    supported_region: bool
    region_notice: Optional[str] = None
    contradictions: list[str] = Field(default_factory=list)
    age_pilot_notice: Optional[str] = None
    matched: list[EvaluatedMeasure] = Field(default_factory=list)
    needs_clarification: list[EvaluatedMeasure] = Field(default_factory=list)
    fallback_guidance: Optional[str] = None
    legal_hold_notice: Optional[str] = None
    legal_basis_notice: Optional[str] = None
    coverage_notice: Optional[str] = None
    excluded: list[ExcludedMeasure] = Field(default_factory=list)
    action_plan: ActionPlan = Field(default_factory=ActionPlan)
    audit: AuditTrace


class AnalyticsEventInput(BaseModel):
    event: Literal[
        "session_started",
        "survey_completed",
        "card_viewed",
        "instruction_clicked",
        "no_result",
        "unsupported_region",
        "error_reported",
        "plan_printed",
        "plan_saved",
        "plan_shared",
        "plan_step_done",
        "answer_changed",
    ]
    card_id: Optional[str] = Field(default=None, max_length=120)


class ErrorReportInput(BaseModel):
    # Старые клиенты могут передать comment. Pydantic игнорирует это и другие
    # дополнительные поля: свободный текст не нужен для обработки жалобы.
    card_id: str = Field(..., max_length=120)
    reason: Literal["outdated_info", "broken_link", "unclear_text", "wrong_match", "other"]
