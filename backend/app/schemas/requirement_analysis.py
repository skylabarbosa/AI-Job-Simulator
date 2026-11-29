from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


FindingCategory = Literal[
    "missing_information",
    "ambiguity",
    "conflict",
    "incomplete_acceptance_criteria",
    "unclear_dependency",
]
Severity = Literal["critical", "high", "medium", "low"]
EvidenceProvenance = Literal[
    "client_stated",
    "document_extracted",
    "ai_inferred",
    "client_clarification",
]


class ClarificationResponseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    response_text: str = Field(min_length=1, max_length=12_000)


class SupportingEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_reference: str = Field(min_length=1, max_length=300)
    quote: str = Field(min_length=1, max_length=2_000)
    provenance: EvidenceProvenance
    requirement_id: str | None = None


class SuggestedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=500)
    why_needed: str = Field(min_length=5, max_length=1_000)
    suggested_answer_options: list[str] = Field(default_factory=list, max_length=8)
    allows_free_text: Literal[True] = True


class AnalysisFinding(BaseModel):
    id: UUID
    finding_index: int
    category: FindingCategory
    description: str
    related_requirement_ids: list[str]
    supporting_evidence: list[SupportingEvidence]
    why_clarification_is_necessary: str
    severity: Severity
    provenance: Literal["ai_inferred"] = "ai_inferred"
    clarification_required: bool
    analysis_status: Literal[
        "open", "clarification_pending", "answered", "resolved"
    ]
    suggested_question: str | None = None
    question: "ClarificationQuestion | None" = None


class ClarificationQuestion(BaseModel):
    id: UUID
    analysis_run_id: UUID
    finding_id: UUID
    question: str
    why_needed: str
    related_requirement_ids: list[str]
    suggested_answer_options: list[str]
    allows_free_text: Literal[True] = True
    priority: Severity
    status: Literal["awaiting_answer", "answered"]
    created_at: datetime


class ClarificationResponse(BaseModel):
    id: UUID
    question_id: UUID
    finding_id: UUID
    analysis_run_id: UUID
    answered_by: UUID
    request_id: UUID
    response_text: str
    created_at: datetime


class AnalysisFindingResult(AnalysisFinding):
    responses: list[ClarificationResponse] = Field(default_factory=list)


class EvidenceManifest(BaseModel):
    id: UUID
    analysis_run_id: UUID
    response_ids: list[UUID]
    responses: list[dict] = Field(default_factory=list)
    evidence_hash: str
    created_at: datetime


class RequirementAnalysisRun(BaseModel):
    id: UUID
    extraction_run_id: UUID
    submission_id: UUID
    submission_version_id: UUID
    project_id: UUID
    requested_by: UUID
    analysis_mode: Literal["initial", "reanalysis"]
    evidence_hash: str
    evidence_manifest: EvidenceManifest | None = None
    analysis_status: Literal["processing", "completed", "failed"]
    findings: list[AnalysisFindingResult] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    prompt_version: str
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    created_at: datetime
    source_baseline_id: UUID | None = None
    source_baseline_version: int | None = Field(default=None, ge=1)


class _RawQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=500)
    why_needed: str = Field(min_length=5, max_length=1_000)
    suggested_answer_options: list[str] = Field(default_factory=list, max_length=8)


class _RawFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: FindingCategory
    description: str = Field(min_length=5, max_length=2_000)
    related_requirement_ids: list[str] = Field(default_factory=list, max_length=30)
    supporting_evidence: list[SupportingEvidence] = Field(min_length=1, max_length=10)
    why_clarification_is_necessary: str = Field(min_length=5, max_length=1_000)
    severity: Severity
    clarification_required: bool
    question: _RawQuestion | None = None


class _RawAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[_RawFinding] = Field(default_factory=list, max_length=100)


AnalysisFinding.model_rebuild()
