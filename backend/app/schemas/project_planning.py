from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


PLANNER_SCHEMA_VERSION = "project_plan_v1"
DEPENDENCY_TYPES = Literal["finish_to_start", "start_to_start"]


class ProjectPlanGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)


class ProjectPlanGenerationRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    project_id: UUID
    source_analysis_run_id: UUID
    submission_id: UUID
    submission_version_id: UUID
    evidence_manifest_id: UUID
    source_baseline_id: UUID | None = None
    source_baseline_version: int | None = Field(default=None, ge=1)
    prompt_version: str
    planner_schema_version: Literal["project_plan_v1"]
    status: Literal["processing", "completed", "failed"]
    plan_id: UUID | None
    plan_status: Literal[
        "draft", "validated", "invalid", "consumed", "archived", "stale"
    ] | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime


class ProjectPlanCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    idempotency_key: str = Field(min_length=1, max_length=200)
    plan_version: int = Field(default=1, ge=1)
    planner_schema_version: Literal["project_plan_v1"] = PLANNER_SCHEMA_VERSION
    modules: list["ProjectPlanModule"] = Field(default_factory=list, max_length=500)
    tasks: list["ProjectPlanTask"] = Field(default_factory=list, max_length=2_000)
    dependencies: list["ProjectPlanDependency"] = Field(default_factory=list, max_length=5_000)
    deliverables: list["ProjectPlanDeliverable"] = Field(default_factory=list, max_length=1_000)
    acceptance_criteria: list["ProjectPlanAcceptanceCriterion"] = Field(default_factory=list, max_length=5_000)


class ProjectPlanModule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_key: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=2_000)
    objective: str = Field(min_length=1, max_length=1_000)
    requirement_ids: list[str] = Field(default_factory=list, max_length=100)
    expected_outputs: list[str] = Field(default_factory=list, max_length=100)
    position: int = Field(default=0, ge=0)


class ProjectPlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_key: str = Field(min_length=1, max_length=100)
    module_temporary_key: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(min_length=1, max_length=2_000)
    objective: str = Field(min_length=1, max_length=1_000)
    task_type: Literal["functional", "technical", "supporting"]
    requirement_ids: list[str] = Field(default_factory=list, max_length=100)
    required_skills: list[str] = Field(default_factory=list, max_length=100)
    technologies: list[str] = Field(default_factory=list, max_length=100)
    tools: list[str] = Field(default_factory=list, max_length=100)
    expected_output: str = Field(min_length=1, max_length=2_000)
    complexity: Literal["low", "medium", "high"] = "medium"
    initial_status: Literal["planned", "blocked", "ready"] = "planned"
    supporting_justification: str | None = Field(default=None, max_length=1_000)
    position: int = Field(default=0, ge=0)


class ProjectPlanDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_temporary_key: str = Field(min_length=1, max_length=100)
    prerequisite_temporary_key: str = Field(min_length=1, max_length=100)
    dependency_type: DEPENDENCY_TYPES = "finish_to_start"


class ProjectPlanDeliverable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_key: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2_000)
    format_type: str | None = Field(default=None, max_length=200)
    task_temporary_keys: list[str] = Field(default_factory=list, max_length=500)
    requirement_ids: list[str] = Field(default_factory=list, max_length=100)


class ProjectPlanAcceptanceCriterion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temporary_key: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=2_000)
    task_temporary_key: str | None = Field(default=None, max_length=100)
    deliverable_temporary_key: str | None = Field(default=None, max_length=100)
    requirement_ids: list[str] = Field(default_factory=list, max_length=100)
    validation_metadata: dict = Field(default_factory=dict)


class ProjectPlanFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    category: str = Field(min_length=1)
    severity: Literal["critical", "high", "medium", "low"]
    description: str = Field(min_length=1)
    related_requirement_ids: list[str]
    related_module_ids: list[UUID]
    related_task_ids: list[UUID]
    blocks_phase6: bool
    created_at: datetime


class ProjectPlanSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    analysis_run_id: UUID
    evidence_manifest_id: UUID
    evidence_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    submission_id: UUID
    submission_version_id: UUID
    submission_version: int = Field(ge=1)
    submission_content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    baseline_id: UUID | None = None
    baseline_version: int | None = Field(default=None, ge=1)


class ProjectPlanModuleOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    requirement_ids: list[str]
    expected_outputs: list[str]
    position: int = Field(ge=0)


class ProjectPlanTaskOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    module_id: UUID | None
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    task_type: Literal["functional", "technical", "supporting"]
    requirement_ids: list[str]
    required_skills: list[str]
    technologies: list[str]
    tools: list[str]
    expected_output: str = Field(min_length=1)
    complexity: Literal["low", "medium", "high"]
    status: Literal["planned", "blocked", "ready"]
    supporting_justification: str | None
    position: int = Field(ge=0)


class ProjectPlanDependencyOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_task_id: UUID
    prerequisite_task_id: UUID
    dependency_type: DEPENDENCY_TYPES


class ProjectPlanDeliverableOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    description: str = Field(min_length=1)
    format_type: str | None
    requirement_ids: list[str]
    task_ids: list[UUID]


class ProjectPlanAcceptanceCriterionOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    description: str = Field(min_length=1)
    task_id: UUID | None
    deliverable_id: UUID | None
    requirement_ids: list[str] = Field(default_factory=list)
    validation_metadata: dict[str, Any] = Field(
        json_schema_extra={"additionalProperties": True}
    )


class ProjectPlanRequirementOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    category: str = Field(min_length=1)
    provenance: Literal[
        "client_stated", "document_extracted", "ai_inferred", "client_clarification"
    ]
    extraction_status: Literal["extracted", "needs_analysis"]
    source_references: list[str] = Field(min_length=1)
    eligible: bool
    eligibility_reason: str
    coverage_status: Literal["covered", "uncovered", "excluded"]
    module_ids: list[UUID]
    task_ids: list[UUID]


class ProjectPlanValidationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    valid: bool
    topological_levels: dict[str, list[str]]
    eligible_requirement_count: int = Field(ge=0)
    covered_requirement_count: int = Field(ge=0)
    uncovered_requirement_count: int = Field(ge=0)
    supporting_task_limit: float = Field(ge=0, le=1)


class ProjectPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["project_plan_v1"]
    id: UUID
    project_id: UUID
    source: ProjectPlanSource
    plan_version: int = Field(ge=1)
    status: Literal[
        "draft", "validated", "invalid", "consumed", "archived", "stale"
    ]
    validation_summary: ProjectPlanValidationSummary
    blocking_findings_count: int = Field(ge=0)
    warning_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime
    modules: list[ProjectPlanModuleOutput]
    tasks: list[ProjectPlanTaskOutput]
    dependencies: list[ProjectPlanDependencyOutput]
    deliverables: list[ProjectPlanDeliverableOutput]
    acceptance_criteria: list[ProjectPlanAcceptanceCriterionOutput]
    requirements: list[ProjectPlanRequirementOutput]
    findings: list[ProjectPlanFinding]

    @model_validator(mode="after")
    def validate_references(self) -> "ProjectPlan":
        module_ids = {item.id for item in self.modules}
        task_ids = {item.id for item in self.tasks}
        deliverable_ids = {item.id for item in self.deliverables}
        requirement_ids = {item.requirement_id for item in self.requirements}
        if (
            len(module_ids) != len(self.modules)
            or len(task_ids) != len(self.tasks)
            or len(deliverable_ids) != len(self.deliverables)
            or len(requirement_ids) != len(self.requirements)
        ):
            raise ValueError("Plan item identifiers must be unique")

        for task in self.tasks:
            if task.module_id is not None and task.module_id not in module_ids:
                raise ValueError("A task references a missing module")
            if not set(task.requirement_ids) <= requirement_ids:
                raise ValueError("A task references a missing requirement")
        for module in self.modules:
            if not set(module.requirement_ids) <= requirement_ids:
                raise ValueError("A module references a missing requirement")
        for dependency in self.dependencies:
            if (
                dependency.source_task_id not in task_ids
                or dependency.prerequisite_task_id not in task_ids
            ):
                raise ValueError("A dependency references a missing task")
            if dependency.source_task_id == dependency.prerequisite_task_id:
                raise ValueError("A task cannot depend on itself")
        for deliverable in self.deliverables:
            if not set(deliverable.task_ids) <= task_ids:
                raise ValueError("A deliverable references a missing task")
            if not set(deliverable.requirement_ids) <= requirement_ids:
                raise ValueError("A deliverable references a missing requirement")
        for criterion in self.acceptance_criteria:
            if criterion.task_id is not None and criterion.task_id not in task_ids:
                raise ValueError("An acceptance criterion references a missing task")
            if (
                criterion.deliverable_id is not None
                and criterion.deliverable_id not in deliverable_ids
            ):
                raise ValueError("An acceptance criterion references a missing deliverable")
            if criterion.task_id is None and criterion.deliverable_id is None:
                raise ValueError("An acceptance criterion must reference a task or deliverable")
        for requirement in self.requirements:
            if (
                not set(requirement.module_ids) <= module_ids
                or not set(requirement.task_ids) <= task_ids
            ):
                raise ValueError("Requirement coverage references a missing plan item")
        for finding in self.findings:
            if (
                not set(finding.related_requirement_ids) <= requirement_ids
                or not set(finding.related_module_ids) <= module_ids
                or not set(finding.related_task_ids) <= task_ids
            ):
                raise ValueError("A validation finding references a missing plan item")
        summary_task_ids = {
            task_id
            for level_task_ids in self.validation_summary.topological_levels.values()
            for task_id in level_task_ids
        }
        if not summary_task_ids <= {str(item.id) for item in self.tasks}:
            raise ValueError("Validation summary references a missing task")
        return self


class ProjectPlanFreshness(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: UUID
    eligible: bool
    reason: Literal[
        "current",
        "status_not_validated",
        "analysis_superseded",
        "evidence_changed",
        "submission_changed",
    ]


def project_plan_output_json_schema() -> dict[str, Any]:
    schema = ProjectPlan.model_json_schema(mode="serialization")
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = (
        "https://skillup.example/schemas/project_plan_v1.schema.json"
    )
    return schema


ProjectPlanCreateRequest.model_rebuild()
