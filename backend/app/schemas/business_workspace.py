from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


StageStatus = Literal["pending", "in_progress", "completed"]


class CardStageProgress(BaseModel):
    brief: StageStatus
    requirements: StageStatus
    plan: StageStatus
    blueprint: StageStatus


class WorkflowStageProgress(BaseModel):
    client_agent: StageStatus
    extraction: StageStatus
    analysis: StageStatus
    dataset: StageStatus
    planning: StageStatus
    blueprint: StageStatus
    publication: StageStatus


class BusinessProjectSummary(BaseModel):
    id: UUID
    name: str
    slug: str
    business_problem: str | None = None
    work_requirements: str | None = None
    desired_outcome: str | None = None
    created_by: UUID | None = None
    status: Literal["draft", "active", "archived"]
    materialized: bool = False
    domain: str
    awaiting_approval: bool = False
    latest_blueprint_status: str | None = None
    latest_blueprint_version: int | None = None
    submission_id: UUID | None = None
    latest_submission_version: int | None = None
    dataset_count: int = 0
    ready_dataset_count: int = 0
    card_stages: CardStageProgress
    workflow_stages: WorkflowStageProgress
    current_workflow_step: str
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class WorkspaceTotals(BaseModel):
    total: int = 0
    published: int = 0
    drafts: int = 0
    awaiting_approval: int = 0
    archived: int = 0


class BusinessWorkspaceSummaryResponse(BaseModel):
    totals: WorkspaceTotals
    projects: list[BusinessProjectSummary] = Field(default_factory=list)


class AgentActivityItem(BaseModel):
    id: str
    project_id: UUID
    project_name: str
    agent_type: Literal[
        "client_agent",
        "requirement_extraction",
        "requirement_analysis",
        "project_planning",
        "blueprint_generation",
        "blueprint_review",
    ]
    agent_label: str
    title: str
    status: str
    detail: str | None = None
    timestamp: datetime
    link: str


class BusinessAgentActivityResponse(BaseModel):
    items: list[AgentActivityItem] = Field(default_factory=list)


class PipelineFunnelItem(BaseModel):
    stage: str
    label: str
    completed_count: int
    in_progress_count: int


class ProjectEngagementMetric(BaseModel):
    project_id: UUID
    project_name: str
    status: str
    domain: str
    learner_simulations: int = 0
    completed_simulations: int = 0
    submissions_count: int = 0
    dataset_count: int = 0
    blueprint_version: int | None = None


class BusinessReportsResponse(BaseModel):
    totals: WorkspaceTotals
    pipeline_funnel: list[PipelineFunnelItem] = Field(default_factory=list)
    domain_breakdown: dict[str, int] = Field(default_factory=dict)
    total_learner_simulations: int = 0
    completed_learner_simulations: int = 0
    total_learner_submissions: int = 0
    total_datasets: int = 0
    project_metrics: list[ProjectEngagementMetric] = Field(default_factory=list)


class BusinessProfileUpdateRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
