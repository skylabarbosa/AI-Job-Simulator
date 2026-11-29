from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import ValidationError

from app.schemas.project_blueprints import ProjectBlueprintContent
from app.services.blueprint_review_service import get_learner_published_blueprint
from app.services.runtime_access import require_active_published_project


LearnerClientIntent = Literal[
    "clarification",
    "task",
    "dependency",
    "requirement",
    "scope",
    "submission",
    "general",
    "unauthorized_change",
]


def _maybe_single(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", response)
    if isinstance(data, list):
        return data[0] if data else None
    return data if isinstance(data, dict) else None


def classify_learner_client_intent(question: str) -> LearnerClientIntent:
    text = question.casefold()
    if any(word in text for word in (
        "approve this", "approve the", "approve a", "approval authority", "approve my", "change scope",
        "modify the", "change the requirement", "publish this",
        "edit the blueprint", "alter the task", "assign me",
    )):
        return "unauthorized_change"
    if any(word in text for word in ("depend", "prerequisite", "blocked by")):
        return "dependency"
    if any(word in text for word in ("requirement", "acceptance", "criteria")):
        return "requirement"
    if any(word in text for word in ("scope", "included", "excluded", "out of scope")):
        return "scope"
    if any(word in text for word in ("submission", "submitted", "evaluation", "score")):
        return "submission"
    if any(word in text for word in ("task", "deliverable", "what should i")):
        return "task"
    if any(word in text for word in ("clarify", "what do you mean", "ambiguous")):
        return "clarification"
    return "general"


def _project_objectives(content: ProjectBlueprintContent) -> list[str]:
    return [
        item.description
        for item in content.overview.objectives
        if item.description.strip()
    ]


def _scope_summary(content: ProjectBlueprintContent) -> tuple[list[str], list[str]]:
    included_ids = set(content.scope.included_requirement_ids)
    included = [
        requirement.description
        for requirement in content.functional_requirements + content.non_functional_requirements
        if requirement.id in included_ids
    ]
    included.extend(
        exclusion
        for exclusion in content.scope.explicit_exclusions
        if exclusion.strip()
    )
    excluded = [
        item.description
        for item in content.scope.excluded_requirements
        if item.description.strip()
    ]
    return included[:12], excluded[:12]


def resolve_active_project_release(
    client: Any,
    *,
    project_id: UUID,
    release_id: UUID | None = None,
) -> tuple[dict[str, Any], dict[str, Any], ProjectBlueprintContent]:
    project = require_active_published_project(client, project_id)
    active_release_id = project.get("published_release_id")
    if not active_release_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active published project release is available",
        )
    if release_id is not None and str(release_id) != str(active_release_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The supplied release is not the active published release",
        )

    published = get_learner_published_blueprint(client, project_id=project_id)
    if str(published.get("release_id")) != str(active_release_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published release provenance is inconsistent",
        )
    try:
        content = ProjectBlueprintContent.model_validate(published.get("content"))
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The published blueprint content is unavailable or invalid",
        ) from error
    return project, published, content


def resolve_project_task(
    client: Any,
    *,
    project_id: UUID,
    release_id: UUID,
    task_id: UUID | None,
) -> dict[str, Any] | None:
    if task_id is None:
        return None
    row = _maybe_single(
        client.table("tasks")
        .select(
            "id, project_id, release_id, source_blueprint_task_id, title, "
            "description, expected_outcome, status, source_task_status"
        )
        .eq("id", str(task_id))
        .eq("project_id", str(project_id))
        .eq("release_id", str(release_id))
        .eq("status", "active")
        .maybe_single()
        .execute()
    )
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The task is not available in the exact published release",
        )
    return row


def build_concise_learner_client_context(
    *,
    project: dict[str, Any],
    published: dict[str, Any],
    content: ProjectBlueprintContent,
    release_id: UUID,
    runtime_task: dict[str, Any] | None,
) -> dict[str, Any]:
    included, excluded = _scope_summary(content)
    selected_task = None
    if runtime_task:
        blueprint_task = next(
            (
                item for item in content.tasks
                if str(item.id) == str(runtime_task.get("source_blueprint_task_id"))
            ),
            None,
        )
        if blueprint_task is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The published task does not match the runtime release",
            )
        runtime_status = str(runtime_task.get("source_task_status") or "")
        status_value = (
            runtime_status
            if runtime_status in {"planned", "ready", "blocked", "in_progress", "completed"}
            else "ready"
        )
        selected_task = {
            "task_id": str(runtime_task["id"]),
            "title": blueprint_task.title,
            "objective": blueprint_task.objective,
            "status": status_value,
        }

    stakeholder_text = (
        content.overview.stakeholders_and_users[0].description
        if content.overview.stakeholders_and_users
        else "Project stakeholder"
    )
    return {
        "project": {
            "project_id": str(project["id"]),
            "project_name": str(project.get("name") or content.project.name),
            "release_id": str(release_id),
            "blueprint_id": str(published["id"]),
            "blueprint_version": int(published["blueprint_version"]),
            "content_hash": published.get("content_hash"),
            "approved_summary": (
                content.overview.business_problem.description
                if content.overview.business_problem
                else content.overview.intended_outcome.description
                if content.overview.intended_outcome
                else "The approved project summary is unavailable."
            ),
            "objectives": _project_objectives(content),
            "included_scope": included,
            "excluded_scope": excluded,
            "selected_task": selected_task,
            "persona": (
                f"Simulated business stakeholder: {stakeholder_text}"
                if stakeholder_text != "Project stakeholder"
                else "Simulated project stakeholder"
            ),
            "authority_statement": (
                "Only this exact published approved baseline is authoritative."
            ),
        }
    }


def build_relevant_detail_context(
    *,
    client: Any,
    learner_id: str,
    question: str,
    project_id: UUID,
    release_id: UUID,
    runtime_task: dict[str, Any] | None,
    content: ProjectBlueprintContent,
) -> dict[str, Any]:
    intent = classify_learner_client_intent(question)
    result: dict[str, Any] = {
        "retrieval_intent": intent,
        "excluded_private_context": [
            "business_chat",
            "project_manager_chat",
            "draft_blueprints",
            "teammate_identity",
            "teammate_workload",
            "teammate_assignments",
        ],
    }

    if intent in {"unauthorized_change"}:
        result["action_policy"] = (
            "The learner is requesting an unapproved project mutation. "
            "Do not perform or imply approval."
        )
        return result

    if intent in {"task", "clarification", "requirement", "dependency"} and runtime_task:
        task_id = str(runtime_task["id"])
        blueprint_task = next(
            item for item in content.tasks
            if str(item.id) == str(runtime_task.get("source_blueprint_task_id"))
        )
        result["task_detail"] = {
            "task_id": task_id,
            "title": blueprint_task.title,
            "description": runtime_task.get("description") or blueprint_task.description,
            "objective": blueprint_task.objective,
            "expected_output": blueprint_task.expected_output,
            "deliverables": [
                {
                    "id": str(deliverable.id),
                    "description": deliverable.description,
                    "format_type": deliverable.format_type,
                }
                for deliverable in content.deliverables
                if task_id in {
                    str(runtime_id)
                    for runtime_id in deliverable.task_ids
                } or str(blueprint_task.id) in {
                    str(blueprint_id) for blueprint_id in deliverable.task_ids
                }
            ],
            "acceptance_criteria": [
                {
                    "id": criterion.id,
                    "description": criterion.description,
                }
                for criterion in content.acceptance_criteria
                if criterion.task_id == blueprint_task.id
            ],
            "requirements": [
                {
                    "id": requirement.id,
                    "description": requirement.description,
                    "category": requirement.category,
                }
                for requirement in content.functional_requirements + content.non_functional_requirements
                if requirement.id in blueprint_task.requirement_ids
            ],
        }

    if intent == "dependency" and runtime_task:
        result["dependencies"] = [
            {
                "source_task_id": str(dependency.source_task_id),
                "prerequisite_task_id": str(dependency.prerequisite_task_id),
                "dependency_type": dependency.dependency_type,
            }
            for dependency in content.dependencies
            if dependency.source_task_id == next(
                item.id for item in content.tasks
                if str(item.id) == str(runtime_task.get("source_blueprint_task_id"))
            )
        ]

    if intent == "scope":
        included, excluded = _scope_summary(content)
        result["scope"] = {"included": included, "excluded": excluded}
        result["requirements"] = [
            {
                "id": requirement.id,
                "description": requirement.description,
                "category": requirement.category,
            }
            for requirement in content.functional_requirements + content.non_functional_requirements
        ]

    if intent == "submission" and runtime_task:
        submissions = (
            client.table("submissions")
            .select("id, status, attempt_number")
            .eq("learner_id", learner_id)
            .eq("project_id", str(project_id))
            .eq("task_id", str(runtime_task["id"]))
            .execute()
            .data
            or []
        )
        submission_ids = [str(row["id"]) for row in submissions]
        evaluations = (
            client.table("evaluations")
            .select("submission_id, status, deterministic_result, ai_result")
            .in_("submission_id", submission_ids)
            .execute()
            .data
            or []
        ) if submission_ids else []
        result["learner_submission_facts"] = {
            "submission_count": len(submissions),
            "evaluation_count": len(evaluations),
            "facts_only": [
                {
                    "submission_id": str(row["id"]),
                    "status": row.get("status"),
                    "attempt_number": row.get("attempt_number"),
                }
                for row in submissions
            ],
        }

    return result
