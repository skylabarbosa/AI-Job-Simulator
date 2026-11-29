from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


DatasetSuitabilityStatus = Literal[
    "Supported",
    "Partially supported",
    "Unsupported",
    "Requires clarification",
    "Cannot be verified",
]

DatasetFeasibilityOutcome = Literal[
    "Feasible",
    "Feasible with limitations",
    "Additional data required",
    "Not currently feasible",
    "Assessment incomplete",
]


class DatasetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    file_name: str
    storage_path: str
    file_type: str
    file_size: int | None = None
    row_count: int | None = None
    column_count: int | None = None
    schema_metadata: dict[str, Any]
    status: str
    uploaded_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class DatasetDownloadResponse(BaseModel):
    url: str


class DatasetPreviewResponse(BaseModel):
    dataset_id: UUID
    file_name: str
    columns: list[str]
    rows: list[dict[str, str]]
    row_limit: int
    total_rows: int | None = None


class RequirementDatasetMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(min_length=1, max_length=200)
    requirement_description: str = Field(min_length=5, max_length=2_000)
    required_information: list[str] = Field(default_factory=list, max_length=100)
    available_columns: list[str] = Field(default_factory=list, max_length=500)
    supporting_evidence: list[str] = Field(default_factory=list, max_length=100)
    missing_information: list[str] = Field(default_factory=list, max_length=100)
    data_quality_concerns: list[str] = Field(default_factory=list, max_length=100)
    suitability_status: DatasetSuitabilityStatus
    explanation: str = Field(min_length=5, max_length=2_000)


class DatasetFeasibilityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_version: Literal["dataset_feasibility_v1"] = "dataset_feasibility_v1"
    project_id: UUID
    analysis_run_id: UUID | None = None
    extraction_run_id: UUID | None = None
    dataset_suitability: DatasetFeasibilityOutcome
    requirement_coverage: dict[str, int]
    data_quality_limitations: list[str] = Field(default_factory=list, max_length=200)
    missing_information: list[str] = Field(default_factory=list, max_length=200)
    potential_analytical_limitations: list[str] = Field(default_factory=list, max_length=200)
    recommendations: list[str] = Field(default_factory=list, max_length=200)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=200)
    mapping: list[RequirementDatasetMapping] = Field(default_factory=list, max_length=500)
    assessed_at: datetime
