from __future__ import annotations

from typing import Any, Literal

from app.schemas.project_manager import (
    ProjectManagerContext,
    ProjectManagerTask,
)


ProjectManagerIntent = Literal[
    "project_status_progress",
    "task_status_blockers",
    "task_dependencies",
    "next_action",
    "task_priorities",
    "project_risks",
    "requirement_changes",
    "general_project",
]


def classify_project_manager_intent(question: str) -> ProjectManagerIntent:
    text = question.casefold()
    if any(word in text for word in ("requirement", "changed requirement", "blueprint change")):
        return "requirement_changes"
    if any(word in text for word in ("risk", "at risk", "health")):
        return "project_risks"
    if any(word in text for word in ("depend", "prerequisite", "downstream", "blocked by")):
        return "task_dependencies"
    if any(word in text for word in ("blocked", "blocker", "cannot start")):
        return "task_status_blockers"
    if any(word in text for word in ("priorit", "priority", "first", "next", "work on")):
        if any(word in text for word in ("next", "work on", "what should i do", "what to do")):
            return "next_action"
        return "task_priorities"
    if any(word in text for word in ("progress", "progressing", "complete", "completed", "status")):
        return "project_status_progress"
    return "general_project"


def _task_view(task: ProjectManagerTask) -> dict[str, Any]:
    return {
        "task_id": str(task.task_id),
        "title": task.title,
        "status": task.status,
        "submission_count": task.submission_count,
        "evaluation_count": task.evaluation_count,
        "passed_evaluation_count": task.passed_evaluation_count,
        "failed_evaluation_count": task.failed_evaluation_count,
        "dependencies": [
            {
                "title": dependency.title,
                "dependency_type": dependency.dependency_type,
                "completed": dependency.completed,
            }
            for dependency in task.dependencies
        ],
        "incomplete_dependencies": [dependency.title for dependency in task.incomplete_dependencies],
        "deliverables": task.deliverables,
        "acceptance_criteria": task.acceptance_criteria,
        "required_skills": task.required_skills,
    }


def build_project_manager_intelligence_context(
    *,
    context: ProjectManagerContext,
    question: str,
) -> dict[str, Any]:
    intent = classify_project_manager_intent(question)

    result: dict[str, Any] = {
        "retrieval_intent": intent,
        "project": {
            "project_id": str(context.project_id),
            "release_id": str(context.release_id),
            "blueprint_id": str(context.blueprint_id),
            "name": context.project_name,
            "status": context.project_status,
            "blueprint_version": context.blueprint_version,
            "summary": context.project_summary,
            "objectives": context.objectives,
            "expected_outcomes": context.expected_outcomes,
            "milestones_unavailable_reason": context.milestones_unavailable_reason,
        },
        "project_monitoring_summary": {
            "progress_summary": context.progress_summary,
            "progress_percent": context.progress_percent,
            "completed_tasks": context.completed_tasks,
            "total_tasks": context.total_tasks,
            "status_counts": context.status_counts.model_dump(mode="json"),
        },
        "privacy_limitation": (
            "Individual teammate workload, identity, assignment and private allocation "
            "data is excluded from chatbot context. Only team-level data that is explicitly "
            "recorded may be used."
        ),
    }

    if intent == "project_status_progress":
        result["monitoring"] = {
            "progress_summary": context.progress_summary,
            "progress_source": context.progress_source,
            "progress_percent": context.progress_percent,
            "completed_tasks": context.completed_tasks,
            "total_tasks": context.total_tasks,
            "status_counts": context.status_counts.model_dump(mode="json"),
            "submission_count": context.phase1c.monitoring.submission_count,
            "evaluation_count": context.phase1c.monitoring.evaluation_count,
            "passed_evaluation_count": context.phase1c.monitoring.passed_evaluation_count,
            "failed_evaluation_count": context.phase1c.monitoring.failed_evaluation_count,
        }
        result["tasks"] = [_task_view(task) for task in context.tasks]

    elif intent in {"task_status_blockers", "task_dependencies"}:
        result["tasks"] = [_task_view(task) for task in context.tasks]
        result["dependency_impacts"] = [
            impact.model_dump(mode="json") for impact in context.phase1c.dependency_impacts
        ]
        result["risks"] = [risk.model_dump(mode="json") for risk in context.phase1c.risks]
        result["health"] = context.phase1c.health.model_dump(mode="json")

    elif intent in {"next_action", "task_priorities"}:
        result["tasks"] = [_task_view(task) for task in context.tasks]
        result["priority_recommendations"] = [
            item.model_dump(mode="json", exclude={"blocking_task_ids"})
            for item in context.priority_recommendations
        ]
        result["coordination_alerts"] = [
            {
                "code": item.code,
                "severity": item.severity,
                "title": item.title,
                "description": item.description,
                "recommended_actions": item.recommended_actions,
            }
            for item in context.coordination_alerts
        ]
        result["learner_skill_evidence"] = [
            {
                "task_title": item.title,
                "task_status": item.status,
                "match_score": item.match_score,
                "confidence": item.confidence,
                "skill_matches": [
                    {
                        "skill_name": match.skill_name,
                        "evidence_status": match.evidence_status,
                        "level": match.level,
                        "score": match.score,
                        "reason": match.reason,
                    }
                    for match in item.skill_matches
                ],
                "evidence_limitations": item.evidence_limitations,
            }
            for item in context.allocation_recommendations
        ]
        result["team_data_limitation"] = context.team_data_limitation

    elif intent == "project_risks":
        result["health"] = context.phase1c.health.model_dump(mode="json")
        result["monitoring"] = context.phase1c.monitoring.model_dump(mode="json")
        result["risks"] = [risk.model_dump(mode="json") for risk in context.phase1c.risks]
        result["dependency_impacts"] = [
            impact.model_dump(mode="json") for impact in context.phase1c.dependency_impacts
        ]
        result["recommended_actions"] = context.phase1c.recommended_actions
        result["tasks"] = [_task_view(task) for task in context.tasks]

    elif intent == "requirement_changes":
        result["requirement_impact"] = context.phase1c.requirement_impact.model_dump(mode="json")
        result["tasks"] = [_task_view(task) for task in context.tasks]

    else:
        result["progress"] = {
            "summary": context.progress_summary,
            "status_counts": context.status_counts.model_dump(mode="json"),
        }
        result["tasks"] = [_task_view(task) for task in context.tasks]
        result["deliverables"] = context.deliverables
        result["scope"] = {
            "included": context.included_scope,
            "excluded": context.excluded_scope,
            "exclusions_missing": context.exclusions_missing,
        }
        result["health"] = context.phase1c.health.model_dump(mode="json")

    return result
