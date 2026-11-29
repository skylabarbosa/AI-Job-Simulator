from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectManagerConversation(BaseModel):
    id: UUID
    project_id: UUID
    learner_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime


class ProjectManagerMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4_000)

    @field_validator("content")
    @classmethod
    def require_non_whitespace_content(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message content cannot be blank")
        return trimmed


class ProjectManagerMessage(BaseModel):
    id: UUID
    conversation_id: UUID
    sender_id: UUID
    sender_role: Literal["learner", "assistant"]
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ProjectManagerConversationResult(BaseModel):
    conversation: ProjectManagerConversation
    messages: list[ProjectManagerMessage]
