from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LearnerClientContextRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_id: UUID | None = None
    task_id: UUID | None = None


class LearnerClientConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    release_id: UUID
    task_id: UUID | None = None


class LearnerClientMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4000)
    release_id: UUID
    task_id: UUID | None = None

    @field_validator("content")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content cannot be blank")
        return value.strip()


class LearnerClientTaskContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: UUID
    title: str
    objective: str
    status: Literal["planned", "ready", "blocked", "in_progress", "completed"]


class LearnerClientContext(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    project_name: str
    release_id: UUID
    blueprint_id: UUID
    blueprint_version: int
    content_hash: str | None
    approved_summary: str
    objectives: list[str]
    included_scope: list[str]
    excluded_scope: list[str]
    persona: str
    selected_task: LearnerClientTaskContext | None = None
    authority_statement: str


class LearnerClientAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    grounding: Literal[
        "grounded",
        "clarification",
        "not_in_context",
        "contradiction",
        "unauthorized_change_request",
    ]
    needs_clarification: bool = False
    suggested_follow_up_questions: list[str] = Field(default_factory=list)
    references: list[dict[str, Any]] = Field(default_factory=list)


class LearnerClientConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    learner_id: UUID
    project_id: UUID
    release_id: UUID
    blueprint_id: UUID
    blueprint_version: int
    task_id: UUID | None = None
    status: Literal["active", "historical", "superseded_by_release"]
    title: str
    created_at: datetime
    updated_at: datetime
    archived_at: datetime | None = None


class LearnerClientMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    conversation_id: UUID
    learner_id: UUID
    project_id: UUID
    release_id: UUID
    task_id: UUID | None = None
    sender_id: UUID
    sender_role: Literal["learner", "assistant"]
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LearnerClientConversationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation: LearnerClientConversation
    messages: list[LearnerClientMessage]
