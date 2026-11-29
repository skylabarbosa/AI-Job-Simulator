from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ClientSubmissionDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_title: str = Field(min_length=1, max_length=200)
    business_problem: str = Field(min_length=1, max_length=20000)
    industry: str = Field(min_length=1, max_length=200)
    current_situation: str = Field(min_length=1, max_length=20000)
    expected_outcome: str = Field(min_length=1, max_length=20000)
    requirements: str = Field(min_length=1, max_length=20000)
    constraints: str = Field(default="", max_length=20000)

    @field_validator(
        "project_title",
        "business_problem",
        "industry",
        "current_situation",
        "expected_outcome",
        "requirements",
    )
    @classmethod
    def require_non_whitespace_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field must contain non-whitespace content")
        return value


class ClientSubmissionCreate(ClientSubmissionDraft):
    project_id: UUID


class ClientSubmissionRecord(BaseModel):
    id: UUID
    project_id: UUID
    status: str
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None = None
    draft_raw_submission: str | None = None
    draft_structured_payload: dict[str, Any] | None = None
    draft_domain_key: str | None = None


class ClientSubmissionVersion(BaseModel):
    id: UUID
    submission_id: UUID
    version: int
    raw_submission: str
    structured_payload: dict[str, Any]
    domain_key: str | None = None
    content_hash: str
    content_hash_format: str
    created_at: datetime
    submitted_at: datetime


class ClientSubmissionResult(BaseModel):
    submission: ClientSubmissionRecord
    versions: list[ClientSubmissionVersion]


class ClientSubmissionVersionResult(BaseModel):
    version: ClientSubmissionVersion


class ClientSubmissionAttachment(BaseModel):
    id: UUID
    file_name: str
    file_type: str
    file_size: int
    created_at: datetime


class ClientSubmissionAttachmentUpload(BaseModel):
    attachment: ClientSubmissionAttachment


class ClientSubmissionAttachmentUrl(BaseModel):
    url: str
