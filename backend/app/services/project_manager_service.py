from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import ValidationError
from postgrest.exceptions import APIError

from app.prompts.project_manager import (
    PROJECT_MANAGER_SYSTEM_INSTRUCTION,
    build_project_manager_prompt,
)
from app.schemas.project_blueprints import ProjectBlueprintContent
from app.schemas.project_manager import (
    ProjectManagerAllocationRecommendation,
    ProjectManagerAnswer,
    ProjectManagerCoordinationAlert,
    ProjectManagerContext,
    ProjectManagerDependency,
    ProjectManagerDependencyImpact,
    ProjectManagerHealthAssessment,
    ProjectManagerMemberWorkload,
    ProjectManagerMonitoring,
    ProjectManagerModule,
    ProjectManagerPhase1C,
    ProjectManagerPriorityRecommendation,
    ProjectManagerRequirementChange,
    ProjectManagerRequirementImpact,
    ProjectManagerSkillMatch,
    ProjectManagerStatusCounts,
    ProjectManagerTask,
    ProjectManagerTaskRisk,
)
from app.services.blueprint_review_service import get_learner_published_blueprint
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    get_llm_provider,
    parse_json,
)
from app.services.project_manager_context_builder import (
    build_project_manager_intelligence_context,
)


def _query_rows(query: Any) -> list[dict[str, Any]]:
    return query.execute().data or []


def _project_status(client: Any, project_id: UUID, release_id: str) -> dict[str, Any]:
    project = (
        client.table("projects")
        .select("id, name, status, published_release_id")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    ).data
    if (
        not project
        or project.get("status") != "active"
        or str(project.get("published_release_id")) != release_id
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Published project release not found",
        )
    return project


def _completed_task_ids(
    submissions: list[dict[str, Any]],
    evaluations: list[dict[str, Any]],
) -> set[str]:
    submission_task = {
        str(row["id"]): str(row["task_id"])
        for row in submissions
        if row.get("status") == "submitted" and row.get("id") and row.get("task_id")
    }
    completed: set[str] = set()
    for evaluation in evaluations:
        if evaluation.get("status") != "completed":
            continue
        payload = evaluation.get("ai_result") or evaluation.get("deterministic_result") or {}
        submission_id = str(evaluation.get("submission_id") or "")
        if (
            isinstance(payload, dict)
            and payload.get("status") == "passed"
            and submission_id in submission_task
        ):
            completed.add(submission_task[submission_id])
    return completed


def _expected_dependencies(
    content: ProjectBlueprintContent,
    task_id_by_blueprint_id: dict[str, str],
) -> set[tuple[str, str, str]]:
    expected: set[tuple[str, str, str]] = set()
    for dependency in content.dependencies:
        task_id = task_id_by_blueprint_id.get(str(dependency.source_task_id))
        prerequisite_id = task_id_by_blueprint_id.get(str(dependency.prerequisite_task_id))
        if not task_id or not prerequisite_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Published blueprint dependencies do not match the runtime release",
            )
        expected.add((task_id, prerequisite_id, dependency.dependency_type))
    return expected


def analyze_project_tasks(
    *,
    content: ProjectBlueprintContent,
    task_rows: list[dict[str, Any]],
    task_id_by_blueprint_id: dict[str, str],
    module_id_by_blueprint_id: dict[str, str],
    dependency_rows: list[dict[str, Any]],
    simulations: list[dict[str, Any]],
    submissions: list[dict[str, Any]],
    evaluations: list[dict[str, Any]],
    deliverable_text_by_task: dict[str, list[str]],
    criteria_by_task: dict[str, list[str]],
) -> tuple[list[ProjectManagerTask], dict[str, int]]:
    actual_dependencies = {
        (
            str(row["task_id"]),
            str(row["prerequisite_task_id"]),
            str(row["dependency_type"]),
        )
        for row in dependency_rows
    }
    if actual_dependencies != _expected_dependencies(content, task_id_by_blueprint_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published blueprint dependencies do not match the runtime release",
        )

    completed_ids = _completed_task_ids(submissions, evaluations)
    submission_ids_by_task: dict[str, set[str]] = {}
    for submission in submissions:
        if submission.get("id") and submission.get("task_id"):
            submission_ids_by_task.setdefault(str(submission["task_id"]), set()).add(
                str(submission["id"])
            )
    evaluations_by_submission: dict[str, list[dict[str, Any]]] = {}
    for evaluation in evaluations:
        if evaluation.get("submission_id"):
            evaluations_by_submission.setdefault(
                str(evaluation["submission_id"]), []
            ).append(evaluation)
    activity_ids = {
        str(row["task_id"])
        for row in submissions
        if row.get("task_id")
    }
    activity_ids.update(
        str(row["current_task_id"])
        for row in simulations
        if row.get("status") in {"active", "paused"} and row.get("current_task_id")
    )
    module_by_runtime_id = {
        str(module_id_by_blueprint_id[str(module.id)]): module
        for module in content.modules
    }
    task_title_by_runtime_id = {
        task_id_by_blueprint_id[str(task.id)]: task.title
        for task in content.tasks
    }
    dependencies_by_task: dict[str, list[ProjectManagerDependency]] = {}
    for dependency in dependency_rows:
        prerequisite_id = str(dependency["prerequisite_task_id"])
        dependencies_by_task.setdefault(str(dependency["task_id"]), []).append(
            ProjectManagerDependency(
                task_id=UUID(prerequisite_id),
                title=task_title_by_runtime_id[prerequisite_id],
                dependency_type=dependency["dependency_type"],
                completed=prerequisite_id in completed_ids,
            )
        )

    runtime_task_by_blueprint_id = {
        str(row["source_blueprint_task_id"]): row for row in task_rows
    }
    counts = {"pending": 0, "in_progress": 0, "blocked": 0, "completed": 0}
    project_tasks: list[ProjectManagerTask] = []
    for blueprint_task in content.tasks:
        runtime_task_id = task_id_by_blueprint_id[str(blueprint_task.id)]
        runtime_task = runtime_task_by_blueprint_id[str(blueprint_task.id)]
        task_dependencies = dependencies_by_task.get(runtime_task_id, [])
        incomplete_dependencies = [
            item for item in task_dependencies if not item.completed
        ]
        if runtime_task_id in completed_ids:
            task_status = "completed"
        elif incomplete_dependencies:
            task_status = "blocked"
        elif runtime_task_id in activity_ids:
            task_status = "in_progress"
        else:
            task_status = "pending"
        counts[task_status] += 1
        module = module_by_runtime_id.get(str(runtime_task.get("module_id") or ""))
        task_submission_ids = submission_ids_by_task.get(runtime_task_id, set())
        task_evaluations = [
            evaluation
            for submission_id in task_submission_ids
            for evaluation in evaluations_by_submission.get(submission_id, [])
        ]
        completed_evaluations = [
            evaluation
            for evaluation in task_evaluations
            if evaluation.get("status") == "completed"
        ]
        project_tasks.append(
            ProjectManagerTask(
                task_id=UUID(runtime_task_id),
                title=blueprint_task.title,
                description=blueprint_task.description,
                objective=blueprint_task.objective,
                module_name=module.name if module else None,
                status=task_status,
                submission_count=len(task_submission_ids),
                evaluation_count=len(task_evaluations),
                passed_evaluation_count=sum(
                    1
                    for evaluation in completed_evaluations
                    if isinstance(
                        evaluation.get("ai_result")
                        or evaluation.get("deterministic_result"),
                        dict,
                    )
                    and (
                        evaluation.get("ai_result")
                        or evaluation.get("deterministic_result")
                    ).get("status") == "passed"
                ),
                failed_evaluation_count=sum(
                    1
                    for evaluation in completed_evaluations
                    if isinstance(
                        evaluation.get("ai_result")
                        or evaluation.get("deterministic_result"),
                        dict,
                    )
                    and (
                        evaluation.get("ai_result")
                        or evaluation.get("deterministic_result")
                    ).get("status") == "failed"
                ),
                dependencies=task_dependencies,
                incomplete_dependencies=incomplete_dependencies,
                deliverables=deliverable_text_by_task.get(runtime_task_id, []),
                acceptance_criteria=criteria_by_task.get(runtime_task_id, []),
                required_skills=blueprint_task.required_skills,
                complexity=blueprint_task.complexity,
                source_status=blueprint_task.status,
            )
        )
    return project_tasks, counts


def _complexity_weight(complexity: str | None) -> float:
    return {"low": 1.0, "medium": 2.0, "high": 3.0}.get(complexity or "", 1.0)


def build_phase_1b_recommendations(
    *,
    learner_id: str,
    tasks: list[ProjectManagerTask],
    skill_rows: list[dict[str, Any]],
    skill_names: dict[str, str],
) -> tuple[
    list[ProjectManagerMemberWorkload],
    list[ProjectManagerAllocationRecommendation],
    list[ProjectManagerPriorityRecommendation],
    list[ProjectManagerCoordinationAlert],
]:
    evidence_by_competency = {
        str(row["competency_id"]): row
        for row in skill_rows
        if row.get("competency_id")
    }
    evidence_by_concept = {
        str(row["concept_id"]): row
        for row in skill_rows
        if row.get("concept_id")
    }
    evidence_by_name: dict[str, dict[str, Any]] = {}
    for skill_id, name in skill_names.items():
        evidence = evidence_by_competency.get(skill_id) or evidence_by_concept.get(skill_id)
        if evidence:
            evidence_by_name[name.casefold()] = evidence

    allocation: list[ProjectManagerAllocationRecommendation] = []
    for task in tasks:
        if task.status == "completed":
            continue
        matches: list[ProjectManagerSkillMatch] = []
        matched_score = 0.0
        for skill_name in task.required_skills:
            evidence = evidence_by_name.get(skill_name.casefold())
            if evidence is None:
                matches.append(ProjectManagerSkillMatch(
                    skill_name=skill_name,
                    evidence_status="missing",
                    reason=f"No learner skill record was found for {skill_name}.",
                ))
            else:
                level = str(evidence.get("level") or "unknown")
                score = float(evidence.get("current_score") or 0)
                demonstrated = level in {"proficient", "advanced"}
                status = "demonstrated" if demonstrated else "recorded"
                if demonstrated:
                    matched_score += 1.0
                elif score > 0:
                    matched_score += 0.5
                matches.append(ProjectManagerSkillMatch(
                    skill_name=skill_name,
                    evidence_status=status,
                    level=level,
                    score=score,
                    reason=(
                        f"Persisted evidence records {skill_name} at {level} "
                        f"with score {score:g}."
                        if demonstrated
                        else f"A persisted skill record exists for {skill_name} "
                        f"at {level} (score {score:g}); demonstrated proficiency is unconfirmed."
                    ),
                ))

        required_count = len(task.required_skills)
        match_ratio = matched_score / required_count if required_count else 0.0
        match_percent = round(match_ratio * 100, 2)
        if not required_count:
            confidence = "insufficient"
            limitations = ["The task has no persisted required-skill list."]
        elif not matches or all(match.evidence_status == "missing" for match in matches):
            confidence = "insufficient"
            limitations = ["No learner skill evidence is available for the task's required skills."]
        elif match_ratio >= 0.75:
            confidence = "high"
            limitations = []
        elif match_ratio >= 0.35:
            confidence = "medium"
            limitations = ["Some required skills lack demonstrated evidence."]
        else:
            confidence = "low"
            limitations = ["Required-skill evidence is limited or below demonstrated proficiency."]
        reasons = [
            f"Provisional skill match is {match_percent}% based only on persisted learner skill records.",
            "This is a recommendation, not an assignment; no assignment table or team roster is available.",
        ]
        allocation.append(ProjectManagerAllocationRecommendation(
            task_id=task.task_id,
            title=task.title,
            status=task.status,
            learner_id=UUID(learner_id),
            match_score=match_percent,
            confidence=confidence,
            reasons=reasons,
            skill_matches=matches,
            evidence_limitations=limitations,
        ))

    active_tasks = [task for task in tasks if task.status in {"pending", "in_progress", "blocked"}]
    completed_tasks = [task for task in tasks if task.status == "completed"]
    blocked_tasks = [task for task in tasks if task.status == "blocked"]
    weighted = sum(
        _complexity_weight(task.complexity)
        for task in active_tasks
        if task.status != "blocked"
    ) + sum(0.5 * _complexity_weight(task.complexity) for task in blocked_tasks)
    workload_reasons = [
        "No team roster or persisted task-assignment records are available.",
        "The workload view is limited to this authenticated learner's simulation and submission activity.",
    ]
    if any(task.complexity is None for task in active_tasks):
        workload_reasons.append("Some active tasks have no reliable complexity value.")
    team_workload = [ProjectManagerMemberWorkload(
        learner_id=UUID(learner_id),
        assigned_tasks=0,
        active_tasks=len(active_tasks),
        completed_tasks=len(completed_tasks),
        blocked_tasks=len(blocked_tasks),
        weighted_workload=round(weighted, 2),
        classification="insufficient_data",
        evidence_status="limited",
        reasons=workload_reasons,
    )]

    downstream_counts: dict[str, int] = {}
    task_by_id = {str(task.task_id): task for task in tasks}
    for task in tasks:
        for dependency in task.dependencies:
            downstream_counts[str(dependency.task_id)] = downstream_counts.get(str(dependency.task_id), 0) + 1
    remaining = [task for task in tasks if task.status != "completed"]
    remaining.sort(key=lambda task: (
        0 if task.status == "in_progress" else 1 if task.status == "pending" and not task.incomplete_dependencies else 2,
        -downstream_counts.get(str(task.task_id), 0),
        task.title.casefold(),
    ))
    priority: list[ProjectManagerPriorityRecommendation] = []
    for rank, task in enumerate(remaining, start=1):
        if task.status == "blocked":
            priority_label = "blocked"
            can_start = False
        elif task.status == "in_progress":
            priority_label = "immediate"
            can_start = True
        elif not task.incomplete_dependencies:
            priority_label = "immediate"
            can_start = True
        else:
            priority_label = "normal"
            can_start = False
        reasons = [f"Persisted task status is {task.status}."]
        if task.incomplete_dependencies:
            reasons.append(
                "Blocked by: "
                + ", ".join(dependency.title for dependency in task.incomplete_dependencies)
                + "."
            )
        downstream = downstream_counts.get(str(task.task_id), 0)
        if downstream:
            reasons.append(f"This task is a prerequisite for {downstream} other task(s).")
        if task.source_status:
            reasons.append(f"Published blueprint status is {task.source_status}.")
        if task.complexity:
            reasons.append(f"Published complexity is {task.complexity}.")
        priority.append(ProjectManagerPriorityRecommendation(
            task_id=task.task_id,
            title=task.title,
            rank=rank,
            priority=priority_label,
            can_start_now=can_start,
            blocking_task_ids=[dependency.task_id for dependency in task.incomplete_dependencies],
            reasons=reasons,
        ))

    alerts: list[ProjectManagerCoordinationAlert] = []
    uncompleted = [task for task in tasks if task.status != "completed"]
    if uncompleted:
        alerts.append(ProjectManagerCoordinationAlert(
            code="responsibility-data-unavailable",
            severity="warning",
            title="Task ownership cannot be verified",
            description=(
                "The current schema has no team roster or task-assignment records, "
                "so responsibility gaps and overlapping assignments cannot be determined."
            ),
            task_ids=[task.task_id for task in uncompleted],
            recommended_actions=[
                "Confirm task ownership in the existing project workflow before execution.",
                "Use skill-matching recommendations only as guidance.",
            ],
        ))
    blocked = [task for task in tasks if task.status == "blocked"]
    if blocked:
        alerts.append(ProjectManagerCoordinationAlert(
            code="dependency-blockers",
            severity="risk",
            title="Dependency blockers require coordination",
            description=(
                "One or more tasks are blocked by incomplete persisted prerequisites."
            ),
            task_ids=[task.task_id for task in blocked],
            recommended_actions=[
                "Coordinate completion of incomplete prerequisite tasks first.",
                "Do not start blocked tasks until their dependencies are complete.",
            ],
        ))
    return team_workload, allocation, priority, alerts
def _previous_published_blueprint(client: Any, project_id: UUID) -> dict[str, Any] | None:
    try:
        response = client.rpc(
            "get_previous_published_project_blueprint",
            {"p_project_id": str(project_id)},
        ).execute()
        return response.data if isinstance(response.data, dict) else None
    except (APIError, AttributeError, KeyError):
        # A missing RPC or access failure means the comparison is unavailable.
        # It must not be treated as an unchanged blueprint or a draft change.
        return None


def _requirements(content: ProjectBlueprintContent) -> dict[str, Any]:
    return {
        str(item.id): item
        for item in [
            *content.functional_requirements,
            *content.non_functional_requirements,
        ]
    }


def build_phase1c(
    *,
    client: Any,
    project_id: UUID,
    published: dict[str, Any],
    content: ProjectBlueprintContent,
    tasks: list[ProjectManagerTask],
    task_id_by_blueprint_id: dict[str, str],
    submissions: list[dict[str, Any]],
    evaluations: list[dict[str, Any]],
    dependency_rows: list[dict[str, Any]],
    deliverable_links: list[dict[str, Any]],
    deliverables: list[dict[str, Any]],
) -> ProjectManagerPhase1C:
    task_by_id = {str(task.task_id): task for task in tasks}

    risks: list[ProjectManagerTaskRisk] = []
    dependency_impacts: list[ProjectManagerDependencyImpact] = []
    recommended_actions: list[str] = []

    downstream: dict[str, set[str]] = {}
    for row in dependency_rows:
        downstream.setdefault(str(row["prerequisite_task_id"]), set()).add(str(row["task_id"]))
    for prerequisite_id, direct_ids in downstream.items():
        stack = list(direct_ids)
        affected: set[str] = set()
        while stack:
            task_id = stack.pop()
            if task_id in affected:
                continue
            affected.add(task_id)
            stack.extend(downstream.get(task_id, set()))
        prerequisite = task_by_id.get(prerequisite_id)
        if prerequisite and any(
            task_by_id[task_id].status != "completed"
            for task_id in affected
            if task_id in task_by_id
        ):
            dependency_impacts.append(ProjectManagerDependencyImpact(
                prerequisite_task_id=prerequisite.task_id,
                prerequisite_title=prerequisite.title,
                affected_task_ids=[
                    UUID(task_id) for task_id in sorted(affected) if task_id in task_by_id
                ],
                affected_task_titles=[
                    task_by_id[task_id].title
                    for task_id in sorted(affected)
                    if task_id in task_by_id
                ],
                unresolved=prerequisite.status != "completed",
                evidence=[
                    f"Persisted dependency data identifies {len(affected)} downstream task(s).",
                    f"Prerequisite status is {prerequisite.status}.",
                ],
            ))

    immediate_ids: set[str] = set()
    blocked_tasks = [task for task in tasks if task.status == "blocked"]
    for task in blocked_tasks:
        affected_ids = []
        stack = [str(task.task_id)]
        while stack:
            task_id = stack.pop()
            for downstream_id in downstream.get(task_id, set()):
                if downstream_id not in affected_ids:
                    affected_ids.append(downstream_id)
                    stack.append(downstream_id)
        evidence = [
            "The task has incomplete persisted dependencies.",
            "Incomplete dependencies: "
            + ", ".join(dependency.title for dependency in task.incomplete_dependencies)
            + ".",
        ]
        risks.append(ProjectManagerTaskRisk(
            task_id=task.task_id,
            title=task.title,
            risk_type="blocked_dependency",
            severity="risk",
            evidence=evidence,
            downstream_task_ids=[UUID(item) for item in affected_ids],
        ))
        immediate_ids.add(str(task.task_id))

    unresolved_items = [
        item for item in getattr(content, "risks_and_unresolved_items", [])
        if not getattr(item, "resolved", False)
    ]
    for item in unresolved_items:
        related_task_ids = [
            UUID(str(task_id))
            for task_id in item.related_task_ids
            if str(task_id) in task_by_id
        ]
        for task_id in related_task_ids:
            task = task_by_id[str(task_id)]
            risks.append(ProjectManagerTaskRisk(
                task_id=task.task_id,
                title=task.title,
                risk_type="unresolved_issue",
                severity="warning",
                evidence=[f"Published unresolved item: {item.description}"],
            ))
            immediate_ids.add(str(task.task_id))

    passed = sum(
        1
        for evaluation in evaluations
        if evaluation.get("status") == "completed"
        and isinstance(evaluation.get("ai_result") or evaluation.get("deterministic_result"), dict)
        and (
            (evaluation.get("ai_result") or evaluation.get("deterministic_result") or {}).get("status")
            == "passed"
        )
    )
    failed = sum(
        1
        for evaluation in evaluations
        if evaluation.get("status") == "completed"
        and isinstance(evaluation.get("ai_result") or evaluation.get("deterministic_result"), dict)
        and (
            (evaluation.get("ai_result") or evaluation.get("deterministic_result") or {}).get("status")
            == "failed"
        )
    )

    previous = _previous_published_blueprint(client, project_id)
    requirement_changes: list[ProjectManagerRequirementChange] = []
    missing_traceability: list[str] = []
    current_requirements = _requirements(content)

    requirement_status: Literal["changed", "unchanged", "unavailable"] = "unavailable"
    previous_version: int | None = None
    previous_published_at: str | None = None
    impact_explanation = (
        "No prior approved published blueprint is available to compare. "
        "This does not confirm that requirement changes occurred."
    )
    if previous:
        try:
            previous_content = ProjectBlueprintContent.model_validate(previous.get("content"))
        except ValidationError:
            previous_content = None
        if previous_content:
            previous_requirements = _requirements(previous_content)
            previous_version = int(previous.get("blueprint_version") or 0) or None
            previous_published_at = previous.get("published_at")
            current_ids = set(current_requirements)
            previous_ids = set(previous_requirements)
            for requirement_id in sorted(current_ids - previous_ids):
                requirement_changes.append(_requirement_change(
                    "added", requirement_id, current_requirements[requirement_id], None,
                    content, task_id_by_blueprint_id, deliverable_links, deliverables,
                ))
            for requirement_id in sorted(previous_ids - current_ids):
                requirement_changes.append(_requirement_change(
                    "removed", requirement_id, previous_requirements[requirement_id].description,
                    previous_requirements[requirement_id].description,
                    content, task_id_by_blueprint_id, deliverable_links, deliverables,
                ))
            for requirement_id in sorted(current_ids & previous_ids):
                previous_description = previous_requirements[requirement_id].description
                current_description = current_requirements[requirement_id].description
                if previous_description != current_description:
                    requirement_changes.append(_requirement_change(
                        "changed", requirement_id, current_description, previous_description,
                        content, task_id_by_blueprint_id, deliverable_links, deliverables,
                    ))
            for change in requirement_changes:
                if not change.affected_task_ids:
                    missing_traceability.append(
                        f"No persisted task traceability was found for requirement {change.requirement_id}."
                    )
                if not change.affected_deliverable_ids:
                    missing_traceability.append(
                        f"No persisted deliverable traceability was found for requirement {change.requirement_id}."
                    )
            requirement_status = "changed" if requirement_changes else "unchanged"
            impact_explanation = (
                f"Compared approved published blueprint v{previous_version} with "
                f"v{published['blueprint_version']} using persisted requirement IDs and descriptions."
                if previous_version
                else "Compared persisted approved published blueprint content."
            )

    critical_blockers = [
        f"{task.title}: incomplete dependencies"
        for task in blocked_tasks
    ]
    schedule_risks = (
        ["Known deadline data is unavailable; schedule risk cannot be determined."]
        if not tasks
        else ["Known deadline data is unavailable; no deadline-based overdue or approaching-deadline claim is made."]
    )
    dependency_risks = [
        f"{item.prerequisite_title} affects {len(item.affected_task_ids)} downstream task(s)."
        for item in dependency_impacts
        if item.unresolved
    ]
    coordination_risks = [
        "Team roster and task-assignment records are unavailable."
    ]
    if blocked_tasks:
        recommended_actions.append("Resolve the incomplete prerequisite dependencies, then review affected downstream priorities.")
    if unresolved_items:
        recommended_actions.append("Review the unresolved published issues and assign an existing owner through the current project workflow.")
    if requirement_changes:
        recommended_actions.append("Review deliverables and tasks linked to changed, added or removed requirements; do not modify them automatically.")
    if missing_traceability:
        recommended_actions.append("Restore requirement-to-task and requirement-to-deliverable traceability before approving downstream changes.")
    if not recommended_actions:
        recommended_actions.append("No corrective action is indicated by the available persisted evidence.")

    overall_status: Literal["healthy", "attention", "at_risk", "unavailable"]
    if blocked_tasks or unresolved_items or requirement_changes:
        overall_status = "at_risk"
    elif not tasks:
        overall_status = "unavailable"
    else:
        overall_status = "attention" if failed else "healthy"

    return ProjectManagerPhase1C(
        health=ProjectManagerHealthAssessment(
            overall_status=overall_status,
            summary=(
                f"{len(blocked_tasks)} blocked task(s), {len(unresolved_items)} unresolved published issue(s), "
                f"and {len(requirement_changes)} requirement change(s) across the available evidence."
            ),
            critical_blockers=critical_blockers,
            schedule_risks=schedule_risks,
            dependency_risks=dependency_risks,
            team_coordination_risks=coordination_risks,
            immediate_attention_task_ids=[UUID(task_id) for task_id in sorted(immediate_ids)],
        ),
        monitoring=ProjectManagerMonitoring(
            submission_count=len(submissions),
            evaluation_count=len(evaluations),
            passed_evaluation_count=passed,
            failed_evaluation_count=failed,
            deadline_data_available=False,
            assignment_data_available=False,
            submission_activity_available=bool(submissions or evaluations),
            evidence_limitations=[
                "The runtime does not persist task deadlines or expected completion dates.",
                "The runtime does not persist a team roster or task assignments.",
                "Repeated-delay analysis is unavailable without a persisted deadline and delay history.",
            ],
        ),
        risks=risks,
        overdue_tasks=[],
        at_risk_tasks=[UUID(task_id) for task_id in sorted(immediate_ids)],
        dependency_impacts=dependency_impacts,
        requirement_impact=ProjectManagerRequirementImpact(
            status=requirement_status,
            previous_version=previous_version,
            current_version=int(published["blueprint_version"]),
            previous_published_at=previous_published_at,
            current_published_at=published.get("published_at"),
            changes=requirement_changes,
            missing_traceability=missing_traceability,
            explanation=impact_explanation,
        ),
        recommended_actions=recommended_actions,
    )


def _requirement_change(
    change_type: Literal["added", "changed", "removed"],
    requirement_id: str,
    description: str,
    previous_description: str | None,
    content: ProjectBlueprintContent,
    task_id_by_blueprint_id: dict[str, str],
    deliverable_links: list[dict[str, Any]],
    deliverables: list[dict[str, Any]],
) -> ProjectManagerRequirementChange:
    affected_task_ids: list[UUID] = []
    affected_task_titles: list[str] = []
    affected_deliverable_ids: list[UUID] = []
    affected_deliverable_titles: list[str] = []

    for task in content.tasks:
        if requirement_id in task.requirement_ids:
            runtime_task_id = task_id_by_blueprint_id.get(str(task.id))
            if runtime_task_id:
                affected_task_ids.append(UUID(runtime_task_id))
            affected_task_titles.append(task.title)
    deliverable_by_id = {str(row["id"]): row for row in deliverables}
    for deliverable in content.deliverables:
        if requirement_id in deliverable.requirement_ids:
            runtime_id = next(
                (
                    str(row["id"])
                    for row in deliverables
                    if str(row.get("source_blueprint_deliverable_id")) == str(deliverable.id)
                ),
                None,
            )
            if runtime_id:
                affected_deliverable_ids.append(UUID(runtime_id))
                affected_deliverable_titles.append(deliverable.description)

    return ProjectManagerRequirementChange(
        change_type=change_type,
        requirement_id=requirement_id,
        description=description,
        previous_description=previous_description,
        affected_task_ids=affected_task_ids,
        affected_task_titles=affected_task_titles,
        affected_deliverable_ids=affected_deliverable_ids,
        affected_deliverable_titles=affected_deliverable_titles,
        traceability_available=bool(affected_task_ids or affected_deliverable_ids),
    )


def _load_project_manager_context(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
) -> ProjectManagerContext:
    published = get_learner_published_blueprint(client, project_id=project_id)
    release_id = str(published.get("release_id") or "")
    if not release_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Published project release not found",
        )
    project = _project_status(client, project_id, release_id)
    try:
        content = ProjectBlueprintContent.model_validate(published.get("content"))
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published blueprint content is invalid",
        ) from error

    tasks = _query_rows(
        client.table("tasks")
        .select(
            "id, source_blueprint_task_id, module_id, title, description, "
            "expected_outcome, position"
        )
        .eq("project_id", str(project_id))
        .eq("release_id", release_id)
        .eq("status", "active")
        .order("position")
    )
    task_id_by_blueprint_id = {
        str(row["source_blueprint_task_id"]): str(row["id"])
        for row in tasks
        if row.get("source_blueprint_task_id") and row.get("id")
    }
    if len(task_id_by_blueprint_id) != len(content.tasks) or set(task_id_by_blueprint_id) != {
        str(task.id) for task in content.tasks
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published blueprint tasks do not match the runtime release",
        )

    modules = _query_rows(
        client.table("modules")
        .select("id, source_blueprint_module_id, name, description, position")
        .eq("project_id", str(project_id))
        .eq("release_id", release_id)
        .eq("status", "active")
        .order("position")
    )
    module_id_by_blueprint_id = {
        str(row["source_blueprint_module_id"]): str(row["id"])
        for row in modules
        if row.get("source_blueprint_module_id") and row.get("id")
    }
    if len(module_id_by_blueprint_id) != len(content.modules) or set(module_id_by_blueprint_id) != {
        str(module.id) for module in content.modules
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published blueprint modules do not match the runtime release",
        )

    task_ids = [str(row["id"]) for row in tasks]
    dependency_rows = _query_rows(
        client.table("task_dependencies")
        .select("task_id, prerequisite_task_id, dependency_type")
        .eq("release_id", release_id)
    )

    simulations = _query_rows(
        client.table("simulations")
        .select("id, status, current_task_id")
        .eq("learner_id", learner_id)
        .eq("project_id", str(project_id))
    )
    simulation_ids = [str(row["id"]) for row in simulations if row.get("id")]
    submissions = (
        _query_rows(
            client.table("submissions")
            .select("id, task_id, simulation_id, status, attempt_number")
            .eq("learner_id", learner_id)
            .in_("simulation_id", simulation_ids)
            .in_("task_id", task_ids)
        )
        if simulation_ids and task_ids
        else []
    )
    submission_ids = [str(row["id"]) for row in submissions if row.get("id")]
    evaluations = (
        _query_rows(
            client.table("evaluations")
            .select("submission_id, status, deterministic_result, ai_result")
            .in_("submission_id", submission_ids)
        )
        if submission_ids
        else []
    )
    deliverables = _query_rows(
        client.table("project_release_deliverables")
        .select("id, source_blueprint_deliverable_id, description")
        .eq("release_id", release_id)
    )
    deliverable_by_blueprint_id = {
        str(row["source_blueprint_deliverable_id"]): str(row["id"])
        for row in deliverables
        if row.get("source_blueprint_deliverable_id") and row.get("id")
    }
    if len(deliverable_by_blueprint_id) != len(content.deliverables) or set(deliverable_by_blueprint_id) != {
        str(item.id) for item in content.deliverables
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Published blueprint deliverables do not match the runtime release",
        )

    deliverable_links = _query_rows(
        client.table("project_release_deliverable_tasks")
        .select("task_id, deliverable_id")
        .eq("release_id", release_id)
    )
    deliverable_text_by_task: dict[str, list[str]] = {}
    deliverable_text_by_id = {
        str(row["id"]): str(row["description"])
        for row in deliverables
        if row.get("id") and row.get("description")
    }
    for link in deliverable_links:
        description = deliverable_text_by_id.get(str(link.get("deliverable_id")))
        if description:
            deliverable_text_by_task.setdefault(str(link["task_id"]), []).append(description)

    criteria = _query_rows(
        client.table("project_release_acceptance_criteria")
        .select("task_id, deliverable_id, description")
        .eq("release_id", release_id)
    )
    criteria_by_task: dict[str, list[str]] = {}
    for criterion in criteria:
        description = str(criterion.get("description") or "")
        if not description:
            continue
        related_task_ids = (
            [str(criterion["task_id"])]
            if criterion.get("task_id")
            else [
                str(link["task_id"])
                for link in deliverable_links
                if str(link.get("deliverable_id")) == str(criterion.get("deliverable_id"))
            ]
        )
        for task_id in related_task_ids:
            criteria_by_task.setdefault(task_id, []).append(description)

    task_competencies = _query_rows(
        client.table("task_competencies")
        .select("task_id, competency_id")
        .in_("task_id", task_ids)
    ) if task_ids else []
    competency_ids = [
        str(row["competency_id"])
        for row in task_competencies
        if row.get("competency_id")
    ]
    competencies = _query_rows(
        client.table("competencies")
        .select("id, name")
        .in_("id", competency_ids)
    ) if competency_ids else []
    skill_names = {
        str(row["id"]): str(row["name"])
        for row in competencies
        if row.get("id") and row.get("name")
    }
    skill_rows = _query_rows(
        client.table("user_skills")
        .select("competency_id, concept_id, current_score, level, last_evaluated_at")
        .eq("learner_id", learner_id)
    )

    project_tasks, counts = analyze_project_tasks(
        content=content,
        task_rows=tasks,
        task_id_by_blueprint_id=task_id_by_blueprint_id,
        module_id_by_blueprint_id=module_id_by_blueprint_id,
        dependency_rows=dependency_rows,
        simulations=simulations,
        submissions=submissions,
        evaluations=evaluations,
        deliverable_text_by_task=deliverable_text_by_task,
        criteria_by_task=criteria_by_task,
    )

    module_rows = [
        ProjectManagerModule(
            module_id=UUID(module_id_by_blueprint_id[str(module.id)]),
            name=module.name,
            description=module.description,
            objective=module.objective,
            expected_outputs=module.expected_outputs,
        )
        for module in content.modules
    ]
    all_requirements = [
        *content.functional_requirements,
        *content.non_functional_requirements,
    ]
    requirement_descriptions = {
        item.id: item.description for item in all_requirements
    }
    included_scope = [
        requirement_descriptions.get(
            item_id,
            f"Details are unavailable for included requirement {item_id}.",
        )
        for item_id in content.scope.included_requirement_ids
    ]
    excluded_scope = [
        *content.scope.explicit_exclusions,
        *[
            requirement_descriptions.get(item.id, item.description)
            for item in content.scope.excluded_requirements
        ],
    ]
    objectives = [item.description for item in content.overview.objectives]
    expected_outcomes = [
        item.description for item in content.overview.expected_outcomes
    ]
    total_tasks = len(project_tasks)
    completed_tasks = counts["completed"]
    progress_percent = round(completed_tasks / total_tasks * 100, 2) if total_tasks else 0
    if total_tasks:
        progress_summary = (
            f"{completed_tasks} of {total_tasks} tasks are completed "
            f"({progress_percent}%). {counts['in_progress']} in progress, "
            f"{counts['blocked']} blocked by incomplete dependencies, and "
            f"{counts['pending']} pending."
        )
    else:
        progress_summary = "No active tasks are available in the published release."
    all_criteria = list(dict.fromkeys(item.description for item in content.acceptance_criteria))
    all_deliverables = list(dict.fromkeys(item.description for item in content.deliverables))
    team_workload, allocations, priorities, alerts = build_phase_1b_recommendations(
        learner_id=learner_id,
        tasks=project_tasks,
        skill_rows=skill_rows,
        skill_names=skill_names,
    )
    phase1c = build_phase1c(
        client=client,
        project_id=project_id,
        published=published,
        content=content,
        tasks=project_tasks,
        submissions=submissions,
        evaluations=evaluations,
        dependency_rows=dependency_rows,
        task_id_by_blueprint_id=task_id_by_blueprint_id,
        deliverable_links=deliverable_links,
        deliverables=deliverables,
    )
    return ProjectManagerContext(
        project_id=project_id,
        project_name=str(project.get("name") or content.project.name),
        project_status="active",
        release_id=UUID(release_id),
        blueprint_id=UUID(str(published["id"])),
        blueprint_version=int(published["blueprint_version"]),
        project_summary=(
            content.overview.business_problem.description
            if content.overview.business_problem
            else None
        ),
        objectives=objectives,
        expected_outcomes=expected_outcomes,
        included_scope=included_scope,
        excluded_scope=excluded_scope,
        exclusions_missing=content.scope.exclusions_missing,
        modules=module_rows,
        tasks=project_tasks,
        deliverables=all_deliverables,
        acceptance_criteria=all_criteria,
        milestones=[],
        milestones_unavailable_reason=(
            "Milestones are unavailable because the published blueprint and runtime "
            "do not contain persisted milestone records."
        ),
        total_tasks=total_tasks,
        completed_tasks=completed_tasks,
        progress_percent=progress_percent,
        status_counts=ProjectManagerStatusCounts(**counts),
        progress_summary=progress_summary,
        progress_source=(
            "Calculated from the current published release, this learner's persisted "
            "submissions and evaluations, and active or paused simulation sessions."
        ),
        team_workload=team_workload,
        allocation_recommendations=allocations,
        priority_recommendations=priorities,
        coordination_alerts=alerts,
        team_data_available=False,
        team_data_limitation=(
            "The existing runtime does not persist a team roster or task-assignment "
            "model. Team-wide workload and responsibility overlap cannot be verified."
        ),
        phase1c=phase1c,
    )


def get_project_manager_context(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
) -> ProjectManagerContext:
    try:
        return _load_project_manager_context(
            client,
            learner_id=learner_id,
            project_id=project_id,
        )
    except APIError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Persisted project context is temporarily unavailable",
        ) from error


def answer_project_manager_question(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    question: str,
    history: list[dict[str, str]],
) -> ProjectManagerAnswer:
    context = get_project_manager_context(
        client,
        learner_id=learner_id,
        project_id=project_id,
    )
    return answer_project_manager_question_for_context(
        context=context,
        question=question,
        history=history,
    )


def answer_project_manager_question_for_context(
    *,
    context: ProjectManagerContext,
    question: str,
    history: list[dict[str, str]],
) -> ProjectManagerAnswer:
    prompt_context = build_project_manager_intelligence_context(
        context=context,
        question=question,
    )
    prompt = build_project_manager_prompt(
        question=question,
        history=history,
        project_context=prompt_context,
    )
    try:
        provider = get_llm_provider()
        response = provider.generate(
            prompt,
            temperature=0.1,
            system_instruction=PROJECT_MANAGER_SYSTEM_INSTRUCTION,
        )
        answer_payload = parse_json(response.content)
        if set(answer_payload) != {
            "intent",
            "answer",
            "recommendations",
            "needs_clarification",
        }:
            raise LLMProviderError("The AI provider returned an invalid project manager response")
        return ProjectManagerAnswer.model_validate(
            {
                **answer_payload,
                "provider": response.provider,
                "model": response.model,
            }
        )
    except LLMConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The Project Manager Agent is not configured",
        ) from error
    except (LLMProviderError, ValidationError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The Project Manager Agent could not generate a grounded response",
        ) from error


def build_conversation_assistant_metadata(
    *,
    context: ProjectManagerContext,
    answer: ProjectManagerAnswer,
) -> dict[str, Any]:
    cited_content = " ".join([answer.answer, *answer.recommendations]).casefold()
    references: list[dict[str, str]] = [{
        "type": "project",
        "id": str(context.release_id),
        "label": f"{context.project_name} · published release v{context.blueprint_version}",
    }]
    recommendation_evidence: list[dict[str, Any]] = []
    task_by_title: dict[str, ProjectManagerTask] = {}
    for task in context.tasks:
        if task.title.casefold() in cited_content:
            references.append({
                "type": "task",
                "id": str(task.task_id),
                "label": task.title,
            })
            task_by_title[task.title.casefold()] = task

    requirements = {
        change.requirement_id: change
        for change in context.phase1c.requirement_impact.changes
    }
    for requirement_id, change in requirements.items():
        if requirement_id.casefold() in cited_content or change.description.casefold() in cited_content:
            references.append({
                "type": "requirement",
                "id": requirement_id,
                "label": f"Requirement {requirement_id}",
            })
            for deliverable_id, title in zip(
                change.affected_deliverable_ids,
                change.affected_deliverable_titles,
            ):
                if title.casefold() in cited_content:
                    references.append({
                        "type": "deliverable",
                        "id": str(deliverable_id),
                        "label": title,
                    })

    priority_by_task = {
        str(item.task_id): item
        for item in context.priority_recommendations
    }
    for recommendation in answer.recommendations:
        matched_tasks = [
            task for title, task in task_by_title.items()
            if title in recommendation.casefold()
        ]
        reasoning: list[str] = []
        evidence: list[str] = []
        for task in matched_tasks:
            priority = priority_by_task.get(str(task.task_id))
            if priority:
                reasoning.extend(priority.reasons)
            evidence.append(f"Persisted task status: {task.title} is {task.status}.")
            if task.submission_count or task.evaluation_count:
                evidence.append(
                    f"Persisted learner activity for {task.title}: "
                    f"{task.submission_count} submission(s), {task.evaluation_count} "
                    f"evaluation(s), {task.passed_evaluation_count} passed and "
                    f"{task.failed_evaluation_count} failed."
                )
            evidence.extend(
                f"{task.title} depends on incomplete task {dependency.title}."
                for dependency in task.incomplete_dependencies
            )
        if not matched_tasks:
            reasoning.append(
                "This is advisory because no specific persisted task was identified in the recommendation."
            )
            evidence.extend([
                context.progress_summary,
                f"Project health is {context.phase1c.health.overall_status}: "
                f"{context.phase1c.health.summary}",
            ])
        recommendation_evidence.append({
            "recommendation": recommendation,
            "reasoning": list(dict.fromkeys(reasoning)),
            "evidence": list(dict.fromkeys(evidence)),
        })

    suggestions = ["Which task should I prioritize next, and why?"]
    if any(task.status == "blocked" for task in context.tasks):
        suggestions.append("Which tasks are blocked, and what dependencies are incomplete?")
    if context.phase1c.health.overall_status in {"at_risk", "attention"}:
        suggestions.append("Which persisted evidence is contributing to project risk?")
    if context.phase1c.requirement_impact.status != "unavailable":
        suggestions.append("What tasks and deliverables are affected by requirement changes?")
    suggestions.append("What workload and skill evidence is available for task recommendations?")
    return {
        "provider": answer.provider,
        "model": answer.model,
        "intent": answer.intent,
        "needs_clarification": answer.needs_clarification,
        "recommendations": recommendation_evidence,
        "references": references,
        "suggested_questions": list(dict.fromkeys(suggestions))[:4],
    }
