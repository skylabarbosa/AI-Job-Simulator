import json
from copy import deepcopy
from pathlib import Path

import jsonschema
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from main import app
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.project_planning import (
    ProjectPlan,
    project_plan_output_json_schema,
)


SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "schemas"
    / "project_plan_v1.schema.json"
)


def valid_output() -> dict:
    project_id = "00000000-0000-4000-8000-000000000001"
    module_id = "00000000-0000-4000-8000-000000000006"
    task_a_id = "00000000-0000-4000-8000-000000000007"
    task_b_id = "00000000-0000-4000-8000-000000000008"
    deliverable_id = "00000000-0000-4000-8000-000000000009"
    return {
        "schema_version": "project_plan_v1",
        "id": "00000000-0000-4000-8000-000000000012",
        "project_id": project_id,
        "source": {
            "analysis_run_id": "00000000-0000-4000-8000-000000000002",
            "evidence_manifest_id": "00000000-0000-4000-8000-000000000003",
            "evidence_hash": "a" * 64,
            "submission_id": "00000000-0000-4000-8000-000000000004",
            "submission_version_id": "00000000-0000-4000-8000-000000000005",
            "submission_version": 1,
            "submission_content_hash": "b" * 64,
        },
        "plan_version": 1,
        "status": "validated",
        "validation_summary": {
            "valid": True,
            "topological_levels": {"0": ["00000000-0000-4000-8000-000000000007"]},
            "eligible_requirement_count": 1,
            "covered_requirement_count": 1,
            "uncovered_requirement_count": 0,
            "supporting_task_limit": 0.25,
        },
        "blocking_findings_count": 0,
        "warning_count": 0,
        "created_at": "2026-11-27T00:00:00Z",
        "updated_at": "2026-11-27T00:00:00Z",
        "modules": [{
            "id": module_id,
            "name": "Forecasting",
            "description": "Build the forecasting module.",
            "objective": "Deliver accurate forecasts.",
            "requirement_ids": ["REQ-A"],
            "expected_outputs": ["Forecast API"],
            "position": 0,
        }],
        "tasks": [
            {
                "id": task_a_id,
                "module_id": module_id,
                "title": "Implement ingestion",
                "description": "Implement source ingestion.",
                "objective": "Load source sales data.",
                "task_type": "functional",
                "requirement_ids": ["REQ-A"],
                "required_skills": ["Python"],
                "technologies": ["FastAPI"],
                "tools": ["pytest"],
                "expected_output": "Working ingestion endpoint",
                "complexity": "medium",
                "status": "planned",
                "supporting_justification": None,
                "position": 0,
            },
            {
                "id": task_b_id,
                "module_id": module_id,
                "title": "Test forecasting",
                "description": "Test forecast behavior.",
                "objective": "Verify forecast accuracy.",
                "task_type": "functional",
                "requirement_ids": [],
                "required_skills": ["Testing"],
                "technologies": ["pytest"],
                "tools": ["pytest"],
                "expected_output": "Forecast test report",
                "complexity": "medium",
                "status": "ready",
                "supporting_justification": None,
                "position": 1,
            },
        ],
        "dependencies": [{
            "source_task_id": task_b_id,
            "prerequisite_task_id": task_a_id,
            "dependency_type": "finish_to_start",
        }],
        "deliverables": [{
            "id": deliverable_id,
            "description": "Forecast application",
            "format_type": "application",
            "requirement_ids": ["REQ-A"],
            "task_ids": [task_a_id, task_b_id],
        }],
        "acceptance_criteria": [
            {
                "id": "00000000-0000-4000-8000-000000000010",
                "description": "An ingestion endpoint accepts source data.",
                "task_id": task_a_id,
                "deliverable_id": None,
                "validation_metadata": {},
            },
            {
                "id": "00000000-0000-4000-8000-000000000011",
                "description": "Forecast tests pass.",
                "task_id": None,
                "deliverable_id": deliverable_id,
                "validation_metadata": {},
            },
        ],
        "requirements": [{
            "requirement_id": "REQ-A",
            "description": "The system forecasts demand.",
            "category": "functional",
            "provenance": "client_stated",
            "extraction_status": "extracted",
            "source_references": ["field:business_objectives.primary_objectives.0"],
            "eligible": True,
            "eligibility_reason": "eligible",
            "coverage_status": "covered",
            "module_ids": [module_id],
            "task_ids": [task_a_id],
        }],
        "findings": [],
    }


def validate_output(output: dict) -> ProjectPlan:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.FormatChecker(),
    ).validate(output)
    return ProjectPlan.model_validate(output)


def assert_invalid_output(output: dict) -> None:
    with pytest.raises((jsonschema.ValidationError, ValidationError)):
        validate_output(output)


def test_schema_matches_generated_response_model():
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert schema == project_plan_output_json_schema()
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert schema["$id"] == (
        "https://skillup.example/schemas/project_plan_v1.schema.json"
    )
    assert schema["additionalProperties"] is False
    assert "schema_version" in schema["required"]
    assert "idempotency_hash" not in schema["properties"]


def test_valid_persisted_plan_fixture_passes_published_schema():
    validated = validate_output(valid_output())
    assert validated.schema_version == "project_plan_v1"
    assert len(validated.dependencies) == 1
    assert validated.requirements[0].provenance == "client_stated"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda value: value["requirements"][0].pop("provenance"),
        lambda value: value.update(status="unknown"),
        lambda value: value["tasks"][0].update(status="unknown"),
        lambda value: value["modules"][0].update(requirement_ids=["REQ-MISSING"]),
        lambda value: value["dependencies"][0].update(
            prerequisite_task_id="00000000-0000-4000-8000-000000000099"
        ),
        lambda value: value["tasks"][0].pop("expected_output"),
        lambda value: value["acceptance_criteria"][0].pop("description"),
        lambda value: value.update(unexpected=True),
        lambda value: value.update(schema_version="project_plan_v2"),
    ],
)
def test_invalid_persisted_plan_fixtures_are_rejected(mutate):
    value = deepcopy(valid_output())
    mutate(value)
    assert_invalid_output(value)


def test_plan_read_api_round_trip_validates_against_published_schema(monkeypatch):
    import app.api.routes.project_planning as planning_route

    user_id = "00000000-0000-4000-8000-000000000099"
    context = AuthenticatedSupabaseContext(
        user=AuthenticatedUser(id=user_id),
        client=object(),
    )
    profile = UserProfile(id=user_id, role="business")
    app.dependency_overrides[get_authenticated_supabase_context] = lambda: context
    app.dependency_overrides[get_current_profile] = lambda: profile
    monkeypatch.setattr(
        planning_route,
        "get_project_plan",
        lambda *_args, **_kwargs: valid_output(),
    )
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/client-submissions/plans/"
                "00000000-0000-4000-8000-000000000012"
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    validate_output(response.json())


def test_plan_freshness_api_uses_authenticated_validation_boundary(monkeypatch):
    import app.api.routes.project_planning as planning_route

    user_id = "00000000-0000-4000-8000-000000000099"
    plan_id = "00000000-0000-4000-8000-000000000012"
    context = AuthenticatedSupabaseContext(
        user=AuthenticatedUser(id=user_id),
        client=object(),
    )
    profile = UserProfile(id=user_id, role="business")
    app.dependency_overrides[get_authenticated_supabase_context] = lambda: context
    app.dependency_overrides[get_current_profile] = lambda: profile
    monkeypatch.setattr(
        planning_route,
        "get_project_plan_freshness",
        lambda *_args, **_kwargs: {
            "plan_id": plan_id,
            "eligible": False,
            "reason": "analysis_superseded",
        },
    )
    try:
        with TestClient(app) as client:
            response = client.get(
                f"/api/client-submissions/plans/{plan_id}/freshness"
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "plan_id": plan_id,
        "eligible": False,
        "reason": "analysis_superseded",
    }
