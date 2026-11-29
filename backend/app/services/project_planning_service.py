from __future__ import annotations

import hashlib
import json
from collections import deque
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.schemas.project_planning import (
    PLANNER_SCHEMA_VERSION,
    ProjectPlanCreateRequest,
)
from app.services.requirement_baseline_service import get_confirmed_baseline


MAX_SUPPORTING_TASK_PROPORTION = 0.25
CLIENT_CONFIRMED_PROVENANCE = {"client_stated", "document_extracted"}


def _maybe_single(response: Any) -> dict[str, Any] | None:
    data = None if response is None else response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _finding(
    category: str,
    severity: str,
    description: str,
    *,
    requirement_ids: list[str] | None = None,
    module_ids: list[str] | None = None,
    task_ids: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "category": category,
        "severity": severity,
        "description": description,
        "related_requirement_ids": requirement_ids or [],
        "related_module_ids": module_ids or [],
        "related_task_ids": task_ids or [],
        "blocks_phase6": severity in {"critical", "high"},
    }


def _has_text(value: str | None) -> bool:
    return bool(value and value.strip())


def validate_project_plan(
    payload: ProjectPlanCreateRequest,
    *,
    eligible_requirement_ids: set[str],
    known_requirement_ids: set[str],
    unresolved_critical_requirement_ids: set[str],
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, int]]:
    findings: list[dict[str, Any]] = []
    module_keys = [item.temporary_key for item in payload.modules]
    task_keys = [item.temporary_key for item in payload.tasks]
    deliverable_keys = [item.temporary_key for item in payload.deliverables]
    criterion_keys = [item.temporary_key for item in payload.acceptance_criteria]

    def duplicates(keys: list[str], label: str) -> None:
        seen: set[str] = set()
        for key in keys:
            if key in seen:
                findings.append(_finding(
                    "duplicate_id", "critical",
                    f"Duplicate temporary {label} ID: {key}",
                ))
            seen.add(key)

    duplicates(module_keys, "module")
    duplicates(task_keys, "task")
    duplicates(deliverable_keys, "deliverable")
    duplicates(criterion_keys, "acceptance criterion")

    if not eligible_requirement_ids:
        findings.append(_finding(
            "no_eligible_requirements", "critical",
            "The selected analysis has no eligible client-confirmed requirements to plan.",
        ))

    module_key_set = set(module_keys)
    task_key_set = set(task_keys)
    deliverable_key_set = set(deliverable_keys)
    tasks_by_module: dict[str, set[str]] = {key: set() for key in module_key_set}

    for module in payload.modules:
        unknown = set(module.requirement_ids) - known_requirement_ids
        if unknown:
            findings.append(_finding(
                "invalid_requirement_reference", "critical",
                f"Module {module.temporary_key} references unknown requirements.",
                requirement_ids=sorted(unknown),
            ))
        ineligible = set(module.requirement_ids) & known_requirement_ids - eligible_requirement_ids
        if ineligible:
            findings.append(_finding(
                "ineligible_requirement_reference", "critical",
                f"Module {module.temporary_key} references requirements that are not eligible.",
                requirement_ids=sorted(ineligible),
            ))
    for task in payload.tasks:
        if task.module_temporary_key not in module_key_set:
            findings.append(_finding(
                "invalid_module_reference", "critical",
                f"Task {task.temporary_key} references an unknown module.",
            ))
        else:
            tasks_by_module[task.module_temporary_key].add(task.temporary_key)
        unknown = set(task.requirement_ids) - known_requirement_ids
        if unknown:
            findings.append(_finding(
                "invalid_requirement_reference", "critical",
                f"Task {task.temporary_key} references unknown requirements.",
                requirement_ids=sorted(unknown),
            ))
        ineligible = set(task.requirement_ids) & known_requirement_ids - eligible_requirement_ids
        if ineligible:
            findings.append(_finding(
                "ineligible_requirement_reference", "critical",
                f"Task {task.temporary_key} references requirements that are not eligible.",
                requirement_ids=sorted(ineligible),
            ))
        if unresolved_critical_requirement_ids.intersection(task.requirement_ids):
            findings.append(_finding(
                "unresolved_critical_requirement", "critical",
                f"Task {task.temporary_key} links an unresolved critical requirement.",
                requirement_ids=sorted(unresolved_critical_requirement_ids.intersection(task.requirement_ids)),
            ))
        if not _has_text(task.expected_output):
            findings.append(_finding("missing_task_output", "high", f"Task {task.temporary_key} has no expected output."))
        if not _has_text(task.objective):
            findings.append(_finding("missing_task_objective", "high", f"Task {task.temporary_key} has no meaningful objective."))
        if task.task_type != "supporting" and not task.requirement_ids:
            findings.append(_finding(
                "orphan_task", "high",
                f"Task {task.temporary_key} is not linked to a requirement.",
                task_ids=[task.temporary_key],
            ))
        if task.task_type == "supporting":
            if not _has_text(task.supporting_justification):
                findings.append(_finding(
                    "missing_supporting_justification", "high",
                    f"Supporting task {task.temporary_key} has no justification.",
                ))

    for module_key, module_task_keys in tasks_by_module.items():
        if not module_task_keys:
            findings.append(_finding(
                "orphan_module", "high",
                f"Module {module_key} has no tasks.",
            ))

    for deliverable in payload.deliverables:
        unknown_tasks = set(deliverable.task_temporary_keys) - task_key_set
        if unknown_tasks:
            findings.append(_finding(
                "invalid_deliverable_task_reference", "critical",
                f"Deliverable {deliverable.temporary_key} references unknown tasks.",
                task_ids=sorted(unknown_tasks),
            ))
        if not deliverable.task_temporary_keys:
            findings.append(_finding(
                "orphan_deliverable", "high",
                f"Deliverable {deliverable.temporary_key} has no producing tasks.",
            ))
        unknown = set(deliverable.requirement_ids) - known_requirement_ids
        if unknown:
            findings.append(_finding(
                "invalid_requirement_reference", "critical",
                f"Deliverable {deliverable.temporary_key} references unknown requirements.",
                requirement_ids=sorted(unknown),
            ))
        ineligible = set(deliverable.requirement_ids) & known_requirement_ids - eligible_requirement_ids
        if ineligible:
            findings.append(_finding(
                "ineligible_requirement_reference", "critical",
                f"Deliverable {deliverable.temporary_key} references requirements that are not eligible.",
                requirement_ids=sorted(ineligible),
            ))

    criterion_task_keys = set()
    criterion_deliverable_keys = set()
    deliverable_to_tasks: dict[str, set[str]] = {}
    for deliverable in payload.deliverables:
        deliverable_to_tasks[deliverable.temporary_key] = set(deliverable.task_temporary_keys)
    for criterion in payload.acceptance_criteria:
        if criterion.task_temporary_key is not None:
            criterion_task_keys.add(criterion.task_temporary_key)
            if criterion.task_temporary_key not in task_key_set:
                findings.append(_finding(
                    "unsupported_task_reference", "critical",
                    f"Acceptance criterion {criterion.temporary_key} references an unknown task.",
                    task_ids=[criterion.task_temporary_key],
                ))
        if criterion.deliverable_temporary_key is not None:
            criterion_deliverable_keys.add(criterion.deliverable_temporary_key)
            if criterion.deliverable_temporary_key not in deliverable_key_set:
                findings.append(_finding(
                    "unsupported_deliverable_reference", "critical",
                    f"Acceptance criterion {criterion.temporary_key} references an unknown deliverable.",
                ))
            else:
                criterion_task_keys.update(
                    deliverable_to_tasks[criterion.deliverable_temporary_key]
                )
        if criterion.task_temporary_key is None and criterion.deliverable_temporary_key is None:
            findings.append(_finding(
                "missing_acceptance_target", "high",
                f"Acceptance criterion {criterion.temporary_key} has no task or deliverable link.",
            ))
        unknown_requirements = set(criterion.requirement_ids) - known_requirement_ids
        if unknown_requirements:
            findings.append(_finding(
                "invalid_requirement_reference", "critical",
                f"Acceptance criterion {criterion.temporary_key} references unknown requirements.",
                requirement_ids=sorted(unknown_requirements),
            ))
        ineligible_requirements = (
            set(criterion.requirement_ids) & known_requirement_ids - eligible_requirement_ids
        )
        if ineligible_requirements:
            findings.append(_finding(
                "ineligible_requirement_reference", "critical",
                f"Acceptance criterion {criterion.temporary_key} references unconfirmed requirements.",
                requirement_ids=sorted(ineligible_requirements),
            ))

    for task_key in task_keys:
        if task_key not in criterion_task_keys:
            findings.append(_finding(
                "missing_acceptance_criteria", "high",
                f"Task {task_key} has no acceptance criterion.",
                task_ids=[task_key],
            ))

    linked_requirements = set()
    for task in payload.tasks:
        linked_requirements.update(task.requirement_ids)
    uncovered = eligible_requirement_ids - linked_requirements
    if uncovered:
        findings.append(_finding(
            "uncovered_requirement", "critical",
            "Eligible requirements are not linked to a task.",
            requirement_ids=sorted(uncovered),
        ))

    graph: dict[str, set[str]] = {key: set() for key in task_key_set}
    indegree = {key: 0 for key in task_key_set}
    edge_weights: dict[tuple[str, str], int] = {}
    for dep in payload.dependencies:
        source = dep.source_temporary_key
        prerequisite = dep.prerequisite_temporary_key
        if source not in task_key_set or prerequisite not in task_key_set:
            findings.append(_finding(
                "unsupported_task_reference", "critical",
                f"Dependency references a task outside the plan.",
            ))
            continue
        if source == prerequisite:
            findings.append(_finding(
                "self_dependency", "critical",
                f"Task {source} depends on itself.",
                task_ids=[source],
            ))
            continue
        if source in graph[prerequisite]:
            findings.append(_finding(
                "duplicate_dependency", "critical",
                f"Task {source} repeats a dependency on {prerequisite}.",
                task_ids=[source, prerequisite],
            ))
            continue
        graph[prerequisite].add(source)
        edge_weights[(prerequisite, source)] = (
            1 if dep.dependency_type == "finish_to_start" else 0
        )
        indegree[source] += 1

    queue = deque(sorted(key for key, degree in indegree.items() if degree == 0))
    levels: dict[str, int] = {key: 0 for key in indegree if indegree[key] == 0}
    topological: list[str] = []
    while queue:
        node = queue.popleft()
        topological.append(node)
        for child in sorted(graph[node]):
            levels[child] = max(
                levels.get(child, 0),
                levels[node] + edge_weights[(node, child)],
            )
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    if len(topological) != len(task_key_set):
        findings.append(_finding(
            "dependency_cycle", "critical",
            "The task dependency graph contains a cycle.",
        ))

    roots = {
        task_key
        for task_key, degree in indegree.items()
        if degree == 0
    }
    reachable: set[str] = set()
    stack = list(sorted(roots))
    while stack:
        node = stack.pop()
        if node in reachable:
            continue
        reachable.add(node)
        stack.extend(graph[node])
    unreachable = task_key_set - reachable
    if unreachable:
        findings.append(_finding(
            "unreachable_task", "critical",
            "Tasks are unreachable from dependency roots.",
            task_ids=sorted(unreachable),
        ))

    if payload.tasks:
        supporting_count = sum(1 for task in payload.tasks if task.task_type == "supporting")
        proportion = supporting_count / len(payload.tasks)
        if proportion > MAX_SUPPORTING_TASK_PROPORTION:
            findings.append(_finding(
                "excessive_supporting_tasks", "high",
                f"Supporting tasks are {proportion:.1%}; the configured limit is {MAX_SUPPORTING_TASK_PROPORTION:.1%}.",
            ))

    parallel_groups: dict[str, list[str]] = {}
    for task_key in sorted(levels):
        level = levels[task_key]
        parallel_groups.setdefault(str(level), []).append(task_key)

    blocking = sum(1 for item in findings if item["severity"] in {"critical", "high"})
    warnings = sum(1 for item in findings if item["severity"] in {"medium", "low"})
    summary = {
        "valid": blocking == 0,
        "topological_levels": parallel_groups,
        "eligible_requirement_count": len(eligible_requirement_ids),
        "covered_requirement_count": len(eligible_requirement_ids & linked_requirements),
        "uncovered_requirement_count": len(uncovered),
        "supporting_task_limit": MAX_SUPPORTING_TASK_PROPORTION,
    }
    counts = {"blocking": blocking, "warnings": warnings}
    return findings, summary, counts


def _owned_context(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    extraction_response = (
        user_client.table("client_submission_extractions")
        .select("*").eq("id", str(extraction_run_id))
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .maybe_single().execute()
    )
    extraction = _maybe_single(extraction_response)
    if not extraction or extraction.get("extraction_status") != "completed":
        raise HTTPException(status_code=404, detail="Planning source not found")

    analysis_response = (
        user_client.table("requirement_analysis_runs")
        .select("*").eq("id", str(analysis_run_id))
        .eq("extraction_run_id", str(extraction_run_id))
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .maybe_single().execute()
    )
    analysis = _maybe_single(analysis_response)
    if not analysis or analysis.get("analysis_status") != "completed":
        raise HTTPException(status_code=409, detail="The Phase 4 analysis run is not completed")

    manifest_response = (
        user_client.table("requirement_analysis_evidence_manifests")
        .select("*").eq("analysis_run_id", str(analysis_run_id))
        .maybe_single().execute()
    )
    manifest = _maybe_single(manifest_response)
    if not manifest:
        raise HTTPException(status_code=409, detail="The Phase 4 evidence manifest is unavailable")

    version_response = (
        user_client.table("client_submission_versions")
        .select("*").eq("id", str(version_id)).eq("submission_id", str(submission_id))
        .maybe_single().execute()
    )
    version = _maybe_single(version_response)
    project_id = str(analysis["project_id"])
    project_response = (
        user_client.table("projects").select("id, created_by")
        .eq("id", project_id).maybe_single().execute()
    )
    project = _maybe_single(project_response)
    if not version or not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Planning source not found")
    if str(analysis.get("requested_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Planning source not found")
    return extraction, analysis, manifest, version, project


def _source_requirements(extraction: dict[str, Any]) -> list[dict[str, Any]]:
    output = extraction.get("output_json") or {}
    requirements = []
    for item in [*output.get("functional_requirements", []), *output.get("non_functional_requirements", [])]:
        if isinstance(item, dict):
            requirements.append(item)
    return requirements


def _confirmed_baseline_requirements(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    try:
        baseline = get_confirmed_baseline(
            user_client,
            actor_id=actor_id,
            submission_id=submission_id,
            version_id=version_id,
        )
    except HTTPException as error:
        if error.status_code == status.HTTP_404_NOT_FOUND and extraction is not None:
            legacy_requirements = _source_requirements(extraction)
            return (
                {"id": None, "baseline_version": None},
                [
                    {
                        **item,
                        "source_reference": item.get("source_reference"),
                        "evidence_text": item.get("evidence_text"),
                    }
                    for item in legacy_requirements
                ],
            )
        raise
    requirements = [
        {
            "requirement_id": item["requirement_id"],
            "description": item["description"],
            "category": item["category"],
            "priority": item.get("priority"),
            "provenance": "client_stated",
            "extraction_status": "extracted",
            "source_reference": item.get("source_reference"),
            "source_type": item.get("source_type"),
            "evidence_text": item.get("evidence_text"),
        }
        for item in baseline["items"]
    ]
    return baseline, requirements


def _requirement_eligibility(item: dict[str, Any]) -> tuple[bool, str]:
    provenance = item.get("provenance")
    extraction_status = item.get("extraction_status")
    if provenance == "ai_inferred":
        return False, "ai_inferred"
    if provenance not in CLIENT_CONFIRMED_PROVENANCE:
        return False, "unconfirmed_provenance"
    if extraction_status == "needs_analysis":
        return False, "assumption_unconfirmed"
    if extraction_status != "extracted":
        return False, "unsupported_extraction_status"
    return True, "eligible"


def _unresolved_critical_requirement_ids(findings: list[dict[str, Any]]) -> set[str]:
    return {
        str(requirement_id)
        for finding in findings
        if finding.get("severity") == "critical"
        and finding.get("analysis_status") != "resolved"
        for requirement_id in finding.get("related_requirement_ids") or []
    }


def _plan_idempotency_hash(
    payload: ProjectPlanCreateRequest,
    *,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
    evidence_manifest_id: UUID | None = None,
    evidence_hash: str | None = None,
    submission_hash: str | None = None,
    submission_version: int | None = None,
    prompt_version: str | None = None,
    baseline_id: str | None = None,
    baseline_version: int | None = None,
) -> str:
    canonical = payload.model_dump(mode="json")
    return hashlib.sha256(
        json.dumps(
            {
                "submission_id": str(submission_id),
                "submission_version_id": str(version_id),
                "extraction_run_id": str(extraction_run_id),
                "analysis_run_id": str(analysis_run_id),
                "evidence_manifest_id": str(evidence_manifest_id) if evidence_manifest_id else None,
                "evidence_hash": evidence_hash,
                "submission_hash": submission_hash,
                "submission_version": submission_version,
                "baseline_id": baseline_id,
                "baseline_version": baseline_version,
                "prompt_version": prompt_version,
                "planner_schema_version": payload.planner_schema_version,
                "request": canonical,
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()


def _persist_project_plan_atomically(
    service_client: Any,
    *,
    actor_id: str,
    analysis_run_id: UUID,
    payload: ProjectPlanCreateRequest,
    idempotency_hash: str,
    lifecycle: str,
    summary: dict[str, Any],
    counts: dict[str, int],
    bundle: dict[str, Any],
) -> dict[str, Any]:
    try:
        response = service_client.rpc(
            "persist_project_plan",
            {
                "p_actor_id": actor_id,
                "p_analysis_run_id": str(analysis_run_id),
                "p_idempotency_key": payload.idempotency_key,
                "p_idempotency_hash": idempotency_hash,
                "p_plan_version": payload.plan_version,
                "p_planner_schema_version": PLANNER_SCHEMA_VERSION,
                "p_lifecycle_status": lifecycle,
                "p_validation_summary": summary,
                "p_blocking_findings_count": counts["blocking"],
                "p_warning_count": counts["warnings"],
                "p_bundle": bundle,
            },
        ).execute()
    except APIError as error:
        if error.code == "22023" and "idempotency" in str(error).lower():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The idempotency key was used for a different plan",
            ) from error
        raise
    result = _maybe_single(response)
    if (
        not isinstance(result, dict)
        or not result.get("plan_id")
        or not isinstance(result.get("created"), bool)
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The project plan could not be saved",
        )
    return result


def create_project_plan(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
    payload: ProjectPlanCreateRequest,
    prompt_version: str | None = None,
    idempotency_hash_override: str | None = None,
) -> dict[str, Any]:
    extraction, _, manifest, version, project = _owned_context(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
    )

    idempotency_hash = idempotency_hash_override or _plan_idempotency_hash(
        payload,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
        evidence_manifest_id=UUID(str(manifest["id"])),
        evidence_hash=str(manifest["evidence_hash"]),
        submission_hash=str(version["content_hash"]),
        submission_version=int(version["version"]),
        prompt_version=prompt_version,
        baseline_id=str(baseline["id"]) if baseline.get("id") else None,
        baseline_version=int(baseline["baseline_version"]) if baseline.get("baseline_version") else None,
    )

    baseline, source_requirements = _confirmed_baseline_requirements(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction=extraction,
    )
    known = {str(item.get("requirement_id")) for item in source_requirements if item.get("requirement_id")}
    eligible: set[str] = set()
    for item in source_requirements:
        requirement_id = str(item.get("requirement_id") or "")
        if not requirement_id:
            continue
        is_eligible, _ = _requirement_eligibility(item)
        if is_eligible:
            eligible.add(requirement_id)

    findings_result = (
        user_client.table("requirement_analysis_findings")
        .select("id, severity, related_requirement_ids, analysis_status")
        .eq("analysis_run_id", str(analysis_run_id)).execute()
    )
    unresolved_critical = _unresolved_critical_requirement_ids(
        findings_result.data or []
    )
    eligible.difference_update(unresolved_critical)

    try:
        dataset_rows = (
            user_client.table("datasets")
            .select("schema_metadata")
            .eq("project_id", str(project["id"]))
            .eq("status", "ready")
            .execute()
        ).data or []
        unsupported_requirement_ids: set[str] = set()
        for dataset_row in dataset_rows:
            metadata = dataset_row.get("schema_metadata")
            assessment = metadata.get("feasibility_assessment") if isinstance(metadata, dict) else None
            for mapping in assessment.get("mapping", []) if isinstance(assessment, dict) else []:
                if (
                    isinstance(mapping, dict)
                    and mapping.get("suitability_status") in {
                        "Unsupported", "Cannot be verified",
                    }
                ):
                    unsupported_requirement_ids.add(str(mapping["requirement_id"]))
        eligible.difference_update(unsupported_requirement_ids)
    except Exception:
        pass

    findings, summary, counts = validate_project_plan(
        payload,
        eligible_requirement_ids=eligible,
        known_requirement_ids=known,
        unresolved_critical_requirement_ids=unresolved_critical,
    )
    lifecycle = "validated" if summary["valid"] else "invalid"
    project_id = str(project["id"])
    module_row_ids = [str(uuid4()) for _ in payload.modules]
    task_row_ids = [str(uuid4()) for _ in payload.tasks]
    deliverable_row_ids = [str(uuid4()) for _ in payload.deliverables]
    module_ids: dict[str, str] = {}
    task_ids: dict[str, str] = {}
    deliverable_ids: dict[str, str] = {}
    for module, item_id in zip(payload.modules, module_row_ids):
        module_ids.setdefault(module.temporary_key, item_id)
    for task, item_id in zip(payload.tasks, task_row_ids):
        task_ids.setdefault(task.temporary_key, item_id)
    for deliverable, item_id in zip(payload.deliverables, deliverable_row_ids):
        deliverable_ids.setdefault(deliverable.temporary_key, item_id)
    known_requirement_ids = known
    summary["topological_levels"] = {
        level: [task_ids[key] for key in task_keys if key in task_ids]
        for level, task_keys in summary["topological_levels"].items()
    }

    module_rows = []
    for module, module_id in zip(payload.modules, module_row_ids):
        module_rows.append({
            "id": module_id,
            "project_id": project_id,
            "name": module.name,
            "description": module.description,
            "objective": module.objective,
            "requirement_ids": [
                item for item in module.requirement_ids
                if item in known_requirement_ids
            ],
            "expected_outputs": module.expected_outputs,
            "position": module.position,
        })

    task_rows = []
    for task, task_id in zip(payload.tasks, task_row_ids):
        task_rows.append({
            "id": task_id,
            "project_id": project_id,
            "module_id": module_ids.get(task.module_temporary_key),
            "title": task.title,
            "description": task.description,
            "objective": task.objective,
            "task_type": task.task_type,
            "requirement_ids": [
                item for item in task.requirement_ids
                if item in known_requirement_ids
            ],
            "required_skills": task.required_skills,
            "technologies": task.technologies,
            "tools": task.tools,
            "expected_output": task.expected_output,
            "complexity": task.complexity,
            "initial_status": task.initial_status,
            "supporting_justification": task.supporting_justification,
            "position": task.position,
        })

    dependency_rows = []
    seen_dependency_pairs: set[tuple[str, str]] = set()
    for dependency in payload.dependencies:
        source_id = task_ids.get(dependency.source_temporary_key)
        prerequisite_id = task_ids.get(dependency.prerequisite_temporary_key)
        if (
            source_id is None
            or prerequisite_id is None
            or source_id == prerequisite_id
        ):
            continue
        pair = (source_id, prerequisite_id)
        if pair in seen_dependency_pairs:
            continue
        seen_dependency_pairs.add(pair)
        dependency_rows.append({
            "project_id": project_id,
            "source_task_id": source_id,
            "prerequisite_task_id": prerequisite_id,
            "dependency_type": dependency.dependency_type,
        })

    deliverable_rows = []
    deliverable_task_rows = []
    for deliverable, deliverable_id in zip(
        payload.deliverables, deliverable_row_ids
    ):
        deliverable_rows.append({
            "id": deliverable_id,
            "project_id": project_id,
            "description": deliverable.description,
            "format_type": deliverable.format_type,
            "requirement_ids": [
                item for item in deliverable.requirement_ids
                if item in known_requirement_ids
            ],
        })
        for task_key in dict.fromkeys(deliverable.task_temporary_keys):
            task_id = task_ids.get(task_key)
            if task_id:
                deliverable_task_rows.append({
                    "project_id": project_id,
                    "deliverable_id": deliverable_id,
                    "task_id": task_id,
                })

    acceptance_rows = []
    for criterion in payload.acceptance_criteria:
        task_id = (
            task_ids.get(criterion.task_temporary_key)
            if criterion.task_temporary_key else None
        )
        deliverable_id = (
            deliverable_ids.get(criterion.deliverable_temporary_key)
            if criterion.deliverable_temporary_key else None
        )
        if task_id is None and deliverable_id is None:
            continue
        traced_requirement_ids = list(dict.fromkeys(criterion.requirement_ids))
        if not traced_requirement_ids:
            if criterion.task_temporary_key:
                traced_task = next(
                    (item for item in payload.tasks if item.temporary_key == criterion.task_temporary_key),
                    None,
                )
                if traced_task:
                    traced_requirement_ids = list(dict.fromkeys(traced_task.requirement_ids))
            if not traced_requirement_ids and criterion.deliverable_temporary_key:
                traced_deliverable = next(
                    (item for item in payload.deliverables if item.temporary_key == criterion.deliverable_temporary_key),
                    None,
                )
                if traced_deliverable:
                    traced_requirement_ids = list(dict.fromkeys(traced_deliverable.requirement_ids))
        acceptance_rows.append({
            "id": str(uuid4()),
            "project_id": project_id,
            "description": criterion.description,
            "task_id": task_id,
            "deliverable_id": deliverable_id,
            "requirement_ids": traced_requirement_ids,
            "validation_metadata": criterion.validation_metadata,
        })

    requirement_rows = []
    coverage_rows = []
    analysis_findings_by_id = {
        str(item["id"]): item
        for item in findings_result.data or []
        if item.get("id")
    }
    clarification_references: dict[str, list[str]] = {}
    for response in manifest.get("responses") or []:
        if not isinstance(response, dict):
            continue
        finding = analysis_findings_by_id.get(str(response.get("finding_id")))
        if not finding:
            continue
        question_id = response.get("question_id")
        if not question_id:
            continue
        reference = f"clarification:{question_id}"
        for requirement_id in finding.get("related_requirement_ids") or []:
            clarification_references.setdefault(str(requirement_id), []).append(reference)
    for item in source_requirements:
        requirement_id = str(item.get("requirement_id") or "")
        if not requirement_id:
            continue
        _, reason = _requirement_eligibility(item)
        eligible_value = requirement_id in eligible
        if requirement_id in unresolved_critical:
            reason = "unresolved_critical_finding"
        linked_task_ids = list(dict.fromkeys(
            str(task_ids[key]) for key, task in
            ((task.temporary_key, task) for task in payload.tasks)
            if requirement_id in task.requirement_ids
        ))
        linked_module_ids = list(dict.fromkeys(
            str(module_ids[key]) for key, module in
            ((module.temporary_key, module) for module in payload.modules)
            if requirement_id in module.requirement_ids
        ))
        coverage_status = "covered" if eligible_value and (
            requirement_id in linked_requirements(payload)
        ) else ("uncovered" if eligible_value else "excluded")
        source_reference = item.get("source_reference")
        source_references = list(dict.fromkeys(
            ([str(source_reference)] if source_reference else [])
            + clarification_references.get(requirement_id, [])
        ))
        requirement_rows.append({
            "project_id": project_id,
            "requirement_id": requirement_id,
            "provenance": item.get("provenance"),
            "extraction_status": item.get("extraction_status"),
            "lifecycle_status": "eligible" if eligible_value else "excluded",
            "eligibility_reason": reason,
            "eligible": eligible_value,
            "description": item.get("description"),
            "category": item.get("category"),
            "source_references": source_references,
        })
        coverage_rows.append({
            "project_id": project_id,
            "requirement_id": requirement_id,
            "status": coverage_status,
            "module_ids": linked_module_ids,
            "task_ids": linked_task_ids,
        })

    finding_rows = []
    for finding in findings:
        finding_rows.append({
            "id": str(uuid4()),
            "project_id": project_id,
            "category": finding["category"],
            "severity": finding["severity"],
            "description": finding["description"],
            "related_requirement_ids": [
                item for item in finding["related_requirement_ids"]
                if item in known_requirement_ids
            ],
            "related_module_ids": [
                module_ids[item] for item in finding["related_module_ids"]
                if item in module_ids
            ],
            "related_task_ids": [
                task_ids[item] for item in finding["related_task_ids"]
                if item in task_ids
            ],
            "blocks_phase6": finding["blocks_phase6"],
        })

    persistence_result = _persist_project_plan_atomically(
        service_client,
        actor_id=actor_id,
        analysis_run_id=analysis_run_id,
        payload=payload,
        idempotency_hash=idempotency_hash,
        lifecycle=lifecycle,
        summary=summary,
        counts=counts,
        bundle={
            "modules": module_rows,
            "tasks": task_rows,
            "dependencies": dependency_rows,
            "deliverables": deliverable_rows,
            "deliverable_tasks": deliverable_task_rows,
            "acceptance_criteria": acceptance_rows,
            "requirements": requirement_rows,
            "requirement_coverage": coverage_rows,
            "findings": finding_rows,
        },
    )
    for criterion_row in acceptance_rows:
        service_client.table("project_plan_acceptance_criteria").update({
            "requirement_ids": criterion_row["requirement_ids"],
        }).eq("plan_id", str(persistence_result["plan_id"])).eq("id", criterion_row["id"]).execute()
    return get_project_plan(
        user_client,
        actor_id=actor_id,
        plan_id=UUID(str(persistence_result["plan_id"])),
    )


def linked_requirements(payload: ProjectPlanCreateRequest) -> set[str]:
    result: set[str] = set()
    for task in payload.tasks:
        result.update(task.requirement_ids)
    return result


def get_project_plan(user_client: Any, *, actor_id: str, plan_id: UUID) -> dict[str, Any]:
    response = (
        user_client.table("project_plans").select("*")
        .eq("id", str(plan_id)).maybe_single().execute()
    )
    plan = _maybe_single(response)
    if not plan:
        raise HTTPException(status_code=404, detail="Project plan not found")
    project = _maybe_single(
        user_client.table("projects").select("id, created_by")
        .eq("id", str(plan["project_id"])).maybe_single().execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Project plan not found")

    def rows(table_name: str, *, order_by: str | None = None) -> list[dict[str, Any]]:
        query = user_client.table(table_name).select("*").eq("plan_id", str(plan_id))
        if order_by:
            query = query.order(order_by)
        response = query.execute()
        return response.data or []

    modules = rows("project_plan_modules", order_by="position")
    tasks = rows("project_plan_tasks", order_by="position")
    dependencies = rows("project_plan_dependencies")
    deliverables = rows("project_plan_deliverables")
    deliverable_tasks = rows("project_plan_deliverable_tasks")
    acceptance_criteria = rows("project_plan_acceptance_criteria")
    requirements = rows("project_plan_requirements")
    coverage = rows("project_plan_requirement_coverage")
    findings = rows("project_plan_validation_findings")

    task_ids_by_deliverable: dict[str, list[str]] = {}
    for relation in deliverable_tasks:
        task_ids_by_deliverable.setdefault(
            str(relation["deliverable_id"]), []
        ).append(str(relation["task_id"]))
    coverage_by_requirement = {
        item["requirement_id"]: item for item in coverage
    }
    if any(
        item["requirement_id"] not in coverage_by_requirement
        for item in requirements
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The saved project plan has incomplete requirement coverage",
        )
    result = {
        "schema_version": PLANNER_SCHEMA_VERSION,
        "id": plan["id"],
        "project_id": plan["project_id"],
        "source": {
            "analysis_run_id": plan["source_analysis_run_id"],
            "evidence_manifest_id": plan["evidence_manifest_id"],
            "evidence_hash": plan["source_evidence_hash"],
            "submission_id": plan["submission_id"],
            "submission_version_id": plan["submission_version_id"],
            "submission_version": plan["source_submission_version"],
            "submission_content_hash": plan["source_submission_hash"],
            "baseline_id": plan.get("source_baseline_id"),
            "baseline_version": plan.get("source_baseline_version"),
        },
        "plan_version": plan["plan_version"],
        "status": plan["lifecycle_status"],
        "validation_summary": plan["validation_summary"],
        "blocking_findings_count": plan["blocking_findings_count"],
        "warning_count": plan["warning_count"],
        "created_at": plan["created_at"],
        "updated_at": plan["updated_at"],
        "modules": [
            {
                "id": item["id"],
                "name": item["name"],
                "description": item["description"],
                "objective": item["objective"],
                "requirement_ids": item["requirement_ids"],
                "expected_outputs": item["expected_outputs"],
                "position": item["position"],
            }
            for item in modules
        ],
        "tasks": [
            {
                "id": item["id"],
                "module_id": item["module_id"],
                "title": item["title"],
                "description": item["description"],
                "objective": item["objective"],
                "task_type": item["task_type"],
                "requirement_ids": item["requirement_ids"],
                "required_skills": item["required_skills"],
                "technologies": item["technologies"],
                "tools": item["tools"],
                "expected_output": item["expected_output"],
                "complexity": item["complexity"],
                "status": item["initial_status"],
                "supporting_justification": item["supporting_justification"],
                "position": item["position"],
            }
            for item in tasks
        ],
        "dependencies": [
            {
                "source_task_id": item["source_task_id"],
                "prerequisite_task_id": item["prerequisite_task_id"],
                "dependency_type": item["dependency_type"],
            }
            for item in dependencies
        ],
        "deliverables": [
            {
                "id": item["id"],
                "description": item["description"],
                "format_type": item["format_type"],
                "requirement_ids": item["requirement_ids"],
                "task_ids": task_ids_by_deliverable.get(str(item["id"]), []),
            }
            for item in deliverables
        ],
        "acceptance_criteria": [
            {
                "id": item["id"],
                "description": item["description"],
                "task_id": item["task_id"],
                "deliverable_id": item["deliverable_id"],
                "requirement_ids": item.get("requirement_ids") or [],
                "validation_metadata": item["validation_metadata"],
            }
            for item in acceptance_criteria
        ],
        "requirements": [
            {
                "requirement_id": item["requirement_id"],
                "description": item["description"] or "",
                "category": item["category"] or "",
                "provenance": item["provenance"],
                "extraction_status": item["extraction_status"],
                "source_references": item["source_references"],
                "eligible": item["eligible"],
                "eligibility_reason": item["eligibility_reason"],
                "coverage_status": coverage_by_requirement[item["requirement_id"]]["status"],
                "module_ids": coverage_by_requirement[item["requirement_id"]]["module_ids"],
                "task_ids": coverage_by_requirement[item["requirement_id"]]["task_ids"],
            }
            for item in requirements
        ],
        "findings": [
            {
                "id": item["id"],
                "category": item["category"],
                "severity": item["severity"],
                "description": item["description"],
                "related_requirement_ids": item["related_requirement_ids"],
                "related_module_ids": item["related_module_ids"],
                "related_task_ids": item["related_task_ids"],
                "blocks_phase6": item["blocks_phase6"],
                "created_at": item["created_at"],
            }
            for item in findings
        ],
    }
    return result


def get_project_plan_freshness(
    user_client: Any,
    *,
    plan_id: UUID,
) -> dict[str, Any]:
    result = user_client.rpc(
        "project_plan_freshness",
        {"target_plan_id": str(plan_id)},
    ).execute()
    freshness = _maybe_single(result)
    if not isinstance(freshness, dict) or str(freshness.get("plan_id")) != str(plan_id):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Project plan freshness could not be verified",
        )
    return freshness
