from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.core.config import settings
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.client_submissions import (
    ClientSubmissionAttachmentUpload,
    ClientSubmissionAttachmentUrl,
    ClientSubmissionCreate,
    ClientSubmissionDraft,
    ClientSubmissionResult,
    ClientSubmissionVersionResult,
)
from app.services.client_submission_service import (
    add_attachment,
    create_draft,
    get_attachment_url,
    get_draft,
    get_project_draft,
    list_drafts,
    save_draft,
    start_new_draft,
    submit_version,
)


router = APIRouter(prefix="/client-submissions", tags=["client submissions"])


def _require_business_client(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Client requirements are available to business accounts only",
        )


@router.post("", response_model=ClientSubmissionResult, status_code=status.HTTP_201_CREATED)
def create_client_submission(
    payload: ClientSubmissionCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionResult:
    _require_business_client(profile)
    draft = ClientSubmissionDraft.model_validate(payload.model_dump(exclude={"project_id"}))
    return ClientSubmissionResult.model_validate(
        create_draft(
            context.client,
            actor_id=context.user.id,
            project_id=payload.project_id,
            draft=draft,
        )
    )


@router.get("", response_model=list[ClientSubmissionResult])
def list_client_submissions(
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[ClientSubmissionResult]:
    _require_business_client(profile)
    return [
        ClientSubmissionResult.model_validate(item)
        for item in list_drafts(context.client, actor_id=context.user.id)
    ]


@router.get("/by-project/{project_id}", response_model=ClientSubmissionResult)
def get_client_submission_for_project(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionResult:
    _require_business_client(profile)
    return ClientSubmissionResult.model_validate(
        get_project_draft(context.client, actor_id=context.user.id, project_id=project_id)
    )


@router.get("/{submission_id}", response_model=ClientSubmissionResult)
def get_client_submission(
    submission_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionResult:
    _require_business_client(profile)
    return ClientSubmissionResult.model_validate(
        get_draft(context.client, actor_id=context.user.id, submission_id=submission_id)
    )


@router.put("/{submission_id}/draft", response_model=ClientSubmissionResult)
def update_client_submission_draft(
    submission_id: UUID,
    payload: ClientSubmissionDraft,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionResult:
    _require_business_client(profile)
    return ClientSubmissionResult.model_validate(
        save_draft(
            context.client,
            actor_id=context.user.id,
            submission_id=submission_id,
            draft=payload,
        )
    )


@router.post("/{submission_id}/draft", response_model=ClientSubmissionResult)
def restore_latest_client_submission_draft(
    submission_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionResult:
    _require_business_client(profile)
    return ClientSubmissionResult.model_validate(
        start_new_draft(context.client, actor_id=context.user.id, submission_id=submission_id)
    )


@router.post("/{submission_id}/versions", response_model=ClientSubmissionVersionResult)
def submit_client_submission(
    submission_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionVersionResult:
    _require_business_client(profile)
    return ClientSubmissionVersionResult.model_validate(
        submit_version(context.client, actor_id=context.user.id, submission_id=submission_id)
    )


@router.post(
    "/{submission_id}/attachments",
    response_model=ClientSubmissionAttachmentUpload,
    status_code=status.HTTP_201_CREATED,
)
async def upload_client_submission_attachment(
    submission_id: UUID,
    file: UploadFile = File(...),
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionAttachmentUpload:
    _require_business_client(profile)
    max_size = min(settings.dataset_max_file_size_bytes, 10 * 1024 * 1024)
    content = await file.read(max_size + 1)
    if len(content) > max_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Attachments must be {max_size // (1024 * 1024)} MB or smaller",
        )
    return ClientSubmissionAttachmentUpload.model_validate(
        add_attachment(
            context.client,
            get_supabase_client(),
            actor_id=context.user.id,
            submission_id=submission_id,
            file_name=file.filename or "",
            content_type=file.content_type or "",
            content=content,
            max_size=max_size,
        )
    )


@router.get(
    "/{submission_id}/attachments/{attachment_id}/download",
    response_model=ClientSubmissionAttachmentUrl,
)
def download_client_submission_attachment(
    submission_id: UUID,
    attachment_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientSubmissionAttachmentUrl:
    _require_business_client(profile)
    return ClientSubmissionAttachmentUrl.model_validate(
        get_attachment_url(
            context.client,
            get_supabase_client(),
            actor_id=context.user.id,
            submission_id=submission_id,
            attachment_id=attachment_id,
        )
    )
