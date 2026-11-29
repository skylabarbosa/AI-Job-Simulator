from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import AuthenticatedSupabaseContext, get_authenticated_supabase_context, get_current_profile
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.project_planning import (
    ProjectPlan,
    ProjectPlanCreateRequest,
    ProjectPlanFreshness,
    ProjectPlanGenerationRequest,
    ProjectPlanGenerationRun,
)
from app.services.project_planning_service import (
    create_project_plan,
    get_project_plan,
    get_project_plan_freshness,
)
from app.services.project_plan_generation_service import (
    generate_project_plan,
    list_project_plan_generation_runs,
)


router = APIRouter(prefix="/client-submissions", tags=["project planning"])


def _require_business(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(status_code=403, detail="Project planning is available to business accounts only")


@router.post(
    "/{submission_id}/versions/{version_id}/extractions/{extraction_run_id}/analyses/{analysis_run_id}/plans",
    response_model=ProjectPlan,
)
def create_plan(
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
    payload: ProjectPlanCreateRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectPlan:
    _require_business(profile)
    result = create_project_plan(
        context.client,
        get_supabase_client(),
        actor_id=context.user.id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
        payload=payload,
    )
    return ProjectPlan.model_validate(result)


@router.post(
    "/{submission_id}/versions/{version_id}/extractions/{extraction_run_id}/analyses/{analysis_run_id}/plans/generate",
    response_model=ProjectPlan,
)
def generate_plan(
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
    payload: ProjectPlanGenerationRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectPlan:
    _require_business(profile)
    result = generate_project_plan(
        context.client,
        get_supabase_client(),
        actor_id=context.user.id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
        request=payload,
    )
    return ProjectPlan.model_validate(result)


@router.get("/projects/{project_id}/plans/runs", response_model=list[ProjectPlanGenerationRun])
def list_plan_runs(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[ProjectPlanGenerationRun]:
    _require_business(profile)
    return [
        ProjectPlanGenerationRun.model_validate(item)
        for item in list_project_plan_generation_runs(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
        )
    ]


@router.get("/plans/{plan_id}/output", response_model=ProjectPlan)
def read_plan_output(
    plan_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectPlan:
    _require_business(profile)
    return ProjectPlan.model_validate(
        get_project_plan(context.client, actor_id=context.user.id, plan_id=plan_id)
    )


@router.get("/plans/{plan_id}", response_model=ProjectPlan)
def read_plan(
    plan_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectPlan:
    _require_business(profile)
    return ProjectPlan.model_validate(
        get_project_plan(context.client, actor_id=context.user.id, plan_id=plan_id)
    )


@router.get("/plans/{plan_id}/freshness", response_model=ProjectPlanFreshness)
def read_plan_freshness(
    plan_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectPlanFreshness:
    _require_business(profile)
    return ProjectPlanFreshness.model_validate(
        get_project_plan_freshness(
            context.client,
            plan_id=plan_id,
        )
    )
