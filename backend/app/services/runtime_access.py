from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError


def require_active_published_project(client: Any, project_id: UUID) -> dict[str, Any]:
    project = (
        client.table("projects")
        .select("id, name, status, published_release_id")
        .eq("id", str(project_id))
        .eq("status", "active")
        .maybe_single()
        .execute()
    ).data
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found or not yet published",
        )

    release_id = project.get("published_release_id")
    if not release_id:
        legacy = (
            client.table("project_blueprints")
            .select("id")
            .eq("project_id", str(project_id))
            .eq("status", "approved")
            .limit(1)
            .execute()
        ).data
        if not legacy:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project does not have an eligible published release",
            )
        return project

    release = (
        client.table("project_releases")
        .select("id, project_id, blueprint_id, source_blueprint_version_id, source_publication_id, source_content_hash, status")
        .eq("id", str(release_id))
        .eq("project_id", str(project_id))
        .maybe_single()
        .execute()
    ).data
    if not release or release.get("status") != "published":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project does not have an eligible published release",
        )

    if release.get("source_blueprint_version_id"):
        try:
            published_blueprint = client.rpc(
                "get_current_published_project_blueprint",
                {"p_project_id": str(project_id)},
            ).execute().data
        except APIError as error:
            if error.code == "P0002":
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="No current approved blueprint is available for this release",
                ) from error
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Published release eligibility could not be verified",
            ) from error
        if (
            not isinstance(published_blueprint, dict)
            or str(published_blueprint.get("release_id")) != str(release["id"])
            or str(published_blueprint.get("id"))
            != str(release["source_blueprint_version_id"])
            or published_blueprint.get("content_hash")
            != release.get("source_content_hash")
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Published project release provenance is invalid",
            )
        project["blueprint_version"] = published_blueprint.get("blueprint_version")
        return project

    legacy = (
        client.table("project_blueprints")
        .select("id")
        .eq("id", str(release.get("blueprint_id")))
        .eq("project_id", str(project_id))
        .eq("status", "approved")
        .maybe_single()
        .execute()
    ).data
    if not legacy:
        raise HTTPException(status_code=404, detail="Published legacy release is unavailable")
    return project


def load_active_task_for_release(
    client: Any,
    *,
    project_id: UUID,
    task_id: UUID,
    release_id: str | None,
) -> dict[str, Any]:
    query = (
        client.table("tasks")
        .select(
            "id, project_id, release_id, module_id, title, description, instructions, "
            "task_type, difficulty, expected_outcome, reference_solution, status"
        )
        .eq("id", str(task_id))
        .eq("project_id", str(project_id))
        .eq("status", "active")
    )
    query = query.eq("release_id", release_id) if release_id else query.is_("release_id", "null")
    task = query.maybe_single().execute().data
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found in this project release",
        )
    if not task.get("module_id"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Task is not assigned to a work area",
        )
    module_query = (
        client.table("modules")
        .select("id, name, release_id")
        .eq("id", str(task["module_id"]))
        .eq("project_id", str(project_id))
        .eq("status", "active")
    )
    module_query = module_query.eq("release_id", release_id) if release_id else module_query.is_("release_id", "null")
    module = module_query.maybe_single().execute().data
    if not module:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Task work area is not active in this release",
        )
    task["module_name"] = module["name"]
    task["required_outputs"] = []
    task["acceptance_criteria"] = []
    if release_id:
        criteria = (
            client.table("project_release_acceptance_criteria")
            .select("description")
            .eq("release_id", release_id)
            .eq("task_id", str(task_id))
            .execute()
        ).data or []
        task["acceptance_criteria"] = [item["description"] for item in criteria]

        links = (
            client.table("project_release_deliverable_tasks")
            .select("deliverable_id")
            .eq("release_id", release_id)
            .eq("task_id", str(task_id))
            .execute()
        ).data or []
        deliverable_ids = list({str(item["deliverable_id"]) for item in links})
        if deliverable_ids:
            deliverables = (
                client.table("project_release_deliverables")
                .select("description")
                .eq("release_id", release_id)
                .in_("id", deliverable_ids)
                .execute()
            ).data or []
            task["required_outputs"] = [item["description"] for item in deliverables]
    return task


def require_completed_prerequisites(
    client: Any,
    *,
    learner_id: str,
    task_id: UUID,
    release_id: str | None,
) -> None:
    if not release_id:
        return
    dependencies = (
        client.table("task_dependencies")
        .select("prerequisite_task_id")
        .eq("release_id", release_id)
        .eq("task_id", str(task_id))
        .execute()
    ).data or []
    prerequisite_ids = list({str(item["prerequisite_task_id"]) for item in dependencies})
    if not prerequisite_ids:
        return

    submissions = (
        client.table("submissions")
        .select("id, task_id")
        .eq("learner_id", learner_id)
        .eq("status", "submitted")
        .in_("task_id", prerequisite_ids)
        .execute()
    ).data or []
    submission_ids = [str(item["id"]) for item in submissions]
    evaluations = (
        client.table("evaluations")
        .select("submission_id, status, deterministic_result, ai_result")
        .in_("submission_id", submission_ids)
        .execute()
    ).data or [] if submission_ids else []
    passed_submission_ids = set()
    for evaluation in evaluations:
        payload = evaluation.get("ai_result") or evaluation.get("deterministic_result") or {}
        if evaluation.get("status") == "completed" and payload.get("status") == "passed":
            passed_submission_ids.add(str(evaluation["submission_id"]))
    passed_task_ids = {
        str(submission["task_id"])
        for submission in submissions
        if str(submission["id"]) in passed_submission_ids
    }
    remaining = [item for item in prerequisite_ids if item not in passed_task_ids]
    if remaining:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Complete the task prerequisites before starting this task",
        )


def assert_learner_runtime_is_available(user_client: Any, project_id: UUID) -> None:
    project = (
        user_client.table("projects")
        .select("id, status, published_release_id")
        .eq("id", str(project_id))
        .eq("status", "active")
        .maybe_single()
        .execute()
    ).data
    if not project:
        raise HTTPException(status_code=404, detail="Published project release not found")
    if not project.get("published_release_id"):
        legacy = (
            user_client.table("project_blueprints")
            .select("id")
            .eq("project_id", str(project_id))
            .eq("status", "approved")
            .limit(1)
            .execute()
        ).data
        if legacy:
            return
        raise HTTPException(status_code=404, detail="Published project release not found")
    release = (
        user_client.table("project_releases")
        .select("id, blueprint_id, source_blueprint_version_id, status")
        .eq("id", str(project["published_release_id"]))
        .eq("project_id", str(project_id))
        .eq("status", "published")
        .maybe_single()
        .execute()
    ).data
    if not release:
        raise HTTPException(status_code=404, detail="Published project release not found")
    if release.get("source_blueprint_version_id"):
        try:
            response = user_client.rpc(
                "get_current_published_project_blueprint",
                {"p_project_id": str(project_id)},
            ).execute()
        except APIError as error:
            if error.code == "P0002":
                raise HTTPException(
                    status_code=404,
                    detail="No current approved blueprint is available for this release",
                ) from error
            raise HTTPException(
                status_code=503,
                detail="Published release eligibility could not be verified",
            ) from error
        if not isinstance(response.data, dict) or str(response.data.get("release_id")) != str(release["id"]):
            raise HTTPException(status_code=404, detail="Published project release not found")
    elif not release.get("blueprint_id"):
        raise HTTPException(status_code=404, detail="Published project release has no source blueprint")
