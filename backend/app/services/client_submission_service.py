import logging
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status

from app.schemas.client_submissions import (
    ClientSubmissionDraft,
)


logger = logging.getLogger(__name__)
ATTACHMENT_BUCKET = "project-datasets"
ALLOWED_ATTACHMENT_TYPES = {
    ".csv": "text/csv",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ALLOWED_ATTACHMENT_CONTENT_TYPES = {
    "application/octet-stream",
    "application/csv",
    "application/vnd.ms-excel",
    "text/csv",
    "text/plain",
}


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client submission not found")


def _maybe_single_data(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    data = response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _require_project_owner(
    client: Any,
    project_id: UUID,
    actor_id: str,
    *,
    require_draft: bool = True,
) -> dict[str, Any]:
    response = (
        client.table("projects")
        .select("id, created_by, status")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    project = _maybe_single_data(response)
    if not project or str(project.get("created_by")) != actor_id:
        raise _not_found()
    if require_draft and project.get("status") != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Client requirements can only be edited while the project is a draft",
        )
    return project


def _get_submission(client: Any, submission_id: UUID, actor_id: str) -> dict[str, Any]:
    response = (
        client.table("client_submissions")
        .select(
            "id, project_id, status, created_by, created_at, updated_at, submitted_at, "
            "draft_raw_submission, draft_structured_payload, draft_domain_key"
        )
        .eq("id", str(submission_id))
        .maybe_single()
        .execute()
    )
    submission = _maybe_single_data(response)
    if not submission or str(submission.get("created_by")) != actor_id:
        raise _not_found()
    _require_project_owner(
        client,
        UUID(str(submission["project_id"])),
        actor_id,
        require_draft=False,
    )
    return submission


def _submission_versions(client: Any, submission_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("client_submission_versions")
        .select(
            "id, submission_id, version, raw_submission, structured_payload, domain_key, "
            "content_hash, content_hash_format, created_by, created_at, submitted_at"
        )
        .eq("submission_id", submission_id)
        .order("version", desc=True)
        .execute()
    )
    return response.data or []


def _domain_key(industry: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", industry.casefold()).strip("-")


def _draft_payload(draft: ClientSubmissionDraft, attachments: list[dict[str, Any]]) -> dict[str, Any]:
    payload = draft.model_dump()
    payload["attachments"] = attachments
    return payload


def _validate_draft_payload(payload: dict[str, Any]) -> ClientSubmissionDraft:
    allowed_fields = ClientSubmissionDraft.model_fields
    return ClientSubmissionDraft.model_validate(
        {key: value for key, value in payload.items() if key in allowed_fields}
    )


def _draft_attachments(submission: dict[str, Any]) -> list[dict[str, Any]]:
    payload = submission.get("draft_structured_payload")
    attachments = payload.get("attachments", []) if isinstance(payload, dict) else []
    return [item for item in attachments if isinstance(item, dict)]


def _write_draft(client: Any, submission_id: str, draft: ClientSubmissionDraft, attachments: list[dict[str, Any]]) -> dict[str, Any]:
    response = (
        client.table("client_submissions")
        .update(
            {
                "draft_raw_submission": draft.business_problem,
                "draft_structured_payload": _draft_payload(draft, attachments),
                "draft_domain_key": _domain_key(draft.industry),
            }
        )
        .eq("id", submission_id)
        .execute()
    )
    if not response.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to save the client submission draft")
    return response.data[0]


def _result(client: Any, submission: dict[str, Any]) -> dict[str, Any]:
    return {
        "submission": submission,
        "versions": _submission_versions(client, str(submission["id"])),
    }


def create_draft(
    client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    draft: ClientSubmissionDraft,
) -> dict[str, Any]:
    _require_project_owner(client, project_id, actor_id)
    payload = _draft_payload(draft, [])
    try:
        response = (
            client.table("client_submissions")
            .insert(
                {
                    "project_id": str(project_id),
                    "draft_raw_submission": draft.business_problem,
                    "draft_structured_payload": payload,
                    "draft_domain_key": _domain_key(draft.industry),
                }
            )
            .execute()
        )
    except Exception as error:
        logger.exception("Unable to create the client submission draft")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create the client submission draft",
        ) from error
    if not response.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to create the client submission draft")
    return _result(client, response.data[0])


def get_draft(client: Any, *, actor_id: str, submission_id: UUID) -> dict[str, Any]:
    return _result(client, _get_submission(client, submission_id, actor_id))


def get_project_draft(client: Any, *, actor_id: str, project_id: UUID) -> dict[str, Any]:
    _require_project_owner(client, project_id, actor_id, require_draft=False)
    response = (
        client.table("client_submissions")
        .select(
            "id, project_id, status, created_by, created_at, updated_at, submitted_at, "
            "draft_raw_submission, draft_structured_payload, draft_domain_key"
        )
        .eq("project_id", str(project_id))
        .maybe_single()
        .execute()
    )
    submission = _maybe_single_data(response)
    if not submission or str(submission.get("created_by")) != actor_id:
        raise _not_found()
    return _result(client, submission)


def list_drafts(client: Any, *, actor_id: str) -> list[dict[str, Any]]:
    response = (
        client.table("client_submissions")
        .select(
            "id, project_id, status, created_by, created_at, updated_at, submitted_at, "
            "draft_raw_submission, draft_structured_payload, draft_domain_key"
        )
        .eq("created_by", actor_id)
        .order("updated_at", desc=True)
        .execute()
    )
    submissions = response.data or []
    for submission in submissions:
        if str(submission.get("created_by")) != actor_id:
            raise _not_found()
        _require_project_owner(
            client,
            UUID(str(submission["project_id"])),
            actor_id,
            require_draft=False,
        )
    return [_result(client, submission) for submission in submissions]


def save_draft(
    client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    draft: ClientSubmissionDraft,
) -> dict[str, Any]:
    submission = _get_submission(client, submission_id, actor_id)
    _require_project_owner(client, UUID(str(submission["project_id"])), actor_id)
    updated = _write_draft(
        client,
        str(submission_id),
        draft,
        _draft_attachments(submission),
    )
    return _result(client, updated)


def start_new_draft(client: Any, *, actor_id: str, submission_id: UUID) -> dict[str, Any]:
    submission = _get_submission(client, submission_id, actor_id)
    _require_project_owner(client, UUID(str(submission["project_id"])), actor_id)
    versions = _submission_versions(client, str(submission_id))
    if not versions:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This submission has no submitted version to restore")
    latest = max(versions, key=lambda version: int(version["version"]))
    try:
        draft = _validate_draft_payload(latest["structured_payload"])
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The latest submitted version cannot be edited") from error
    updated = _write_draft(client, str(submission_id), draft, _draft_attachments(submission))
    return _result(client, updated)


def submit_version(client: Any, *, actor_id: str, submission_id: UUID) -> dict[str, Any]:
    submission = _get_submission(client, submission_id, actor_id)
    _require_project_owner(client, UUID(str(submission["project_id"])), actor_id)
    payload = submission.get("draft_structured_payload")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Save a complete draft before submitting")
    try:
        draft = _validate_draft_payload(payload)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Save a complete draft before submitting") from error

    previous_versions = _submission_versions(client, str(submission_id))
    if previous_versions:
        latest = max(previous_versions, key=lambda version: int(version["version"]))
        if (
            latest.get("raw_submission") == draft.business_problem
            and latest.get("structured_payload") == payload
            and latest.get("domain_key") == submission.get("draft_domain_key")
        ):
            return {"version": latest}

    try:
        response = client.rpc(
            "submit_client_submission_version",
            {
                "target_submission_id": str(submission_id),
                "raw_submission": draft.business_problem,
                "structured_payload": payload,
                "domain_key": submission.get("draft_domain_key"),
            },
        ).execute()
    except Exception as error:
        logger.exception("Unable to submit the immutable client submission version")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to submit the client requirements") from error

    version = response.data
    if isinstance(version, list):
        version = version[0] if version else None
    if not isinstance(version, dict):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="The submission version was not returned by the database")
    if (
        str(version.get("submission_id")) != str(submission_id)
        or str(version.get("created_by")) != actor_id
        or not re.fullmatch(r"[0-9a-f]{64}", str(version.get("content_hash", "")))
    ):
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="The database returned an invalid submission version")
    return {"version": version}


def add_attachment(
    client: Any,
    storage_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    file_name: str,
    content_type: str,
    content: bytes,
    max_size: int,
) -> dict[str, Any]:
    submission = _get_submission(client, submission_id, actor_id)
    suffix = PurePosixPath(file_name.replace("\\", "/")).suffix.lower()
    if suffix not in ALLOWED_ATTACHMENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Supported attachments are CSV, Excel, PDF, Word, and plain-text files",
        )
    file_type = ALLOWED_ATTACHMENT_TYPES[suffix]
    if content_type and content_type not in ALLOWED_ATTACHMENT_CONTENT_TYPES | {file_type}:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The file type does not match its extension")
    if not content:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The attachment is empty")
    if len(content) > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Attachments must be {max_size // (1024 * 1024)} MB or smaller",
        )

    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", PurePosixPath(file_name.replace("\\", "/")).name).strip("._")
    if not safe_name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The attachment must have a valid file name")
    attachment_id = uuid4()
    path = f"{submission['project_id']}/client-submissions/{submission_id}/{attachment_id}/{safe_name}"
    try:
        storage_client.storage.from_(ATTACHMENT_BUCKET).upload(
            path,
            content,
            {"content-type": file_type, "upsert": False},
        )
        payload = submission.get("draft_structured_payload")
        if not isinstance(payload, dict):
            payload = {}
        attachments = _draft_attachments(submission)
        attachment = {
            "id": str(attachment_id),
            "file_name": safe_name,
            "storage_path": path,
            "file_type": file_type,
            "file_size": len(content),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        payload["attachments"] = [*attachments, attachment]
        update = (
            client.table("client_submissions")
            .update({"draft_structured_payload": payload})
            .eq("id", str(submission_id))
            .execute()
        )
        if not update.data:
            raise RuntimeError("Attachment reference was not saved to the client submission")
    except Exception as error:
        try:
            storage_client.storage.from_(ATTACHMENT_BUCKET).remove([path])
        except Exception:
            logger.exception("Unable to remove an unreferenced client submission attachment")
        logger.exception("Unable to save a client submission attachment")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to save the attachment") from error

    return {
        "attachment": {
            "id": attachment_id,
            "file_name": safe_name,
            "file_type": file_type,
            "file_size": len(content),
            "created_at": attachment["created_at"],
        }
    }


def get_attachment_url(
    client: Any,
    storage_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    attachment_id: UUID,
) -> dict[str, str]:
    submission = _get_submission(client, submission_id, actor_id)
    match = next(
        (item for item in _draft_attachments(submission) if str(item.get("id")) == str(attachment_id)),
        None,
    )
    if match is None:
        raise _not_found()
    try:
        response = storage_client.storage.from_(ATTACHMENT_BUCKET).create_signed_url(
            match["storage_path"],
            600,
        )
    except Exception as error:
        logger.exception("Unable to create a client submission attachment download link")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to download the attachment") from error
    signed_url = response.get("signedURL") or response.get("signedUrl")
    if not signed_url:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to download the attachment")
    return {"url": signed_url}
