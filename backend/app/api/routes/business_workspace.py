from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.business_workspace import (
    BusinessAgentActivityResponse,
    BusinessProfileUpdateRequest,
    BusinessReportsResponse,
    BusinessWorkspaceSummaryResponse,
)
from app.services.business_workspace_service import (
    get_agent_activity,
    get_business_reports,
    get_workspace_summary,
    update_business_profile,
)


router = APIRouter(prefix="/business", tags=["business workspace"])


def _require_business_or_admin(profile: UserProfile) -> None:
    if profile.role not in {"business", "admin"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Business workspace access requires a business or admin account",
        )


@router.get("/workspace-summary", response_model=BusinessWorkspaceSummaryResponse)
def read_workspace_summary(
    profile: UserProfile = Depends(get_current_profile),
) -> BusinessWorkspaceSummaryResponse:
    _require_business_or_admin(profile)
    return get_workspace_summary(
        get_supabase_client(),
        actor_id=profile.id,
        role=profile.role,
    )


@router.get("/agent-activity", response_model=BusinessAgentActivityResponse)
def read_agent_activity(
    limit: int = Query(default=50, ge=1, le=200),
    profile: UserProfile = Depends(get_current_profile),
) -> BusinessAgentActivityResponse:
    _require_business_or_admin(profile)
    return get_agent_activity(
        get_supabase_client(),
        actor_id=profile.id,
        role=profile.role,
        limit=limit,
    )


@router.get("/reports", response_model=BusinessReportsResponse)
def read_business_reports(
    profile: UserProfile = Depends(get_current_profile),
) -> BusinessReportsResponse:
    _require_business_or_admin(profile)
    return get_business_reports(
        get_supabase_client(),
        actor_id=profile.id,
        role=profile.role,
    )


@router.patch("/profile", response_model=UserProfile)
def patch_business_profile(
    payload: BusinessProfileUpdateRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> UserProfile:
    _require_business_or_admin(profile)
    return update_business_profile(
        context.client,
        actor_id=profile.id,
        display_name=payload.display_name,
    )
