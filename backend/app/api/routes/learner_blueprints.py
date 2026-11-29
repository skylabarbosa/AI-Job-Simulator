from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.schemas.auth import UserProfile
from app.services.blueprint_review_service import get_learner_published_blueprint


router = APIRouter(prefix="/learner/projects", tags=["learner blueprints"])


@router.get("/{project_id}/blueprint")
def read_published_project_blueprint(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> dict:
    if profile.role != "learner":
        raise HTTPException(
            status_code=403,
            detail="Published blueprint access is available to learners only",
        )
    return get_learner_published_blueprint(context.client, project_id=project_id)
