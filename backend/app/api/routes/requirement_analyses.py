from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.requirement_analysis import (
    ClarificationResponse,
    ClarificationResponseRequest,
    RequirementAnalysisRun,
)
from app.services.requirement_analysis_service import (
    get_requirement_analysis_history,
    start_requirement_analysis,
    submit_clarification_response,
)


router = APIRouter(prefix="/client-submissions", tags=["requirement analysis"])


def _require_business_client(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requirement analysis is available to business accounts only",
        )


@router.post(
    "/{submission_id}/versions/{version_id}/extractions/{extraction_run_id}/analyses",
    response_model=RequirementAnalysisRun,
)
def create_requirement_analysis(
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> RequirementAnalysisRun:
    _require_business_client(profile)
    result = start_requirement_analysis(
        context.client,
        get_supabase_client(),
        actor_id=context.user.id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
    )
    return RequirementAnalysisRun.model_validate(result)


@router.get(
    "/{submission_id}/versions/{version_id}/extractions/{extraction_run_id}/analyses",
    response_model=list[RequirementAnalysisRun],
)
def list_requirement_analysis_history(
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[RequirementAnalysisRun]:
    _require_business_client(profile)
    return [
        RequirementAnalysisRun.model_validate(item)
        for item in get_requirement_analysis_history(
            context.client,
            actor_id=context.user.id,
            submission_id=submission_id,
            version_id=version_id,
            extraction_run_id=extraction_run_id,
        )
    ]


@router.post(
    "/clarification-questions/{question_id}/responses",
    response_model=ClarificationResponse,
)
def create_clarification_response(
    question_id: UUID,
    payload: ClarificationResponseRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClarificationResponse:
    _require_business_client(profile)
    return ClarificationResponse.model_validate(
        submit_clarification_response(
            context.client,
            actor_id=context.user.id,
            question_id=question_id,
            payload=payload,
        )
    )
