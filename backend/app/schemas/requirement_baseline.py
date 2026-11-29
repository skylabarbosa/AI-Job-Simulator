from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


BaselineStatus = Literal["draft", "confirmed"]
BaselineItemState = Literal["ai_proposed", "client_confirmed", "rejected", "removed"]
BaselineAction = Literal["add", "clarify", "correct", "reject", "remove"]


class RequirementBaselineItem(BaseModel):
    id: UUID
    baseline_id: UUID
    requirement_id: str
    state: BaselineItemState
    category: str
    description: str
    priority: str | None = None
    source_type: str
    source_reference: str
    evidence_text: str | None = None
    provenance: str
    source_requirement_ids: list[str] = Field(default_factory=list)
    clarification_notes: list[dict] = Field(default_factory=list)
    confirmed_by: UUID | None = None
    confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class RequirementBaselineChange(BaseModel):
    id: UUID
    baseline_id: UUID
    previous_baseline_id: UUID | None = None
    requirement_id: str | None = None
    action: Literal["sync", "add", "clarify", "correct", "reject", "remove", "confirm"]
    actor_id: UUID
    actor_role: str
    request_id: UUID
    before_json: dict | list
    after_json: dict | list
    provenance: str
    created_at: datetime


class RequirementBaselineConfirmation(BaseModel):
    id: UUID
    baseline_id: UUID
    confirmed_by: UUID
    requirement_ids: list[str]
    request_id: UUID
    confirmed_at: datetime


class RequirementBaseline(BaseModel):
    id: UUID
    project_id: UUID
    submission_id: UUID
    submission_version_id: UUID
    baseline_version: int
    revision: int
    status: BaselineStatus
    is_current: bool
    source_extraction_run_id: UUID | None = None
    created_by: UUID
    confirmed_by: UUID | None = None
    confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    items: list[RequirementBaselineItem] = Field(default_factory=list)
    history: list[RequirementBaselineChange] = Field(default_factory=list)
    confirmations: list[RequirementBaselineConfirmation] = Field(default_factory=list)


class RequirementBaselineChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    expected_revision: int = Field(ge=1)
    action: BaselineAction
    requirement_id: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, min_length=1, max_length=12_000)
    category: str | None = Field(default=None, min_length=1, max_length=200)
    priority: str | None = Field(default=None, max_length=50)
    text: str | None = Field(default=None, min_length=1, max_length=12_000)


class RequirementBaselineConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    expected_revision: int = Field(ge=1)
    requirement_ids: list[str] = Field(min_length=1, max_length=500)
