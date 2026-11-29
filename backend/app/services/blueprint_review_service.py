from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException
from postgrest.exceptions import APIError
from pydantic import ValidationError

from app.schemas.project_blueprints import BlueprintRevisionRequestCreate
from app.schemas.blueprints import (
    BlueprintAssignmentView,
    BlueprintOverview,
    BlueprintWorkAreaView,
)
from app.schemas.project_blueprints import ProjectBlueprintContent
from app.schemas.materialization import MaterializationResult
from app.services.project_blueprint_service import (
    _maybe_single,
    get_project_blueprint,
    get_project_plan_freshness,
    list_project_blueprints,
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Project blueprint review record not found")


def _raise_rpc_error(error: APIError) -> None:
    if error.code == "42501":
        raise HTTPException(status_code=403, detail="Project ownership is required") from error
    if error.code == "P0002":
        raise _not_found() from error
    if error.code in {"22023", "55000", "23505"}:
        raise HTTPException(
            status_code=409,
            detail="The blueprint review transition is no longer valid",
        ) from error
    raise error


def _require_owner(user_client: Any, *, actor_id: str, project_id: UUID) -> None:
    project = _maybe_single(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Project not found")


def _rows(user_client: Any, table: str, project_id: UUID) -> list[dict[str, Any]]:
    return (
        user_client.table(table)
        .select("*")
        .eq("project_id", str(project_id))
        .execute()
    ).data or []


def list_review_versions(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    versions = list_project_blueprints(
        user_client, actor_id=actor_id, project_id=project_id
    )
    approvals = {
        str(row["blueprint_id"]): row
        for row in _rows(user_client, "blueprint_approvals", project_id)
    }
    publications = {
        str(row["blueprint_id"]): row
        for row in _rows(user_client, "blueprint_publications", project_id)
    }
    requests = _rows(user_client, "blueprint_revision_requests", project_id)
    requests_by_blueprint: dict[str, list[dict[str, Any]]] = {}
    for row in requests:
        requests_by_blueprint.setdefault(str(row["blueprint_id"]), []).append(row)

    freshness_by_id: dict[str, bool] = {}
    for version in versions:
        version_id = str(version["id"])
        freshness = get_project_plan_freshness(
            user_client, plan_id=UUID(str(version["source_plan_id"]))
        )
        freshness_by_id[version_id] = (
            version.get("lifecycle_status") == "valid"
            and freshness.get("eligible") is True
            and freshness.get("reason") == "current"
        )

    result = []
    for version in versions:
        version_id = str(version["id"])
        approved = approvals.get(version_id)
        published = publications.get(version_id)
        requested = requests_by_blueprint.get(version_id, [])
        superseded = any(
            newer.get("generation_status") == "generated"
            and newer.get("validation_status") == "valid"
            and freshness_by_id.get(str(newer["id"]), False)
            and int(newer["blueprint_version"]) > int(version["blueprint_version"])
            for newer in versions
        )
        if version.get("generation_status") != "generated":
            review_status = "pending"
        elif version.get("lifecycle_status") == "invalid" or version.get("validation_status") == "invalid":
            review_status = "invalid"
        elif version.get("lifecycle_status") == "stale" or not freshness_by_id[version_id]:
            review_status = "stale"
        elif published:
            review_status = "published"
        elif superseded:
            review_status = "superseded"
        elif approved:
            review_status = "approved"
        elif requested:
            review_status = "revision_requested"
        elif version.get("validation_status") == "valid":
            review_status = "valid_ready_for_review"
        else:
            review_status = "generated"
        result.append({
            **version,
            "review_status": review_status,
            "approval_id": approved.get("id") if approved else None,
            "approved_at": approved.get("approved_at") if approved else None,
            "published_at": published.get("published_at") if published else None,
            "revision_requested_at": max(
                (item.get("created_at") for item in requested if item.get("created_at")),
                default=None,
            ),
        })
    return result


def create_revision_request(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    blueprint_id: UUID,
    request: BlueprintRevisionRequestCreate,
) -> dict[str, Any]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    try:
        response = user_client.rpc(
            "request_project_blueprint_revision",
            {
                "p_project_id": str(project_id),
                "p_blueprint_id": str(blueprint_id),
                "p_requested_changes": request.requested_changes.model_dump(mode="json"),
                "p_comments": request.comments,
                "p_proposed_requirement_change": request.proposed_requirement_change,
                "p_idempotency_key": request.idempotency_key,
            },
        ).execute()
    except APIError as error:
        _raise_rpc_error(error)
    response_data = _maybe_single(response)
    if not isinstance(response_data, dict) or not response_data.get("revision_request_id"):
        raise HTTPException(status_code=503, detail="Revision request could not be recorded")
    return get_revision_request(
        user_client,
        actor_id=actor_id,
        project_id=project_id,
        request_id=UUID(str(response_data["revision_request_id"])),
    )


def list_revision_requests(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    requests = (
        user_client.table("blueprint_revision_requests")
        .select("*")
        .eq("project_id", str(project_id))
        .order("created_at", desc=True)
        .execute()
    ).data or []
    generations = (
        user_client.table("blueprint_revision_generations")
        .select("revision_request_id, generated_blueprint_id")
        .eq("project_id", str(project_id))
        .execute()
    ).data or []
    generated_by_request = {
        str(row["revision_request_id"]): row["generated_blueprint_id"]
        for row in generations
    }
    return [
        {
            **row,
            "generated_blueprint_id": generated_by_request.get(str(row["id"])),
        }
        for row in requests
    ]


def get_revision_request(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    request_id: UUID,
) -> dict[str, Any]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    row = _maybe_single(
        user_client.table("blueprint_revision_requests")
        .select("*")
        .eq("id", str(request_id))
        .eq("project_id", str(project_id))
        .eq("client_id", actor_id)
        .maybe_single()
        .execute()
    )
    if not row:
        raise _not_found()
    generated = _maybe_single(
        user_client.table("blueprint_revision_generations")
        .select("generated_blueprint_id")
        .eq("revision_request_id", str(request_id))
        .maybe_single()
        .execute()
    )
    return {**row, "generated_blueprint_id": generated.get("generated_blueprint_id") if generated else None}


def record_revision_generation(
    user_client: Any,
    *,
    project_id: UUID,
    revision_request_id: UUID,
    generated_blueprint_id: UUID,
) -> None:
    try:
        user_client.rpc(
            "record_project_blueprint_revision_generation",
            {
                "p_project_id": str(project_id),
                "p_revision_request_id": str(revision_request_id),
                "p_generated_blueprint_id": str(generated_blueprint_id),
            },
        ).execute()
    except APIError as error:
        _raise_rpc_error(error)


def approve_blueprint(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    blueprint_id: UUID,
    content_hash: str,
) -> dict[str, Any]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    try:
        result = _maybe_single(user_client.rpc(
            "approve_project_blueprint",
            {
                "p_project_id": str(project_id),
                "p_blueprint_id": str(blueprint_id),
                "p_content_hash": content_hash,
            },
        ).execute())
    except APIError as error:
        _raise_rpc_error(error)
    if not isinstance(result, dict):
        raise HTTPException(status_code=503, detail="Blueprint approval could not be recorded")
    return {
        "id": result["approval_id"],
        "project_id": str(project_id),
        "blueprint_id": result["blueprint_id"],
        "content_hash": result["content_hash"],
        "approved_by": result["approved_by"],
        "approved_at": result["approved_at"],
    }


def list_approvals(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    return (
        user_client.table("blueprint_approvals")
        .select("*")
        .eq("project_id", str(project_id))
        .order("approved_at", desc=True)
        .execute()
    ).data or []


def publish_blueprint(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    blueprint_id: UUID,
    approval_id: UUID,
    content_hash: str,
) -> dict[str, Any]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    try:
        result = _maybe_single(user_client.rpc(
            "publish_approved_project_blueprint",
            {
                "p_project_id": str(project_id),
                "p_blueprint_id": str(blueprint_id),
                "p_approval_id": str(approval_id),
                "p_content_hash": content_hash,
            },
        ).execute())
    except APIError as error:
        _raise_rpc_error(error)
    if not isinstance(result, dict):
        raise HTTPException(status_code=503, detail="Blueprint publication could not be recorded")
    return {
        "id": result["publication_id"],
        "project_id": str(project_id),
        "blueprint_id": result["blueprint_id"],
        "approval_id": result["approval_id"],
        "content_hash": result["content_hash"],
        "published_by": result["published_by"],
        "published_at": result["published_at"],
    }


def list_publications(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    return (
        user_client.table("blueprint_publications")
        .select("*")
        .eq("project_id", str(project_id))
        .order("published_at", desc=True)
        .execute()
    ).data or []


def get_current_publication(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> dict[str, Any] | None:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    publication = _maybe_single(
        user_client.table("blueprint_publications")
        .select("*")
        .eq("project_id", str(project_id))
        .order("published_at", desc=True)
        .limit(1)
        .maybe_single()
        .execute()
    )
    if not publication:
        return None
    approval = _maybe_single(
        user_client.table("blueprint_approvals")
        .select("*")
        .eq("id", str(publication["approval_id"]))
        .maybe_single()
        .execute()
    )
    blueprint = get_project_blueprint(
        user_client,
        actor_id=actor_id,
        project_id=project_id,
        blueprint_id=UUID(str(publication["blueprint_id"])),
    )
    freshness = get_project_plan_freshness(
        user_client, plan_id=UUID(str(blueprint["source_plan_id"]))
    )
    return {
        **publication,
        "approval": approval,
        "blueprint": blueprint,
        "source_is_current": freshness.get("eligible") is True
        and freshness.get("reason") == "current",
    }


def get_learner_published_blueprint(user_client: Any, *, project_id: UUID) -> dict[str, Any]:
    try:
        result = _maybe_single(user_client.rpc(
            "get_current_published_project_blueprint",
            {"p_project_id": str(project_id)},
        ).execute())
    except APIError as error:
        if error.code == "42501":
            raise HTTPException(status_code=403, detail="Learner access is required") from error
        if error.code == "P0002":
            raise HTTPException(
                status_code=404,
                detail="No current approved blueprint is available for this project",
            ) from error
        raise
    if not isinstance(result, dict):
        raise HTTPException(status_code=404, detail="Published blueprint not found")
    return result


def materialize_published_blueprint(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    blueprint_id: UUID,
) -> MaterializationResult:
    _require_owner(user_client, actor_id=actor_id, project_id=project_id)
    try:
        result = _maybe_single(user_client.rpc(
            "materialize_published_project_blueprint",
            {
                "p_project_id": str(project_id),
                "p_blueprint_id": str(blueprint_id),
            },
        ).execute())
    except APIError as error:
        _raise_rpc_error(error)
    if not isinstance(result, dict):
        raise HTTPException(status_code=503, detail="Published blueprint could not be materialized")
    return MaterializationResult.model_validate(result)


def get_learner_published_runtime_overview(
    user_client: Any, *, project_id: UUID
) -> BlueprintOverview:
    published = get_learner_published_blueprint(user_client, project_id=project_id)
    try:
        content = ProjectBlueprintContent.model_validate(published.get("content"))
    except ValidationError as error:
        raise HTTPException(
            status_code=409,
            detail="Published blueprint content is invalid",
        ) from error

    project = _maybe_single(
        user_client.table("projects")
        .select("id, name")
        .eq("id", str(project_id))
        .eq("status", "active")
        .maybe_single()
        .execute()
    )
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    release_id = str(published["release_id"])
    runtime_tasks = (
        user_client.table("tasks")
        .select("id, source_blueprint_task_id")
        .eq("release_id", release_id)
        .eq("status", "active")
        .execute()
    ).data or []
    task_ids = {
        str(row["source_blueprint_task_id"]): str(row["id"])
        for row in runtime_tasks
        if row.get("source_blueprint_task_id") and row.get("id")
    }

    module_names = {str(module.id): module.name for module in content.modules}
    work_areas = [
        BlueprintWorkAreaView(
            name=module.name,
            description=module.description,
            how_it_will_be_done=module.objective,
            resources_used=[
                item.file_name for item in content.resources.client_provided
                if item.file_name
            ],
            expected_outcome="; ".join(module.expected_outputs),
        )
        for module in content.modules
    ]
    assignments = []
    for task in content.tasks:
        runtime_task_id = task_ids.get(str(task.id))
        if not runtime_task_id or not task.module_id or str(task.module_id) not in module_names:
            raise HTTPException(
                status_code=409,
                detail="Published blueprint tasks do not match the materialized release",
            )
        assignments.append(BlueprintAssignmentView(
            task_key=runtime_task_id,
            title=task.title,
            workplace_context=task.description,
            expected_output=task.expected_output,
            difficulty={
                "low": "easy",
                "medium": "medium",
                "high": "hard",
            }[task.complexity],
            related_work_area=module_names[str(task.module_id)],
        ))

    overview = content.overview
    business_problem = overview.business_problem.description if overview.business_problem else ""
    objectives = "; ".join(item.description for item in overview.objectives)
    outcome_items = [
        item.description for item in overview.expected_outcomes if item.description
    ]
    if overview.intended_outcome and overview.intended_outcome.description:
        overall_outcome = overview.intended_outcome.description
    else:
        overall_outcome = "; ".join(outcome_items)
    return BlueprintOverview(
        project_id=project_id,
        blueprint_id=published["id"],
        version=int(published["blueprint_version"]),
        status="approved",
        project_name=project["name"],
        project_summary=business_problem,
        business_objective=objectives or overall_outcome,
        work_areas=work_areas,
        assignments=assignments,
        overall_expected_outcome=overall_outcome,
        release_id=release_id,
        schema_version=published.get("schema_version"),
    )
