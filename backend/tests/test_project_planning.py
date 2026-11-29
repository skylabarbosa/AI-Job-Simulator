from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from postgrest.exceptions import APIError

from app.schemas.project_planning import ProjectPlanCreateRequest
from app.services.project_planning_service import (
    _plan_idempotency_hash,
    _persist_project_plan_atomically,
    _requirement_eligibility,
    _unresolved_critical_requirement_ids,
    validate_project_plan,
)


def valid_payload():
    return ProjectPlanCreateRequest.model_validate({
        "idempotency_key": "plan-a",
        "modules": [{
            "temporary_key": "module-a",
            "name": "Forecasting",
            "description": "Build the forecasting module.",
            "objective": "Deliver accurate forecasts.",
            "requirement_ids": ["REQ-A"],
            "expected_outputs": ["Forecast API"],
            "position": 0,
        }],
        "tasks": [
            {
                "temporary_key": "task-a",
                "module_temporary_key": "module-a",
                "title": "Implement ingestion",
                "description": "Implement source ingestion.",
                "objective": "Load source sales data.",
                "task_type": "functional",
                "requirement_ids": ["REQ-A"],
                "required_skills": ["Python"],
                "technologies": ["FastAPI"],
                "tools": ["pytest"],
                "expected_output": "Working ingestion endpoint",
            },
            {
                "temporary_key": "task-b",
                "module_temporary_key": "module-a",
                "title": "Test forecasting",
                "description": "Test forecast behavior.",
                "objective": "Verify forecast accuracy.",
                "task_type": "functional",
                "requirement_ids": ["REQ-A"],
                "required_skills": ["Testing"],
                "technologies": ["pytest"],
                "tools": ["pytest"],
                "expected_output": "Forecast test report",
                "supporting_justification": "Testing is required for acceptance of the forecast.",
            },
        ],
        "dependencies": [{
            "source_temporary_key": "task-b",
            "prerequisite_temporary_key": "task-a",
        }],
        "deliverables": [{
            "temporary_key": "deliverable-a",
            "description": "Forecast application",
            "format_type": "application",
            "task_temporary_keys": ["task-a", "task-b"],
            "requirement_ids": ["REQ-A"],
        }],
        "acceptance_criteria": [
            {
                "temporary_key": "criterion-a",
                "description": "An ingestion endpoint accepts source data.",
                "task_temporary_key": "task-a",
            },
            {
                "temporary_key": "criterion-b",
                "description": "Forecast tests pass.",
                "deliverable_temporary_key": "deliverable-a",
            },
        ],
    })


def test_valid_plan_is_deterministic_and_reports_parallel_levels():
    findings, summary, counts = validate_project_plan(
        valid_payload(),
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    assert summary["valid"] is True
    assert counts["blocking"] == 0
    assert summary["topological_levels"] == {"0": ["task-a"], "1": ["task-b"]}
    assert findings == []


def test_duplicate_ids_unknown_refs_and_uncovered_requirements_are_found():
    payload = valid_payload()
    payload.tasks[1].temporary_key = "task-a"
    payload.dependencies[0].source_temporary_key = "task-a"
    payload.dependencies[0].prerequisite_temporary_key = "task-a"
    payload.tasks[0].requirement_ids = ["REQ-UNKNOWN"]
    payload.acceptance_criteria[1].temporary_key = "criterion-a"

    findings, summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A", "REQ-B"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    categories = {finding["category"] for finding in findings}
    assert "duplicate_id" in categories
    assert "invalid_requirement_reference" in categories
    assert "uncovered_requirement" in categories
    assert "self_dependency" in categories
    assert any(
        "acceptance criterion ID" in finding["description"]
        for finding in findings
    )
    assert summary["valid"] is False


def test_dependency_cycles_parallel_groups_and_unknown_dependency_keys():
    cyclic = valid_payload()
    cyclic.dependencies.append(cyclic.dependencies[0].model_copy(update={
        "source_temporary_key": "task-a",
        "prerequisite_temporary_key": "task-b",
    }))
    findings, summary, _counts = validate_project_plan(
        cyclic,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )
    assert "dependency_cycle" in {finding["category"] for finding in findings}
    assert summary["valid"] is False

    parallel = valid_payload()
    parallel.dependencies = []
    _findings, summary, _counts = validate_project_plan(
        parallel,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )
    assert summary["topological_levels"] == {"0": ["task-a", "task-b"]}

    cross_plan_reference = valid_payload()
    cross_plan_reference.dependencies[0].prerequisite_temporary_key = "other-plan-task"
    findings, summary, _counts = validate_project_plan(
        cross_plan_reference,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )
    assert "unsupported_task_reference" in {finding["category"] for finding in findings}
    assert summary["valid"] is False


def test_start_to_start_dependencies_remain_in_the_same_parallel_level():
    payload = valid_payload()
    payload.dependencies[0].dependency_type = "start_to_start"

    findings, summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    assert findings == []
    assert summary["topological_levels"] == {"0": ["task-a", "task-b"]}


def test_duplicate_dependency_edges_are_blocking_findings():
    payload = valid_payload()
    payload.dependencies.append(payload.dependencies[0].model_copy())
    findings, summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    assert "duplicate_dependency" in {
        finding["category"] for finding in findings
    }
    assert summary["valid"] is False


def test_orphan_modules_missing_outputs_and_acceptance_criteria_are_reported():
    payload = valid_payload()
    payload.modules.append(payload.modules[0].model_copy(update={
        "temporary_key": "module-empty",
        "name": "Unused module",
    }))
    payload.tasks[0].expected_output = "  "
    payload.tasks[0].module_temporary_key = "missing-module"
    payload.acceptance_criteria = []

    findings, _summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )
    categories = {finding["category"] for finding in findings}
    assert "orphan_module" in categories
    assert "invalid_module_reference" in categories
    assert "missing_task_output" in categories
    assert "missing_acceptance_criteria" in categories


def test_orphan_tasks_deliverables_and_invalid_deliverable_links_are_reported():
    payload = valid_payload()
    payload.tasks[1].requirement_ids = []
    payload.deliverables[0].task_temporary_keys = ["missing-task"]

    findings, _summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    categories = {finding["category"] for finding in findings}
    assert "orphan_task" in categories
    assert "invalid_deliverable_task_reference" in categories

    payload.deliverables[0].task_temporary_keys = []
    findings, _summary, _counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )
    assert "orphan_deliverable" in {finding["category"] for finding in findings}


def test_plans_without_eligible_requirements_are_not_valid():
    findings, summary, counts = validate_project_plan(
        valid_payload(),
        eligible_requirement_ids=set(),
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids={"REQ-A"},
    )

    assert "no_eligible_requirements" in {item["category"] for item in findings}
    assert summary["valid"] is False
    assert counts["blocking"] > 0


@pytest.mark.parametrize(
    ("provenance", "extraction_status", "expected"),
    [
        ("client_stated", "extracted", (True, "eligible")),
        ("document_extracted", "extracted", (True, "eligible")),
        ("ai_inferred", "extracted", (False, "ai_inferred")),
        ("client_stated", "needs_analysis", (False, "assumption_unconfirmed")),
        ("client_clarification", "extracted", (False, "unconfirmed_provenance")),
        ("client_stated", "unknown", (False, "unsupported_extraction_status")),
    ],
)
def test_requirement_eligibility_uses_only_phase4_confirmed_fields(
    provenance, extraction_status, expected
):
    assert _requirement_eligibility({
        "provenance": provenance,
        "extraction_status": extraction_status,
    }) == expected


@pytest.mark.parametrize(
    ("severity", "analysis_status", "expected"),
    [
        ("critical", "open", {"REQ-A"}),
        ("critical", "clarification_pending", {"REQ-A"}),
        ("critical", "answered", {"REQ-A"}),
        ("critical", "resolved", set()),
        ("high", "open", set()),
    ],
)
def test_only_unresolved_critical_phase4_findings_exclude_requirements(
    severity, analysis_status, expected
):
    findings = [{
        "severity": severity,
        "analysis_status": analysis_status,
        "related_requirement_ids": ["REQ-A"],
    }]
    assert _unresolved_critical_requirement_ids(findings) == expected


def test_supporting_task_limit_is_reported():
    payload = valid_payload()
    payload.tasks[0].task_type = "supporting"
    payload.tasks[0].supporting_justification = "Setup is required to implement the module."

    findings, _summary, counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A"},
        unresolved_critical_requirement_ids=set(),
    )

    assert any(item["category"] == "excessive_supporting_tasks" for item in findings)
    assert counts["blocking"] == 1


def test_ai_inferred_requirements_cannot_be_linked_into_a_confirmed_plan():
    payload = valid_payload()
    payload.modules[0].requirement_ids = ["REQ-AI"]
    payload.tasks[0].requirement_ids = ["REQ-AI"]
    payload.deliverables[0].requirement_ids = ["REQ-AI"]

    findings, summary, counts = validate_project_plan(
        payload,
        eligible_requirement_ids={"REQ-A"},
        known_requirement_ids={"REQ-A", "REQ-AI"},
        unresolved_critical_requirement_ids=set(),
    )

    assert sum(item["category"] == "ineligible_requirement_reference" for item in findings) == 3
    assert summary["valid"] is False
    assert counts["blocking"] >= 3


def test_plan_children_are_persisted_through_one_idempotent_rpc():
    plan_id = uuid4()
    calls = []

    class AtomicClient:
        def rpc(self, function_name, parameters):
            calls.append((function_name, parameters))
            return SimpleNamespace(
                execute=lambda: SimpleNamespace(data={
                    "plan_id": str(plan_id),
                    "created": False,
                })
            )

    payload = valid_payload()
    result = _persist_project_plan_atomically(
        AtomicClient(),
        actor_id="00000000-0000-4000-8000-000000000001",
        analysis_run_id=uuid4(),
        payload=payload,
        idempotency_hash="a" * 64,
        lifecycle="validated",
        summary={"valid": True},
        counts={"blocking": 0, "warnings": 0},
        bundle={"modules": [], "tasks": []},
    )

    assert result == {"plan_id": str(plan_id), "created": False}
    assert len(calls) == 1
    assert calls[0][0] == "persist_project_plan"
    assert calls[0][1]["p_bundle"] == {"modules": [], "tasks": []}


def test_plan_idempotency_hash_includes_immutable_source_references():
    payload = valid_payload()
    submission_id = uuid4()
    version_id = uuid4()
    extraction_run_id = uuid4()
    analysis_run_id = uuid4()
    base = _plan_idempotency_hash(
        payload,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
    )
    assert base == _plan_idempotency_hash(
        payload,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
    )
    assert base != _plan_idempotency_hash(
        payload,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=uuid4(),
    )


def test_idempotency_key_conflict_is_reported_as_http_409():
    class ConflictingClient:
        def rpc(self, _function_name, _parameters):
            raise APIError({
                "code": "22023",
                "message": "The idempotency key was used for a different plan",
            })

    with pytest.raises(HTTPException) as error:
        _persist_project_plan_atomically(
            ConflictingClient(),
            actor_id="00000000-0000-4000-8000-000000000001",
            analysis_run_id=uuid4(),
            payload=valid_payload(),
            idempotency_hash="a" * 64,
            lifecycle="validated",
            summary={"valid": True},
            counts={"blocking": 0, "warnings": 0},
            bundle={},
        )
    assert error.value.status_code == 409
