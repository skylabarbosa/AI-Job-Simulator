from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


TaskStatus = Literal["pending", "in_progress", "blocked", "completed"]


class ProjectManagerModule(BaseModel):
    module_id: UUID
    name: str
    description: str
    objective: str
    expected_outputs: list[str]


class ProjectManagerDependency(BaseModel):
    task_id: UUID
    title: str
    dependency_type: Literal["finish_to_start", "start_to_start"]
    completed: bool


class ProjectManagerTask(BaseModel):
    task_id: UUID
    title: str
    description: str
    objective: str
    module_name: str | None
    status: TaskStatus
    submission_count: int = 0
    evaluation_count: int = 0
    passed_evaluation_count: int = 0
    failed_evaluation_count: int = 0
    dependencies: list[ProjectManagerDependency]
    incomplete_dependencies: list[ProjectManagerDependency]
    deliverables: list[str]
    acceptance_criteria: list[str]
    required_skills: list[str] = Field(default_factory=list)
    complexity: Literal["low", "medium", "high"] | None = None
    source_status: Literal["planned", "blocked", "ready"] | None = None


class ProjectManagerSkillMatch(BaseModel):
    skill_name: str
    evidence_status: Literal["demonstrated", "recorded", "missing"]
    level: str | None = None
    score: float | None = None
    reason: str


class ProjectManagerAllocationRecommendation(BaseModel):
    task_id: UUID
    title: str
    status: TaskStatus
    learner_id: UUID
    learner_name: str | None = None
    match_score: float
    confidence: Literal["high", "medium", "low", "insufficient"]
    reasons: list[str]
    skill_matches: list[ProjectManagerSkillMatch]
    evidence_limitations: list[str]


class ProjectManagerMemberWorkload(BaseModel):
    learner_id: UUID
    learner_name: str | None = None
    assigned_tasks: int
    active_tasks: int
    completed_tasks: int
    blocked_tasks: int
    weighted_workload: float
    classification: Literal["overloaded", "balanced", "underutilised", "insufficient_data"]
    evidence_status: Literal["available", "limited", "unavailable"]
    reasons: list[str]


class ProjectManagerPriorityRecommendation(BaseModel):
    task_id: UUID
    title: str
    rank: int
    priority: Literal["immediate", "high", "normal", "blocked", "completed"]
    can_start_now: bool
    blocking_task_ids: list[UUID] = Field(default_factory=list)
    reasons: list[str]


class ProjectManagerCoordinationAlert(BaseModel):
    code: str
    severity: Literal["info", "warning", "risk"]
    title: str
    description: str
    task_ids: list[UUID] = Field(default_factory=list)
    recommended_actions: list[str]


class ProjectManagerTaskRisk(BaseModel):
    task_id: UUID
    title: str
    risk_type: Literal[
        "overdue",
        "approaching_deadline",
        "blocked_dependency",
        "downstream_impact",
        "workload",
        "repeated_delay",
        "unresolved_issue",
    ]
    severity: Literal["info", "warning", "risk"]
    evidence: list[str]
    downstream_task_ids: list[UUID] = Field(default_factory=list)
    deadline_available: bool = False
    deadline: str | None = None


class ProjectManagerDependencyImpact(BaseModel):
    prerequisite_task_id: UUID
    prerequisite_title: str
    affected_task_ids: list[UUID]
    affected_task_titles: list[str]
    unresolved: bool
    evidence: list[str]


class ProjectManagerRequirementChange(BaseModel):
    change_type: Literal["added", "changed", "removed"]
    requirement_id: str
    description: str
    previous_description: str | None = None
    affected_task_ids: list[UUID] = Field(default_factory=list)
    affected_task_titles: list[str] = Field(default_factory=list)
    affected_deliverable_ids: list[UUID] = Field(default_factory=list)
    affected_deliverable_titles: list[str] = Field(default_factory=list)
    traceability_available: bool


class ProjectManagerRequirementImpact(BaseModel):
    status: Literal["changed", "unchanged", "unavailable"]
    previous_version: int | None = None
    current_version: int
    previous_published_at: str | None = None
    current_published_at: str | None = None
    changes: list[ProjectManagerRequirementChange] = Field(default_factory=list)
    missing_traceability: list[str] = Field(default_factory=list)
    explanation: str


class ProjectManagerHealthAssessment(BaseModel):
    overall_status: Literal["healthy", "attention", "at_risk", "unavailable"]
    summary: str
    critical_blockers: list[str]
    schedule_risks: list[str]
    dependency_risks: list[str]
    team_coordination_risks: list[str]
    immediate_attention_task_ids: list[UUID] = Field(default_factory=list)


class ProjectManagerMonitoring(BaseModel):
    submission_count: int
    evaluation_count: int
    passed_evaluation_count: int
    failed_evaluation_count: int
    deadline_data_available: bool
    assignment_data_available: bool
    submission_activity_available: bool
    evidence_limitations: list[str]


class ProjectManagerPhase1C(BaseModel):
    health: ProjectManagerHealthAssessment
    monitoring: ProjectManagerMonitoring
    risks: list[ProjectManagerTaskRisk] = Field(default_factory=list)
    overdue_tasks: list[UUID] = Field(default_factory=list)
    at_risk_tasks: list[UUID] = Field(default_factory=list)
    dependency_impacts: list[ProjectManagerDependencyImpact] = Field(default_factory=list)
    requirement_impact: ProjectManagerRequirementImpact
    recommended_actions: list[str] = Field(default_factory=list)


class ProjectManagerStatusCounts(BaseModel):
    pending: int
    in_progress: int
    blocked: int
    completed: int


class ProjectManagerContext(BaseModel):
    project_id: UUID
    project_name: str
    project_status: Literal["active"]
    release_id: UUID
    blueprint_id: UUID
    blueprint_version: int
    project_summary: str | None
    objectives: list[str]
    expected_outcomes: list[str]
    included_scope: list[str]
    excluded_scope: list[str]
    exclusions_missing: bool
    modules: list[ProjectManagerModule]
    tasks: list[ProjectManagerTask]
    deliverables: list[str]
    acceptance_criteria: list[str]
    milestones: list[str]
    milestones_unavailable_reason: str | None
    total_tasks: int
    completed_tasks: int
    progress_percent: float
    status_counts: ProjectManagerStatusCounts
    progress_summary: str
    progress_source: str
    team_workload: list[ProjectManagerMemberWorkload] = Field(default_factory=list)
    allocation_recommendations: list[ProjectManagerAllocationRecommendation] = Field(default_factory=list)
    priority_recommendations: list[ProjectManagerPriorityRecommendation] = Field(default_factory=list)
    coordination_alerts: list[ProjectManagerCoordinationAlert] = Field(default_factory=list)
    team_data_available: bool = False
    team_data_limitation: str
    phase1c: ProjectManagerPhase1C


class ProjectManagerChatTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4_000)


class ProjectManagerQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2_000)
    history: list[ProjectManagerChatTurn] = Field(default_factory=list, max_length=12)

    @field_validator("question")
    @classmethod
    def require_non_whitespace_question(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Question cannot be blank")
        return trimmed


class ProjectManagerAnswer(BaseModel):
    intent: Literal[
        "project_status_progress",
        "task_status_blockers",
        "task_dependencies",
        "next_action",
        "task_priorities",
        "project_risks",
        "requirement_changes",
        "general_project",
    ]
    answer: str = Field(min_length=1, max_length=4_000)
    recommendations: list[str] = Field(default_factory=list, max_length=8)
    needs_clarification: bool = False
    provider: str
    model: str

    @field_validator("answer")
    @classmethod
    def require_non_whitespace_answer(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Answer cannot be blank")
        return trimmed

    @field_validator("recommendations")
    @classmethod
    def require_non_whitespace_recommendations(cls, value: list[str]) -> list[str]:
        recommendations = [item.strip() for item in value]
        if any(not item for item in recommendations):
            raise ValueError("Recommendations cannot be blank")
        return recommendations

    @model_validator(mode="after")
    def clarification_must_not_include_recommendations(self) -> "ProjectManagerAnswer":
        if self.needs_clarification and self.recommendations:
            raise ValueError("Clarifying responses cannot include recommendations")
        return self
