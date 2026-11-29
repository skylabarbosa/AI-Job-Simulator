from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.materialization import MaterializationResult
from app.schemas.project_blueprints import (
    BlueprintApprovalRecord,
    BlueprintApprovalRequest,
    BlueprintPlanOption,
    BlueprintPublicationRecord,
    BlueprintPublicationRequest,
    BlueprintRevisionGenerationRequest,
    BlueprintRevisionRequestCreate,
    BlueprintRevisionRequestRecord,
    BlueprintReviewVersion,
    BlueprintValidationFinding,
    BlueprintVersionSummary,
    BlueprintVersionRecord,
    ProjectBlueprintGenerateRequest,
)
from app.services import blueprint_review_service
from app.services.project_blueprint_service import (
    generate_project_blueprint,
    get_project_blueprint,
    get_project_blueprint_findings,
    list_blueprint_plans,
    list_project_blueprints,
)


router = APIRouter(prefix="/projects", tags=["project blueprints"])


def _require_business(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=403,
            detail="Project blueprints are available to business accounts only",
        )


@router.get("/{project_id}/blueprint-plans", response_model=list[BlueprintPlanOption])
def eligible_plans(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintPlanOption]:
    _require_business(profile)
    return [
        BlueprintPlanOption.model_validate(item)
        for item in list_blueprint_plans(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.post(
    "/{project_id}/plans/{plan_id}/blueprints",
    response_model=BlueprintVersionRecord,
)
def generate_blueprint(
    project_id: UUID,
    plan_id: UUID,
    request: ProjectBlueprintGenerateRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintVersionRecord:
    _require_business(profile)
    result = generate_project_blueprint(
        context.client,
        get_supabase_client(),
        actor_id=context.user.id,
        project_id=project_id,
        plan_id=plan_id,
        request=request,
    )
    return BlueprintVersionRecord.model_validate(result)


@router.get("/{project_id}/blueprints", response_model=list[BlueprintVersionSummary])
def list_blueprints(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintVersionSummary]:
    _require_business(profile)
    return [
        BlueprintVersionSummary.model_validate(item)
        for item in list_project_blueprints(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.get(
    "/{project_id}/blueprints/{blueprint_id}",
    response_model=BlueprintVersionRecord,
)
def read_blueprint(
    project_id: UUID,
    blueprint_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintVersionRecord:
    _require_business(profile)
    return BlueprintVersionRecord.model_validate(
        get_project_blueprint(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            blueprint_id=blueprint_id,
        )
    )


@router.get(
    "/{project_id}/blueprints/{blueprint_id}/findings",
    response_model=list[BlueprintValidationFinding],
)
def read_blueprint_findings(
    project_id: UUID,
    blueprint_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintValidationFinding]:
    _require_business(profile)
    return [
        BlueprintValidationFinding.model_validate(item)
        for item in get_project_blueprint_findings(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            blueprint_id=blueprint_id,
        )
    ]


@router.get(
    "/{project_id}/blueprint-review/versions",
    response_model=list[BlueprintReviewVersion],
)
def reviewable_blueprint_versions(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintReviewVersion]:
    _require_business(profile)
    return [
        BlueprintReviewVersion.model_validate(item)
        for item in blueprint_review_service.list_review_versions(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.post(
    "/{project_id}/blueprints/{blueprint_id}/revision-requests",
    response_model=BlueprintRevisionRequestRecord,
)
def request_blueprint_revision(
    project_id: UUID,
    blueprint_id: UUID,
    request: BlueprintRevisionRequestCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintRevisionRequestRecord:
    _require_business(profile)
    return BlueprintRevisionRequestRecord.model_validate(
        blueprint_review_service.create_revision_request(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            blueprint_id=blueprint_id,
            request=request,
        )
    )


@router.get(
    "/{project_id}/blueprint-revision-requests",
    response_model=list[BlueprintRevisionRequestRecord],
)
def list_blueprint_revision_requests(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintRevisionRequestRecord]:
    _require_business(profile)
    return [
        BlueprintRevisionRequestRecord.model_validate(item)
        for item in blueprint_review_service.list_revision_requests(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.get(
    "/{project_id}/blueprint-revision-requests/{request_id}",
    response_model=BlueprintRevisionRequestRecord,
)
def read_blueprint_revision_request(
    project_id: UUID,
    request_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintRevisionRequestRecord:
    _require_business(profile)
    return BlueprintRevisionRequestRecord.model_validate(
        blueprint_review_service.get_revision_request(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            request_id=request_id,
        )
    )


@router.post(
    "/{project_id}/blueprint-revision-requests/{request_id}/generate",
    response_model=BlueprintVersionRecord,
)
def generate_revised_blueprint(
    project_id: UUID,
    request_id: UUID,
    request: BlueprintRevisionGenerationRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintVersionRecord:
    _require_business(profile)
    blueprint_review_service.get_revision_request(
        context.client,
        actor_id=context.user.id,
        project_id=project_id,
        request_id=request_id,
    )
    generated = generate_project_blueprint(
        context.client,
        get_supabase_client(),
        actor_id=context.user.id,
        project_id=project_id,
        plan_id=request.plan_id,
        request=ProjectBlueprintGenerateRequest(
            idempotency_key=f"phase7-revision-{request_id}",
            revision_request_id=request_id,
        ),
    )
    blueprint_review_service.record_revision_generation(
        context.client,
        project_id=project_id,
        revision_request_id=request_id,
        generated_blueprint_id=UUID(str(generated["id"])),
    )
    return BlueprintVersionRecord.model_validate(generated)


@router.get(
    "/{project_id}/blueprint-approvals",
    response_model=list[BlueprintApprovalRecord],
)
def list_blueprint_approvals(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintApprovalRecord]:
    _require_business(profile)
    return [
        BlueprintApprovalRecord.model_validate(item)
        for item in blueprint_review_service.list_approvals(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.post(
    "/{project_id}/blueprints/{blueprint_id}/approval",
    response_model=BlueprintApprovalRecord,
)
def approve_project_blueprint(
    project_id: UUID,
    blueprint_id: UUID,
    request: BlueprintApprovalRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintApprovalRecord:
    _require_business(profile)
    return BlueprintApprovalRecord.model_validate(
        blueprint_review_service.approve_blueprint(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            blueprint_id=blueprint_id,
            content_hash=request.content_hash,
        )
    )


@router.get(
    "/{project_id}/blueprint-publications",
    response_model=list[BlueprintPublicationRecord],
)
def list_blueprint_publications(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[BlueprintPublicationRecord]:
    _require_business(profile)
    return [
        BlueprintPublicationRecord.model_validate(item)
        for item in blueprint_review_service.list_publications(
            context.client, actor_id=context.user.id, project_id=project_id
        )
    ]


@router.get("/{project_id}/blueprint-publications/current")
def read_current_blueprint_publication(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> dict | None:
    _require_business(profile)
    return blueprint_review_service.get_current_publication(
        context.client, actor_id=context.user.id, project_id=project_id
    )


@router.post(
    "/{project_id}/blueprints/{blueprint_id}/publication",
    response_model=BlueprintPublicationRecord,
)
def publish_approved_blueprint(
    project_id: UUID,
    blueprint_id: UUID,
    request: BlueprintPublicationRequest,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> BlueprintPublicationRecord:
    _require_business(profile)
    return BlueprintPublicationRecord.model_validate(
        blueprint_review_service.publish_blueprint(
            context.client,
            actor_id=context.user.id,
            project_id=project_id,
            blueprint_id=blueprint_id,
            approval_id=request.approval_id,
            content_hash=request.content_hash,
        )
    )


@router.post(
    "/{project_id}/blueprints/{blueprint_id}/materialize",
    response_model=MaterializationResult,
)
def materialize_published_blueprint(
    project_id: UUID,
    blueprint_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> MaterializationResult:
    _require_business(profile)
    return blueprint_review_service.materialize_published_blueprint(
        context.client,
        actor_id=context.user.id,
        project_id=project_id,
        blueprint_id=blueprint_id,
    )
