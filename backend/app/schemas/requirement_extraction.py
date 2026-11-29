from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


SourceType = Literal["field", "attachment"]
Provenance = Literal["client_stated", "document_extracted", "ai_inferred"]
ExtractionStatus = Literal["extracted", "needs_analysis"]


class TraceableItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str
    description: str
    category: str
    source_type: SourceType
    source_reference: str
    evidence_text: str
    provenance: Provenance
    priority: str | None = None
    extraction_status: ExtractionStatus


class ExtractedRequirement(TraceableItem):
    requirement_id: str


class ExtractedDependency(TraceableItem):
    source_entity: str
    target_entity: str
    relationship: str


class BusinessProblemExtraction(BaseModel):
    main_problem: TraceableItem | None = None
    current_situation: TraceableItem | None = None
    challenges: list[TraceableItem] = Field(default_factory=list)
    intended_outcome: TraceableItem | None = None


class BusinessObjectivesExtraction(BaseModel):
    primary_objectives: list[TraceableItem] = Field(default_factory=list)
    secondary_objectives: list[TraceableItem] = Field(default_factory=list)
    expected_outcomes: list[TraceableItem] = Field(default_factory=list)
    success_criteria: list[TraceableItem] = Field(default_factory=list)


class RequirementExtractionOutput(BaseModel):
    schema_version: Literal["requirement_extraction_v1"] = "requirement_extraction_v1"
    business_problem: BusinessProblemExtraction
    business_objectives: BusinessObjectivesExtraction
    functional_requirements: list[ExtractedRequirement] = Field(default_factory=list)
    non_functional_requirements: list[ExtractedRequirement] = Field(default_factory=list)
    constraints: list[TraceableItem] = Field(default_factory=list)
    stakeholders: list[TraceableItem] = Field(default_factory=list)
    dependencies: list[ExtractedDependency] = Field(default_factory=list)
    ambiguous_statements: list[TraceableItem] = Field(default_factory=list)


class ExtractionRun(BaseModel):
    id: UUID
    submission_id: UUID
    submission_version_id: UUID
    project_id: UUID
    extraction_status: Literal["processing", "completed", "failed"]
    output: RequirementExtractionOutput | None = None
    warnings: list[str] = Field(default_factory=list)
    error_message: str | None = None
    provider: str | None = None
    model: str | None = None
    prompt_version: str
    processing_actor: str
    requested_by: UUID
    started_at: datetime
    completed_at: datetime | None = None
    created_at: datetime
    source_baseline_id: UUID | None = None
    source_baseline_version: int | None = Field(default=None, ge=1)


class ExtractionStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force_new: bool = False
