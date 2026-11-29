"""Simulation service — creates or resumes a learner simulation.

Architecture note:
  STATIC DEFINITION TABLES: projects, project_blueprints, modules, tasks
  RUNTIME TABLES:            simulations, submissions, evaluations, user_skills

A simulation is a learner's work session for a project.  Each learner gets
their own simulation row; two learners working on the same project/task
always produce two distinct simulation records.

Gemini/LLM calls: ZERO — this module never calls any LLM.
"""

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.db.client import get_supabase_client
from app.schemas.simulations import SimulationContext
from app.services.runtime_access import (
    load_active_task_for_release,
    require_active_published_project,
    require_completed_prerequisites,
)


def _require_active_project_with_blueprint(client, project_id: UUID) -> dict:
    """Verify the project is published (active) and has an approved blueprint.

    Returns the project record on success; raises HTTPException otherwise.
    """
    return require_active_published_project(client, project_id)


def _require_task_in_project(
    client, task_id: UUID, project_id: UUID, project: dict, release_id: str | None
) -> dict:
    """Verify the task belongs to the project and is active.

    Also verifies the task belongs to a valid (active) module in that project.
    Returns the task record on success; raises HTTPException otherwise.
    """
    return load_active_task_for_release(
        client,
        project_id=project_id,
        task_id=task_id,
        release_id=release_id,
    )


def _build_context(
    *,
    simulation: dict,
    project: dict,
    task: dict,
    task_id: UUID,
    activity_state: str,
) -> SimulationContext:
    return SimulationContext(
        simulation_id=simulation["id"],
        project_id=simulation["project_id"],
        project_name=project["name"],
        task_id=task_id,
        task_title=task["title"],
        task_description=task.get("description"),
        task_instructions=task.get("instructions"),
        task_expected_outcome=task.get("expected_outcome"),
        task_type=task["task_type"],
        task_difficulty=task["difficulty"],
        module_id=task["module_id"],
        module_name=task["module_name"],
        status=simulation["status"],
        started_at=simulation["started_at"],
        activity_state=activity_state,
        release_id=task.get("release_id"),
        blueprint_version=task.get("blueprint_version"),
        required_outputs=task.get("required_outputs", []),
        acceptance_criteria=task.get("acceptance_criteria", []),
    )


def start_or_resume_simulation(
    *,
    learner_id: str,
    project_id: UUID,
    task_id: UUID,
    authenticated_client: Any | None = None,
) -> SimulationContext:
    """Start a new simulation or resume the existing active one for this learner+project.

    Security invariants (enforced here AND by database RLS):
      - learner_id always comes from the authentication context, never from the
        request body.
      - Only learners with role='learner' can reach this service (enforced by
        the router dependency before calling this function).
      - RLS on simulations table enforces learner_id = auth.uid() for insert/update.

    Idempotency:
      - If an 'active' simulation already exists for this learner+project, it is
        reused and current_task_id is updated to the requested task.
      - Only one insert per learner+project pair in 'active' status at a time.

    Gemini/LLM calls: ZERO.
    """
    client = (
        authenticated_client
        if authenticated_client is not None
        else get_supabase_client()
    )

    # 1. Verify the current runtime release and preserve an active simulation's release.
    project = _require_active_project_with_blueprint(client, project_id)

    # 2. Find an existing active/resumable simulation for this learner+project.
    existing_resp = (
        client.table("simulations")
        .select("id, learner_id, project_id, current_task_id, release_id, status, started_at")
        .eq("learner_id", learner_id)
        .eq("project_id", str(project_id))
        .in_("status", ["active", "paused"])
        .order("started_at", desc=True)
        .limit(1)
        .execute()
    )

    simulation_record = existing_resp.data[0] if existing_resp.data else None
    target_release_id = (
        str(simulation_record["release_id"])
        if simulation_record and simulation_record.get("release_id")
        else None
    )
    if simulation_record and not target_release_id and simulation_record.get("current_task_id"):
        previous_task = (
            client.table("tasks")
            .select("release_id")
            .eq("id", str(simulation_record["current_task_id"]))
            .maybe_single()
            .execute()
        ).data
        if previous_task and previous_task.get("release_id"):
            target_release_id = str(previous_task["release_id"])
    if not target_release_id and project.get("published_release_id"):
        target_release_id = str(project["published_release_id"])

    # 3. Load a task only from the release locked to this simulation.
    task = _require_task_in_project(client, task_id, project_id, project, target_release_id)
    if target_release_id and project.get("blueprint_version") is not None:
        task["blueprint_version"] = project["blueprint_version"]
    require_completed_prerequisites(
        client,
        learner_id=learner_id,
        task_id=task_id,
        release_id=target_release_id,
    )

    # 4. Resume the release already pinned to the simulation.
    if simulation_record:
        # Resume: update current_task_id to the newly requested task.
        update_resp = (
            client.table("simulations")
            .update({
                "current_task_id": str(task_id),
                "status": "active",
                "release_id": target_release_id,
            })
            .eq("id", simulation_record["id"])
            .eq("learner_id", learner_id)
            .execute()
        )
        row = update_resp.data[0] if update_resp.data else simulation_record
        return _build_context(
            simulation=row,
            project=project,
            task=task,
            task_id=task_id,
            activity_state="resumed",
        )

    # 5. No resumable simulation — create one pinned to the current release.
    try:
        insert_resp = (
            client.table("simulations")
            .insert(
                {
                    "learner_id": learner_id,
                    "project_id": str(project_id),
                    "current_task_id": str(task_id),
                    "release_id": target_release_id,
                    "status": "active",
                }
            )
            .execute()
        )
    except Exception as error:
        # The partial unique index closes the race between the lookup and
        # insert. Recover the concurrent winner as an idempotent resume.
        existing_resp = (
            client.table("simulations")
            .select("id, learner_id, project_id, status, started_at")
            .eq("learner_id", learner_id)
            .eq("project_id", str(project_id))
            .in_("status", ["active", "paused"])
            .order("started_at", desc=True)
            .limit(1)
            .execute()
        )
        if not existing_resp.data:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to create simulation session",
            ) from error
        sim = existing_resp.data[0]
        update_resp = (
            client.table("simulations")
            .update({"current_task_id": str(task_id), "status": "active"})
            .eq("id", sim["id"])
            .eq("learner_id", learner_id)
            .execute()
        )
        row = update_resp.data[0] if update_resp.data else sim
        return _build_context(
            simulation=row,
            project=project,
            task=task,
            task_id=task_id,
            activity_state="resumed",
        )
    if not insert_resp.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create simulation session",
        )

    row = insert_resp.data[0]
    return _build_context(
        simulation=row,
        project=project,
        task=task,
        task_id=task_id,
        activity_state="started",
    )
