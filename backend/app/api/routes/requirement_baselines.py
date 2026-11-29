from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedSupabaseContext, get_authenticated_supabase_context, get_current_profile
from app.schemas.auth import UserProfile
from app.schemas.requirement_baseline import (
    RequirementBaseline,
    RequirementBaselineChangeRequest,
    RequirementBaselineConfirmRequest,
)
from app.services.requirement_baseline_service import (
    apply_baseline_change,
    confirm_baseline,
    get_current_baseline,
)


router = APIRouter(prefix="/client-submissions", tags=["requirement baselines"])


def _require_business_client(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requirement baselines are available to business accounts only",
        )


@router.get(
    "/{submission_id}/versions/{version_id}/baseline",
    response_model=RequirementBaseline,
)
def read_requirement_baseline(
    submission_id: UUID,
    version_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> RequirementBaseline:
    _require_business_client(profile)
    return RequirementBaseline.model_validate(
        get_current_baseline(
            context.client,
            actor_id=context.user.id,
            submission_id=submission_id,
            version_id=version_id,
        )
    )


@router.post(
    "/baselines/{baseline_id}/changes",
    response_model=RequirementBaseline,
)
def change_requirement_baseline(
    baseline_id: UUID,
    payload: RequirementBaselineChangeRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> RequirementBaseline:
    _require_business_client(profile)
    return RequirementBaseline.model_validate(
        apply_baseline_change(
            context.client,
            actor_id=context.user.id,
            baseline_id=baseline_id,
            payload=payload,
        )
    )


@router.post(
    "/baselines/{baseline_id}/confirm",
    response_model=RequirementBaseline,
)
def confirm_requirement_baseline(
    baseline_id: UUID,
    payload: RequirementBaselineConfirmRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> RequirementBaseline:
    _require_business_client(profile)
    return RequirementBaseline.model_validate(
        confirm_baseline(
            context.client,
            actor_id=context.user.id,
            baseline_id=baseline_id,
            payload=payload,
        )
    )
