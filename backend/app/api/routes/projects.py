import re
import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from postgrest.exceptions import APIError

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
    get_current_user,
)
from app.db.client import get_supabase_client
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.projects import LearnerProjectResponse, LearnerTaskResponse, ProjectCreate, ProjectResponse, ProjectUpdate


router = APIRouter(prefix="/projects", tags=["projects"])
logger = logging.getLogger(__name__)


def _require_project_manager(profile: UserProfile) -> None:
    if profile.role not in {"business", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Project management requires a business or admin account")


def _project_query(project_id: UUID):
    return get_supabase_client().table("projects").select("*").eq("id", str(project_id)).maybe_single()


def _get_project(project_id: UUID) -> dict:
    response = _project_query(project_id).execute()
    if not response.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return response.data


def _require_project_access(project: dict, user: AuthenticatedUser, profile: UserProfile) -> None:
    if profile.role != "admin" and project.get("created_by") != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")


def _slug_for(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "project"
    return f"{base}-{uuid4().hex[:8]}"


def _module_slug_for(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _is_materialized(project_id: UUID) -> bool:
    client = get_supabase_client()
    modules = client.table("modules").select("id").eq("project_id", str(project_id)).eq("status", "active").limit(1).execute()
    if not modules.data:
        return False
    tasks = client.table("tasks").select("id").eq("project_id", str(project_id)).eq("status", "active").limit(1).execute()
    return bool(tasks.data)


def _publish_project(project_id: UUID, user: AuthenticatedUser, profile: UserProfile) -> ProjectResponse:
    _require_project_manager(profile)
    project = _get_project(project_id)
    _require_project_access(project, user, profile)
    if project.get("status") not in {"draft", "active"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only draft or published projects can publish a release")

    release_id = project.get("published_release_id")
    if project.get("status") == "active" and release_id:
        return ProjectResponse.model_validate(project)

    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=(
            "Legacy project publication is disabled. Publish a current approved "
            "blueprint version through the versioned release workflow."
        ),
    )


@router.get("", response_model=list[ProjectResponse])
def list_projects(
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> list[ProjectResponse]:
    if profile.role == "learner":
        published = context.client.rpc("list_learner_published_runtime_projects").execute().data or []
        project_ids = [str(item["id"]) for item in published if isinstance(item, dict) and item.get("id")]
        if not project_ids:
            return []
        response = (
            context.client.table("projects")
            .select("*")
            .in_("id", project_ids)
            .order("created_at", desc=True)
            .execute()
        )
        return [ProjectResponse.model_validate(project) for project in (response.data or [])]
    _require_project_manager(profile)
    query = get_supabase_client().table("projects").select("*")
    if profile.role != "admin":
        query = query.eq("created_by", user.id)
    response = query.order("created_at", desc=True).execute()
    return [ProjectResponse.model_validate(project) for project in (response.data or [])]


@router.get("/available", response_model=list[LearnerProjectResponse])
def list_available_projects(
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[LearnerProjectResponse]:
    if profile.role != "learner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Learner project access requires a learner account")

    try:
        response = (
            context.client.rpc("list_learner_published_runtime_projects")
            .execute()
        )
    except Exception as error:
        logger.exception("Unable to load published learner projects")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Published projects are temporarily unavailable",
        ) from error
    available_projects = []
    for record in response.data or []:
        if "published_release_id" in record and not record.get("published_release_id"):
            continue
        if record.get("schema_version") == "legacy_project_blueprint":
            legacy = record.get("legacy_blueprint") or {}
            available_projects.append(LearnerProjectResponse(
                id=record["id"],
                name=record["name"],
                slug=record["slug"],
                project_summary=legacy.get("project_summary") or "",
                business_objective=legacy.get("workplace_goal") or "",
                expected_outcome=legacy.get("workplace_goal") or "",
                work_areas=[
                    {"name": module["name"], "description": module["description"]}
                    for module in legacy.get("modules", [])
                    if isinstance(module, dict) and module.get("name") and module.get("description")
                ],
                release_id=record.get("release_id"),
                blueprint_id=record.get("blueprint_id"),
                blueprint_version=record.get("blueprint_version"),
                blueprint_schema_version=record.get("schema_version"),
                published_at=record.get("published_at"),
            ))
            continue
        content = record.get("content") or {}
        overview = content.get("overview") or {}
        business_problem = overview.get("business_problem") or {}
        intended_outcome = overview.get("intended_outcome") or {}
        expected_outcomes = overview.get("expected_outcomes") or []
        available_projects.append(LearnerProjectResponse(
            id=record["id"],
            name=record["name"],
            slug=record["slug"],
            project_summary=business_problem.get("description") or "",
            business_objective="; ".join(
                item["description"] for item in overview.get("objectives", [])
                if isinstance(item, dict) and item.get("description")
            ),
            expected_outcome=(
                intended_outcome.get("description")
                or "; ".join(
                    item["description"] for item in expected_outcomes
                    if isinstance(item, dict) and item.get("description")
                )
                or ""
            ),
            work_areas=[
                {"name": module["name"], "description": module["description"]}
                for module in content.get("modules", [])
                if isinstance(module, dict) and module.get("name") and module.get("description")
            ],
            release_id=record.get("release_id"),
            blueprint_id=record.get("blueprint_id"),
            blueprint_version=record.get("blueprint_version"),
            blueprint_schema_version=record.get("schema_version"),
            published_at=record.get("published_at"),
        ))
    return available_projects


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreate,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectResponse:
    if profile.role == "learner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Learner accounts cannot create projects")
    _require_project_manager(profile)
    project = payload.model_dump()
    project.update({"slug": _slug_for(payload.name), "created_by": user.id, "status": "draft"})
    response = get_supabase_client().table("projects").insert(project).execute()
    if not response.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to create project")
    return ProjectResponse.model_validate(response.data[0])


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectResponse:
    _require_project_manager(profile)
    project = _get_project(project_id)
    _require_project_access(project, user, profile)
    project["materialized"] = _is_materialized(project_id)
    return ProjectResponse.model_validate(project)


@router.patch("/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectResponse:
    _require_project_manager(profile)
    project = _get_project(project_id)
    _require_project_access(project, user, profile)
    if project.get("status") != "draft":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Published project details are immutable; create a blueprint revision and release")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return ProjectResponse.model_validate(project)
    response = get_supabase_client().table("projects").update(changes).eq("id", str(project_id)).execute()
    if not response.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to update project")
    return ProjectResponse.model_validate(response.data[0])


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> Response:
    _require_project_manager(profile)
    project = _get_project(project_id)
    _require_project_access(project, user, profile)
    if project.get("status") != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only draft projects can be deleted; published projects can be archived",
        )

    query = (
        get_supabase_client()
        .table("projects")
        .delete()
        .eq("id", str(project_id))
        .eq("status", "draft")
    )
    if profile.role != "admin":
        query = query.eq("created_by", user.id)
    try:
        response = query.select("id").execute()
    except APIError as error:
        if error.code == "23503":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This draft has saved requirements or planning history and cannot be permanently deleted; archive it instead",
            ) from error
        raise

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This project is no longer a deletable draft",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{project_id}/archive", response_model=ProjectResponse)
def archive_project(
    project_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectResponse:
    _require_project_manager(profile)
    project = _get_project(project_id)
    _require_project_access(project, user, profile)
    response = get_supabase_client().table("projects").update({"status": "archived"}).eq("id", str(project_id)).execute()
    if not response.data:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Unable to archive project")
    return ProjectResponse.model_validate(response.data[0])


@router.post("/{project_id}/publish", response_model=ProjectResponse)
def publish_project(
    project_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectResponse:
    return _publish_project(project_id, user, profile)


@router.get("/{project_id}/tasks", response_model=list[LearnerTaskResponse])
def list_project_tasks(
    project_id: UUID,
    module_slug: str | None = Query(default=None),
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[LearnerTaskResponse]:
    """Return active tasks for a published project.

    Accessible to learners (who can only see active projects) and to business/admin
    users who own the project.  An optional module_slug query parameter narrows
    results to a single work area.  This endpoint is read-only — no simulation is
    created here.
    """
    if profile.role not in {"learner", "business", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    client = context.client
    # Verify project is visible to this user.
    project_resp = (
        client.table("projects")
        .select("id, status, created_by, published_release_id")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project_resp.data:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    project = project_resp.data
    if profile.role == "learner" and project.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    elif profile.role in {"business", "admin"}:
        _require_project_access(
            project,
            AuthenticatedUser(id=profile.id, email=profile.email),
            profile,
        )

    query = (
        client.table("tasks")
        .select("id, title, description, instructions, task_type, difficulty, expected_outcome, module_id, reference_solution, release_id, source_blueprint_task_id")
        .eq("project_id", str(project_id))
        .eq("status", "active")
        .order("position")
    )
    # New releases are explicitly scoped.  The null fallback is only for
    # pre-release historical projects, whose provenance is intentionally not
    # invented by the migration.
    if project.get("published_release_id"):
        query = query.eq("release_id", project["published_release_id"])
    else:
        query = query.is_("release_id", "null")

    if module_slug:
        requested_module_slug = _module_slug_for(module_slug)
        modules_resp = (
            client.table("modules")
            .select("id, name, release_id")
            .eq("project_id", str(project_id))
            .eq("status", "active")
        )
        if project.get("published_release_id"):
            modules_resp = modules_resp.eq("release_id", project["published_release_id"])
        else:
            modules_resp = modules_resp.is_("release_id", "null")
        modules_resp = modules_resp.execute()
        module = next(
            (
                active_module
                for active_module in (modules_resp.data or [])
                if _module_slug_for(str(active_module.get("name") or "")) == requested_module_slug
            ),
            None,
        )
        if not module:
            return []
        query = query.eq("module_id", module["id"])

    tasks_resp = query.execute()
    task_rows = tasks_resp.data or []
    responses = []
    task_ids = [str(task["id"]) for task in task_rows]
    acceptance_by_task: dict[str, list[str]] = {}
    outputs_by_task: dict[str, list[str]] = {}
    prerequisites_by_task: dict[str, list[str]] = {}
    release_id = project.get("published_release_id")
    if release_id and task_ids:
        criteria = (
            client.table("project_release_acceptance_criteria")
            .select("task_id, description")
            .eq("release_id", release_id)
            .execute()
        ).data or []
        for criterion in criteria:
            task_key = str(criterion.get("task_id") or "")
            if task_key in task_ids:
                acceptance_by_task.setdefault(task_key, []).append(criterion["description"])
        deliverable_links = (
            client.table("project_release_deliverable_tasks")
            .select("task_id, deliverable_id")
            .eq("release_id", release_id)
            .in_("task_id", task_ids)
            .execute()
        ).data or []
        deliverable_ids = list({str(row["deliverable_id"]) for row in deliverable_links})
        if deliverable_ids:
            deliverables = (
                client.table("project_release_deliverables")
                .select("id, description")
                .eq("release_id", release_id)
                .in_("id", deliverable_ids)
                .execute()
            ).data or []
            descriptions = {str(row["id"]): row["description"] for row in deliverables}
            for link in deliverable_links:
                description = descriptions.get(str(link["deliverable_id"]))
                if description:
                    outputs_by_task.setdefault(str(link["task_id"]), []).append(description)
        dependencies = (
            client.table("task_dependencies")
            .select("task_id, prerequisite_task_id")
            .eq("release_id", release_id)
            .in_("task_id", task_ids)
            .execute()
        ).data or []
        for dependency in dependencies:
            prerequisites_by_task.setdefault(str(dependency["task_id"]), []).append(
                str(dependency["prerequisite_task_id"])
            )
    for task in task_rows:
        reference = task.pop("reference_solution", None) or {}
        task["blueprint_task_key"] = task.pop("source_blueprint_task_id", None)
        if not task["blueprint_task_key"] and isinstance(reference, dict):
            task["blueprint_task_key"] = reference.get("blueprint_task_key")
        task["required_outputs"] = outputs_by_task.get(str(task["id"]), [])
        task["acceptance_criteria"] = acceptance_by_task.get(str(task["id"]), [])
        task["prerequisite_task_ids"] = prerequisites_by_task.get(str(task["id"]), [])
        responses.append(LearnerTaskResponse.model_validate(task))
    return responses
