from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field, HttpUrl


MeasureStatus = Literal["draft", "published", "archived"]
ScopeType = Literal["federal", "regional"]


class OfficialSource(BaseModel):
    title: str = Field(..., min_length=2)
    url: str = Field(..., min_length=8)


class MeasureRules(BaseModel):
    age_min: Optional[int] = None
    age_max: Optional[int] = None
    statuses: Optional[list[str]] = None
    study_status: Optional[list[str]] = None
    employment_status: Optional[list[str]] = None
    housing_status: Optional[list[str]] = None


class Measure(BaseModel):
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
    version: int = 1


class MeasureUpdate(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    scope: Optional[ScopeType] = None
    regions: Optional[list[str]] = None
    requires_registration_region: Optional[bool] = None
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


class SurveyInput(BaseModel):
    region: Optional[str] = None
    registration_region: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=120)
    status: Optional[str] = None
    study_status: Optional[str] = None
    employment_status: Optional[str] = None
    housing_status: Optional[str] = None


class EvaluatedMeasure(BaseModel):
    measure: Measure
    match_level: Literal["matched", "needs_clarification"]
    reasons: list[str]
    missing_or_clarify: list[str]
    registration_note: Optional[str] = None


class AuditTrace(BaseModel):
    total_in_db: int
    active_evaluated: int
    filtered_draft: int
    filtered_archived: int
    filtered_expired: int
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
    ]
    card_id: Optional[str] = None


class ErrorReportInput(BaseModel):
    card_id: str
    reason: Literal["outdated_info", "broken_link", "unclear_text", "wrong_match", "other"]
    comment: Optional[str] = Field(default="", max_length=400)
