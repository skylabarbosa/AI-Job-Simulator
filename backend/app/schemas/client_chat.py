from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ClientChatConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: UUID
    submission_id: UUID


class ClientChatMessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def require_non_whitespace_content(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("Message content cannot be blank")
        return trimmed


class ClientChatConversation(BaseModel):
    id: UUID
    project_id: UUID
    submission_id: UUID
    client_id: UUID
    created_at: datetime
    updated_at: datetime


class ClientChatMessage(BaseModel):
    id: UUID
    conversation_id: UUID
    sender_id: UUID
    sender_role: Literal["client", "assistant"]
    content: str
    agent_metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ClientChatConversationResult(BaseModel):
    conversation: ClientChatConversation
    messages: list[ClientChatMessage]
