from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


BLUEPRINT_SCHEMA_VERSION = "project_blueprint_v1"


class ProjectBlueprintGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)
    revision_request_id: UUID | None = None


class BlueprintTaskOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_order: list[str] = Field(max_length=2_000)


class BlueprintValidationFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=100)
    severity: Literal["critical", "high", "medium", "low"]
    message: str = Field(min_length=1, max_length=2_000)
    evidence: dict[str, Any] = Field(default_factory=dict)


class BlueprintPlanOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    plan_version: int
    status: Literal["validated", "stale", "invalid", "draft", "consumed", "archived"]
    eligible: bool
    reason: str
    created_at: datetime


class BlueprintVersionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    source_submission_id: UUID
    source_submission_version_id: UUID
    source_analysis_run_id: UUID
    source_evidence_manifest_id: UUID
    source_plan_id: UUID
    source_plan_version: int
    source_baseline_id: UUID | None = None
    source_baseline_version: int | None = Field(default=None, ge=1)
    blueprint_version: int
    schema_version: Literal["project_blueprint_v1"]
    lifecycle_status: Literal["pending", "valid", "invalid", "stale"]
    generation_status: Literal["pending", "generated", "failed"]
    validation_status: Literal["pending", "valid", "invalid"]
    content_hash: str | None
    error_code: str | None
    created_at: datetime
    generated_at: datetime | None


class BlueprintReviewVersion(BlueprintVersionSummary):
    review_status: Literal[
        "pending",
        "generated",
        "valid_ready_for_review",
        "revision_requested",
        "superseded",
        "stale",
        "invalid",
        "approved",
        "published",
    ]
    approval_id: UUID | None = None
    approved_at: datetime | None = None
    published_at: datetime | None = None
    revision_requested_at: datetime | None = None


class BlueprintRevisionChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sections: list[Literal[
        "project_overview",
        "objectives",
        "scope",
        "requirements",
        "modules",
        "tasks",
        "dependencies",
        "deliverables",
        "acceptance_criteria",
        "assumptions",
        "constraints",
    ]] = Field(min_length=1, max_length=11)
    task_ids: list[UUID] = Field(default_factory=list, max_length=200)
    details: str = Field(min_length=1, max_length=5000)


class BlueprintRevisionRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_changes: BlueprintRevisionChanges
    comments: str | None = Field(default=None, max_length=5000)
    proposed_requirement_change: bool = False
    idempotency_key: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def require_phase4_for_requirement_changes(self) -> "BlueprintRevisionRequestCreate":
        if (
            {"scope", "requirements", "objectives"}
            & set(self.requested_changes.sections)
            and not self.proposed_requirement_change
        ):
            raise ValueError(
                "Changes to scope, requirements, or objectives must be recorded "
                "as proposed requirement changes and confirmed through Phase 4"
            )
        return self


class BlueprintRevisionRequestRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    blueprint_id: UUID
    client_id: UUID
    requested_changes: BlueprintRevisionChanges
    comments: str | None
    proposed_requirement_change: bool
    request_status: Literal["submitted", "proposed_requirement_change"]
    created_at: datetime
    generated_blueprint_id: UUID | None = None


class BlueprintApprovalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    blueprint_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    approved_by: UUID
    approved_at: datetime


class BlueprintPublicationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    blueprint_id: UUID
    approval_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    published_by: UUID
    published_at: datetime


class BlueprintApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class BlueprintPublicationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class BlueprintRevisionGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: UUID


class BlueprintVersionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    source_submission_id: UUID
    source_submission_version_id: UUID
    source_analysis_run_id: UUID
    source_evidence_manifest_id: UUID
    source_plan_id: UUID
    source_plan_version: int
    source_evidence_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_submission_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_plan_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    blueprint_version: int = Field(ge=1)
    schema_version: Literal["project_blueprint_v1"]
    prompt_version: str
    generation_provider: str | None
    generation_model: str | None
    created_by: UUID
    lifecycle_status: Literal["pending", "valid", "invalid", "stale"]
    generation_status: Literal["pending", "generated", "failed"]
    validation_status: Literal["pending", "valid", "invalid"]
    content: dict[str, Any]
    content_hash: str | None
    validation_findings: list[BlueprintValidationFinding]
    error_code: str | None
    created_at: datetime
    generated_at: datetime | None


class BlueprintRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    category: str
    provenance: Literal[
        "client_stated", "document_extracted", "ai_inferred", "client_clarification"
    ]
    extraction_status: Literal["extracted", "needs_analysis"]
    source_references: list[str]
    eligible: bool
    eligibility_reason: str
    coverage_status: Literal["covered", "uncovered", "excluded"]
    module_ids: list[UUID]
    task_ids: list[UUID]


class BlueprintModule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str
    description: str
    objective: str
    requirement_ids: list[str]
    expected_outputs: list[str]
    position: int


class BlueprintTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    module_id: UUID | None
    title: str
    description: str
    objective: str
    task_type: Literal["functional", "technical", "supporting"]
    requirement_ids: list[str]
    required_skills: list[str]
    technologies: list[str]
    tools: list[str]
    expected_output: str
    complexity: Literal["low", "medium", "high"]
    status: Literal["planned", "blocked", "ready"]
    supporting_justification: str | None
    position: int


class BlueprintDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_task_id: UUID
    prerequisite_task_id: UUID
    dependency_type: Literal["finish_to_start", "start_to_start"]


class BlueprintDeliverable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    description: str
    format_type: str | None
    requirement_ids: list[str]
    task_ids: list[UUID]


class BlueprintAcceptanceCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    description: str
    task_id: UUID | None
    deliverable_id: UUID | None
    requirement_ids: list[str] = Field(default_factory=list)
    validation_metadata: dict[str, Any]


class BlueprintSourceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    description: str
    category: str
    source_reference: str
    evidence_text: str
    provenance: Literal["client_stated", "document_extracted", "ai_inferred"]
    extraction_status: Literal["extracted", "needs_analysis"]


class BlueprintProjectIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str


class BlueprintSourceIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: UUID
    submission_version_id: UUID
    submission_version: int
    analysis_run_id: UUID
    evidence_manifest_id: UUID
    evidence_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    plan_id: UUID
    plan_version: int
    plan_schema_version: Literal["project_plan_v1"]
    submission_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class BlueprintOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    business_problem: BlueprintSourceItem | None
    background: BlueprintSourceItem | None
    challenges: list[BlueprintSourceItem]
    intended_outcome: BlueprintSourceItem | None
    objectives: list[BlueprintSourceItem]
    expected_outcomes: list[BlueprintSourceItem]
    success_criteria: list[BlueprintSourceItem]
    stakeholders_and_users: list[BlueprintSourceItem]
    original_submission: dict[str, Any]
    missing_information: list[str]


class BlueprintScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    included_requirement_ids: list[str]
    excluded_requirements: list[BlueprintRequirement]
    explicit_exclusions: list[str]
    exclusions_missing: bool


class BlueprintSkillTechnology(BaseModel):
    model_config = ConfigDict(extra="forbid")

    required_skills: list[str]
    technologies: list[str]
    tools: list[str]


class BlueprintClientResource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = None
    file_name: str | None = None
    file_type: str | None = None
    file_size: int | None = None
    created_at: str | None = None


class BlueprintResources(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_provided: list[BlueprintClientResource]
    optional_datasets: list[dict[str, Any]]
    optional_datasets_missing: bool


class BlueprintConstraintsAndAssumptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    constraints: list[BlueprintSourceItem]
    assumptions: list[str]
    assumptions_missing: bool


class BlueprintTraceability(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission: dict[str, Any]
    analysis_run_id: UUID
    evidence_manifest_id: UUID
    plan: dict[str, Any]
    requirements: list[dict[str, Any]]
    modules: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
    deliverables: list[dict[str, Any]]
    acceptance_criteria: list[dict[str, Any]]


class BlueprintUnresolvedItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    source: Literal["analysis", "plan", "extraction"]
    category: str
    severity: str
    description: str
    related_requirement_ids: list[str] = Field(default_factory=list)
    related_module_ids: list[UUID] = Field(default_factory=list)
    related_task_ids: list[UUID] = Field(default_factory=list)
    resolved: bool = False


class ProjectBlueprintContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["project_blueprint_v1"]
    project: BlueprintProjectIdentity
    source: BlueprintSourceIdentity
    overview: BlueprintOverview
    scope: BlueprintScope
    functional_requirements: list[BlueprintRequirement]
    non_functional_requirements: list[BlueprintRequirement]
    modules: list[BlueprintModule]
    tasks: list[BlueprintTask]
    task_execution_order: list[str]
    dependencies: list[BlueprintDependency]
    skills_and_technologies: BlueprintSkillTechnology
    resources: BlueprintResources
    deliverables: list[BlueprintDeliverable]
    acceptance_criteria: list[BlueprintAcceptanceCriterion]
    constraints_and_assumptions: BlueprintConstraintsAndAssumptions
    risks_and_unresolved_items: list[BlueprintUnresolvedItem]
    evaluation_criteria: list[BlueprintAcceptanceCriterion]
    traceability: BlueprintTraceability


def project_blueprint_output_json_schema() -> dict[str, Any]:
    schema = ProjectBlueprintContent.model_json_schema(mode="serialization")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = (
        "https://skillup.example/schemas/project_blueprint_v1.schema.json"
    )
    return schema
