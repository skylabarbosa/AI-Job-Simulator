from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedSupabaseContext, get_authenticated_supabase_context, get_current_profile
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.requirement_extraction import ExtractionRun, ExtractionStartRequest
from app.services.requirement_extraction_service import (
    get_extractions,
    start_extraction,
)


router = APIRouter(prefix="/client-submissions", tags=["requirement extractions"])


def _require_business_client(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Client requirement extraction is available to business accounts only",
        )


@router.post(
    "/{submission_id}/versions/{version_id}/extractions",
    response_model=ExtractionRun,
)
def create_requirement_extraction(
    submission_id: UUID,
    version_id: UUID,
    payload: ExtractionStartRequest = ExtractionStartRequest(),
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ExtractionRun:
    _require_business_client(profile)
    return ExtractionRun.model_validate(
        start_extraction(
            context.client,
            get_supabase_client(),
            actor_id=context.user.id,
            submission_id=submission_id,
            version_id=version_id,
            force_new=payload.force_new,
        )
    )


@router.get(
    "/{submission_id}/versions/{version_id}/extractions",
    response_model=list[ExtractionRun],
)
def list_requirement_extractions(
    submission_id: UUID,
    version_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[ExtractionRun]:
    _require_business_client(profile)
    return [
        ExtractionRun.model_validate(item)
        for item in get_extractions(
            context.client,
            get_supabase_client(),
            actor_id=context.user.id,
            submission_id=submission_id,
            version_id=version_id,
        )
    ]
