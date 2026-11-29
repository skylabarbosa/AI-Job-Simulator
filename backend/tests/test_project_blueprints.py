from __future__ import annotations

import copy
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import jsonschema
import pytest
from fastapi import HTTPException

from app.prompts.project_blueprint import BLUEPRINT_SYSTEM_INSTRUCTION
from app.schemas.project_blueprints import (
    ProjectBlueprintGenerateRequest,
    ProjectBlueprintContent,
)
from app.schemas.project_planning import ProjectPlan
from app.schemas.requirement_extraction import RequirementExtractionOutput
from app.services import project_blueprint_service as blueprint_service
from app.services.llm_provider import LLMProviderError, LLMTimeoutError


ACTOR_ID = "10000000-0000-4000-8000-000000000001"
BLUEPRINT_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "docs"
    / "schemas"
    / "project_blueprint_v1.schema.json"
)


def _source():
    project_id = uuid4()
    submission_id = uuid4()
    version_id = uuid4()
    analysis_id = uuid4()
    manifest_id = uuid4()
    plan_id = uuid4()
    module_id = uuid4()
    task_id = uuid4()
    deliverable_id = uuid4()
    criterion_id = uuid4()
    requirement_id = "REQ-CLIENT-1"
    now = datetime.now(timezone.utc)
    evidence_hash = "a" * 64
    content_hash = "b" * 64

    plan = ProjectPlan.model_validate({
        "schema_version": "project_plan_v1",
        "id": str(plan_id),
        "project_id": str(project_id),
        "source": {
            "analysis_run_id": str(analysis_id),
            "evidence_manifest_id": str(manifest_id),
            "evidence_hash": evidence_hash,
            "submission_id": str(submission_id),
            "submission_version_id": str(version_id),
            "submission_version": 1,
            "submission_content_hash": content_hash,
        },
        "plan_version": 1,
        "status": "validated",
        "validation_summary": {
            "valid": True,
            "topological_levels": {"0": [str(task_id)]},
            "eligible_requirement_count": 1,
            "covered_requirement_count": 1,
            "uncovered_requirement_count": 0,
            "supporting_task_limit": 0.25,
        },
        "blocking_findings_count": 0,
        "warning_count": 0,
        "created_at": now.isoformat(),
        "updated_at": now.isoformat(),
        "modules": [{
            "id": str(module_id),
            "name": "Client scheduling",
            "description": "Deliver the requested schedule.",
            "objective": "Provide the client-confirmed schedule.",
            "requirement_ids": [requirement_id],
            "expected_outputs": ["A published schedule"],
            "position": 0,
        }],
        "tasks": [{
            "id": str(task_id),
            "module_id": str(module_id),
            "title": "Prepare schedule",
            "description": "Prepare the requested volunteer schedule.",
            "objective": "Produce the schedule for client use.",
            "task_type": "functional",
            "requirement_ids": [requirement_id],
            "required_skills": ["Scheduling"],
            "technologies": [],
            "tools": [],
            "expected_output": "A volunteer schedule",
            "complexity": "medium",
            "status": "planned",
            "supporting_justification": None,
            "position": 0,
        }],
        "dependencies": [],
        "deliverables": [{
            "id": str(deliverable_id),
            "description": "Volunteer schedule",
            "format_type": "document",
            "requirement_ids": [requirement_id],
            "task_ids": [str(task_id)],
        }],
        "acceptance_criteria": [{
            "id": str(criterion_id),
            "description": "Schedule includes the requested activities.",
            "task_id": str(task_id),
            "deliverable_id": str(deliverable_id),
            "validation_metadata": {"check": "client review"},
        }],
        "requirements": [{
            "requirement_id": requirement_id,
            "description": "Publish a monthly volunteer schedule.",
            "category": "functional",
            "provenance": "client_stated",
            "extraction_status": "extracted",
            "source_references": ["field:requirements"],
            "eligible": True,
            "eligibility_reason": "eligible",
            "coverage_status": "covered",
            "module_ids": [str(module_id)],
            "task_ids": [str(task_id)],
        }],
        "findings": [],
    })
    extraction = RequirementExtractionOutput.model_validate({
        "schema_version": "requirement_extraction_v1",
        "business_problem": {
            "main_problem": {
                "item_id": "problem-1",
                "description": "Scheduling is manual.",
                "category": "business_problem",
                "source_type": "field",
                "source_reference": "field:business_problem",
                "evidence_text": "Scheduling is manual.",
                "provenance": "client_stated",
                "priority": None,
                "extraction_status": "extracted",
            },
            "current_situation": None,
            "challenges": [],
            "intended_outcome": None,
        },
        "business_objectives": {
            "primary_objectives": [],
            "secondary_objectives": [],
            "expected_outcomes": [],
            "success_criteria": [],
        },
        "functional_requirements": [{
            "item_id": "req-item-1",
            "requirement_id": requirement_id,
            "description": "Publish a monthly volunteer schedule.",
            "category": "functional",
            "source_type": "field",
            "source_reference": "field:requirements",
            "evidence_text": "Publish a monthly volunteer schedule.",
            "provenance": "client_stated",
            "priority": None,
            "extraction_status": "extracted",
        }],
        "non_functional_requirements": [],
        "constraints": [],
        "stakeholders": [],
        "dependencies": [],
        "ambiguous_statements": [],
    })
    source = {
        "project": {"id": str(project_id), "name": "Community garden"},
        "plan": plan,
        "analysis": {
            "id": str(analysis_id),
            "extraction_run_id": str(uuid4()),
        },
        "manifest": {
            "id": str(manifest_id),
            "analysis_run_id": str(analysis_id),
            "evidence_hash": evidence_hash,
            "response_ids": [],
            "responses": [],
        },
        "version": {
            "id": str(version_id),
            "version": 1,
            "content_hash": content_hash,
            "structured_payload": {
                "project_title": "Community garden",
                "business_problem": "Scheduling is manual.",
                "industry": "Community services",
                "current_situation": "Volunteers use email.",
                "expected_outcome": "Publish a monthly schedule.",
                "requirements": "Publish a monthly volunteer schedule.",
                "constraints": "Do not disclose volunteer contact information.",
            },
        },
        "extraction": extraction,
        "source_requirements": [
            (extraction.functional_requirements[0], "functional"),
        ],
        "analysis_findings": [],
    }
    return source


def _content(source):
    task_id = str(source["plan"].tasks[0].id)
    raw = blueprint_service._build_content(source, task_order=[task_id])
    return ProjectBlueprintContent.model_validate(raw).model_dump(mode="json")


class _Response:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, rows):
        self.rows = rows
        self.filters = {}
        self.single = False

    def select(self, _columns):
        return self

    def eq(self, column, value):
        self.filters[column] = value
        return self

    def maybe_single(self):
        self.single = True
        return self

    def execute(self):
        rows = [
            row for row in self.rows
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]
        return _Response((rows[0] if rows else None) if self.single else rows)


class _UserClient:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _Query(self.tables.get(name, []))


class _ServiceClient:
    def __init__(self, *, claim=None):
        self.claim = claim or {
            "blueprint_id": str(uuid4()),
            "blueprint_version": 1,
            "generation_status": "pending",
            "claimed": True,
        }
        self.calls = []

    def rpc(self, name, args):
        self.calls.append((name, args))
        if name == "claim_project_blueprint_generation":
            result = self.claim
        elif name == "persist_project_blueprint":
            result = {"blueprint_id": args["p_blueprint_id"]}
        else:
            result = None
        return SimpleNamespace(execute=lambda: _Response(result))


def _source_tables(source, actor_id=ACTOR_ID):
    plan = source["plan"]
    extraction_id = source["analysis"]["extraction_run_id"]
    return {
        "projects": [{
            "id": str(plan.project_id),
            "name": source["project"]["name"],
            "created_by": actor_id,
        }],
        "requirement_analysis_runs": [{
            "id": str(plan.source.analysis_run_id),
            "project_id": str(plan.project_id),
            "submission_id": str(plan.source.submission_id),
            "submission_version_id": str(plan.source.submission_version_id),
            "requested_by": actor_id,
            "extraction_run_id": extraction_id,
            "evidence_hash": plan.source.evidence_hash,
            "analysis_status": "completed",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }],
        "requirement_analysis_evidence_manifests": [{
            **source["manifest"],
        }],
        "client_submission_versions": [{
            "id": str(plan.source.submission_version_id),
            "submission_id": str(plan.source.submission_id),
            "project_id": str(plan.project_id),
            "version": plan.source.submission_version,
            "content_hash": plan.source.submission_content_hash,
            "structured_payload": {},
        }],
        "client_submission_extractions": [{
            "id": extraction_id,
            "submission_id": str(plan.source.submission_id),
            "submission_version_id": str(plan.source.submission_version_id),
            "project_id": str(plan.project_id),
            "extraction_status": "completed",
            "output_json": source["extraction"].model_dump(mode="json"),
        }],
        "requirement_analysis_findings": [],
    }


def test_blueprint_content_preserves_phase4_and_plan_traceability():
    source = _source()
    content = _content(source)
    plan = source["plan"]

    assert content["schema_version"] == "project_blueprint_v1"
    assert content["project"]["id"] == str(plan.project_id)
    assert content["source"]["submission_id"] == str(plan.source.submission_id)
    assert content["source"]["analysis_run_id"] == str(plan.source.analysis_run_id)
    assert content["traceability"]["requirements"][0]["id"] == "REQ-CLIENT-1"
    assert content["traceability"]["modules"][0]["id"] == str(plan.modules[0].id)
    assert content["traceability"]["tasks"][0]["id"] == str(plan.tasks[0].id)
    assert content["traceability"]["deliverables"][0]["id"] == str(plan.deliverables[0].id)
    assert content["acceptance_criteria"] == content["evaluation_criteria"]
    assert content["overview"]["original_submission"]["industry"] == "Community services"
    assert blueprint_service.validate_project_blueprint(
        content, source_requirements=source["source_requirements"], plan=plan
    ) == []


def test_blueprint_contract_schema_accepts_content_and_matches_model():
    from app.schemas.project_blueprints import project_blueprint_output_json_schema

    schema = json.loads(BLUEPRINT_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.FormatChecker(),
    ).validate(_content(_source()))
    assert schema == project_blueprint_output_json_schema()


def test_deterministic_validator_flags_duplicate_or_unsupported_plan_items():
    source = _source()
    content = _content(source)
    content["tasks"].append(copy.deepcopy(content["tasks"][0]))
    content["functional_requirements"][0]["id"] = "REQ-UNSUPPORTED"
    content["scope"]["included_requirement_ids"] = ["REQ-UNSUPPORTED"]
    content["traceability"]["tasks"] = []
    content["dependencies"] = [{
        "source_task_id": str(uuid4()),
        "prerequisite_task_id": str(uuid4()),
        "dependency_type": "finish_to_start",
    }]

    findings = blueprint_service.validate_project_blueprint(
        content, source_requirements=source["source_requirements"], plan=source["plan"]
    )
    codes = {item["code"] for item in findings}
    assert "duplicate_tasks_id" in codes
    assert "tasks_source_mismatch" in codes
    assert "requirement_set_mismatch" in codes
    assert "unsupported_requirement" in codes
    assert "orphan_dependency" in codes
    assert "scope_source_mismatch" in codes
    assert "traceability_mismatch" in codes


def test_validator_detects_invalid_task_order_and_missing_required_sections():
    source = _source()
    content = _content(source)
    content["task_execution_order"] = []
    del content["dependencies"]

    findings = blueprint_service.validate_project_blueprint(
        content, source_requirements=source["source_requirements"], plan=source["plan"]
    )
    codes = {item["code"] for item in findings}
    assert "missing_or_malformed_section" in codes
    assert "task_order_mismatch" in codes


def test_validator_reports_malformed_sections_without_crashing():
    source = _source()
    content = _content(source)
    content["modules"] = ["unsupported"]
    content["tasks"] = None

    findings = blueprint_service.validate_project_blueprint(
        content, source_requirements=source["source_requirements"], plan=source["plan"]
    )
    assert "missing_or_malformed_section" in {item["code"] for item in findings}


def test_source_eligibility_checks_ownership_plan_status_and_freshness(monkeypatch):
    source = _source()
    plan = source["plan"]
    user = _UserClient(_source_tables(source))
    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan",
        lambda *_args, **_kwargs: plan.model_dump(mode="json"),
    )
    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan_freshness",
        lambda *_args, **_kwargs: {"eligible": True, "reason": "current"},
    )

    loaded = blueprint_service._load_eligible_source(
        user,
        actor_id=ACTOR_ID,
        project_id=plan.project_id,
        plan_id=plan.id,
    )
    assert loaded["plan"].id == plan.id

    with pytest.raises(HTTPException) as error:
        blueprint_service._load_eligible_source(
            user, actor_id=str(uuid4()), project_id=plan.project_id, plan_id=plan.id
        )
    assert error.value.status_code == 404

    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan_freshness",
        lambda *_args, **_kwargs: {"eligible": False, "reason": "analysis_superseded"},
    )
    with pytest.raises(HTTPException) as error:
        blueprint_service._load_eligible_source(
            user, actor_id=ACTOR_ID, project_id=plan.project_id, plan_id=plan.id
        )
    assert error.value.status_code == 409


def test_source_eligibility_rejects_invalid_plan_and_manifest(monkeypatch):
    source = _source()
    plan = source["plan"]
    user = _UserClient(_source_tables(source))
    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan_freshness",
        lambda *_args, **_kwargs: {"eligible": True, "reason": "current"},
    )
    invalid_plan = plan.model_copy(update={"status": "invalid"})
    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan",
        lambda *_args, **_kwargs: invalid_plan.model_dump(mode="json"),
    )
    with pytest.raises(HTTPException) as error:
        blueprint_service._load_eligible_source(
            user, actor_id=ACTOR_ID, project_id=plan.project_id, plan_id=plan.id
        )
    assert error.value.status_code == 409

    monkeypatch.setattr(
        blueprint_service,
        "get_project_plan",
        lambda *_args, **_kwargs: plan.model_dump(mode="json"),
    )
    broken = _source_tables(source)
    broken["requirement_analysis_evidence_manifests"][0]["evidence_hash"] = "c" * 64
    with pytest.raises(HTTPException) as error:
        blueprint_service._load_eligible_source(
            _UserClient(broken),
            actor_id=ACTOR_ID,
            project_id=plan.project_id,
            plan_id=plan.id,
        )
    assert error.value.status_code == 409


def test_generation_atomically_persists_content_and_validation(monkeypatch):
    source = _source()
    plan = source["plan"]
    service = _ServiceClient()
    persisted_row = {
        "id": service.claim["blueprint_id"],
        "project_id": str(plan.project_id),
        "source_submission_id": str(plan.source.submission_id),
        "source_submission_version_id": str(plan.source.submission_version_id),
        "source_analysis_run_id": str(plan.source.analysis_run_id),
        "source_evidence_manifest_id": str(plan.source.evidence_manifest_id),
        "source_plan_id": str(plan.id),
        "source_plan_version": plan.plan_version,
        "source_evidence_hash": plan.source.evidence_hash,
        "source_submission_hash": plan.source.submission_content_hash,
        "source_plan_hash": "d" * 64,
        "blueprint_version": 1,
        "schema_version": "project_blueprint_v1",
        "prompt_version": "project-blueprint-v1",
        "generation_provider": "gemini",
        "generation_model": "test-model",
        "created_by": ACTOR_ID,
        "lifecycle_status": "valid",
        "generation_status": "generated",
        "validation_status": "valid",
        "content": _content(source),
        "content_hash": "e" * 64,
        "validation_findings": [],
        "error_code": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    monkeypatch.setattr(blueprint_service, "_load_eligible_source", lambda *_a, **_kw: source)
    monkeypatch.setattr(
        blueprint_service,
        "get_llm_provider",
        lambda: SimpleNamespace(generate=lambda *_a, **_kw: SimpleNamespace(
            content=json.dumps({"task_order": [str(plan.tasks[0].id)]}),
            provider="gemini",
            model="test-model",
        )),
    )
    monkeypatch.setattr(
        blueprint_service,
        "get_project_blueprint",
        lambda *_a, **_kw: persisted_row,
    )

    result = blueprint_service.generate_project_blueprint(
        object(),
        service,
        actor_id=ACTOR_ID,
        project_id=plan.project_id,
        plan_id=plan.id,
        request=ProjectBlueprintGenerateRequest(idempotency_key="request-1"),
    )

    rpc_names = [name for name, _ in service.calls]
    assert rpc_names == [
        "claim_project_blueprint_generation",
        "persist_project_blueprint",
    ]
    persistence = service.calls[-1][1]
    assert persistence["p_content"]["schema_version"] == "project_blueprint_v1"
    assert persistence["p_content_hash"] == blueprint_service._canonical_hash(persistence["p_content"])
    assert persistence["p_validation_status"] == "valid"
    assert persistence["p_validation_findings"] == []
    assert persistence["p_generation_provider"] == "gemini"
    assert result["generation_status"] == "generated"


def test_unsupported_provider_task_order_is_persisted_as_invalid(monkeypatch):
    source = _source()
    plan = source["plan"]
    service = _ServiceClient()
    persisted_row = {
        "id": service.claim["blueprint_id"],
        "project_id": str(plan.project_id),
        "source_submission_id": str(plan.source.submission_id),
        "source_submission_version_id": str(plan.source.submission_version_id),
        "source_analysis_run_id": str(plan.source.analysis_run_id),
        "source_evidence_manifest_id": str(plan.source.evidence_manifest_id),
        "source_plan_id": str(plan.id),
        "source_plan_version": plan.plan_version,
        "source_evidence_hash": plan.source.evidence_hash,
        "source_submission_hash": plan.source.submission_content_hash,
        "source_plan_hash": "d" * 64,
        "blueprint_version": 1,
        "schema_version": "project_blueprint_v1",
        "prompt_version": "project-blueprint-v1",
        "generation_provider": "gemini",
        "generation_model": "test-model",
        "created_by": ACTOR_ID,
        "lifecycle_status": "invalid",
        "generation_status": "generated",
        "validation_status": "invalid",
        "content": {},
        "content_hash": "e" * 64,
        "validation_findings": [],
        "error_code": None,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    monkeypatch.setattr(blueprint_service, "_load_eligible_source", lambda *_a, **_kw: source)
    monkeypatch.setattr(
        blueprint_service,
        "get_llm_provider",
        lambda: SimpleNamespace(generate=lambda *_a, **_kw: SimpleNamespace(
            content=json.dumps({"task_order": [str(uuid4())]}),
            provider="gemini",
            model="test-model",
        )),
    )
    monkeypatch.setattr(
        blueprint_service,
        "get_project_blueprint",
        lambda *_a, **_kw: persisted_row,
    )

    result = blueprint_service.generate_project_blueprint(
        object(),
        service,
        actor_id=ACTOR_ID,
        project_id=plan.project_id,
        plan_id=plan.id,
        request=ProjectBlueprintGenerateRequest(idempotency_key="unsupported-task"),
    )

    persistence = service.calls[-1][1]
    assert persistence["p_validation_status"] == "invalid"
    assert any(
        finding["code"] == "task_order_mismatch"
        for finding in persistence["p_validation_findings"]
    )
    assert result["lifecycle_status"] == "invalid"


@pytest.mark.parametrize(
    ("failure", "error_code", "status_code"),
    [
        (LLMTimeoutError("timeout"), "provider_timeout", 504),
        (LLMProviderError("unavailable"), "provider_unavailable", 502),
    ],
)
def test_provider_failures_are_reported_and_recorded(monkeypatch, failure, error_code, status_code):
    source = _source()
    plan = source["plan"]
    service = _ServiceClient()
    monkeypatch.setattr(blueprint_service, "_load_eligible_source", lambda *_a, **_kw: source)
    monkeypatch.setattr(
        blueprint_service,
        "get_llm_provider",
        lambda: SimpleNamespace(generate=lambda *_a, **_kw: (_ for _ in ()).throw(failure)),
    )
    with pytest.raises(HTTPException) as error:
        blueprint_service.generate_project_blueprint(
            object(),
            service,
            actor_id=ACTOR_ID,
            project_id=plan.project_id,
            plan_id=plan.id,
            request=ProjectBlueprintGenerateRequest(idempotency_key="request-1"),
        )
    assert error.value.status_code == status_code
    assert service.calls[-1][0] == "finish_project_blueprint_generation"
    assert service.calls[-1][1]["p_error_code"] == error_code


def test_malformed_provider_response_is_rejected(monkeypatch):
    source = _source()
    plan = source["plan"]
    service = _ServiceClient()
    monkeypatch.setattr(blueprint_service, "_load_eligible_source", lambda *_a, **_kw: source)
    monkeypatch.setattr(
        blueprint_service,
        "get_llm_provider",
        lambda: SimpleNamespace(generate=lambda *_a, **_kw: SimpleNamespace(
            content="not-json",
            provider="gemini",
            model="test-model",
        )),
    )
    with pytest.raises(HTTPException) as error:
        blueprint_service.generate_project_blueprint(
            object(),
            service,
            actor_id=ACTOR_ID,
            project_id=plan.project_id,
            plan_id=plan.id,
            request=ProjectBlueprintGenerateRequest(idempotency_key="request-1"),
        )
    assert error.value.status_code == 502
    assert service.calls[-1][1]["p_error_code"] == "invalid_model_output"


def test_concurrent_idempotency_claim_does_not_run_provider_twice(monkeypatch):
    source = _source()
    plan = source["plan"]
    service = _ServiceClient(claim={
        "blueprint_id": str(uuid4()),
        "blueprint_version": 1,
        "generation_status": "pending",
        "claimed": False,
    })
    monkeypatch.setattr(blueprint_service, "_load_eligible_source", lambda *_a, **_kw: source)
    monkeypatch.setattr(
        blueprint_service,
        "get_llm_provider",
        lambda: pytest.fail("A concurrent request must not invoke the provider"),
    )
    with pytest.raises(HTTPException) as error:
        blueprint_service.generate_project_blueprint(
            object(),
            service,
            actor_id=ACTOR_ID,
            project_id=plan.project_id,
            plan_id=plan.id,
            request=ProjectBlueprintGenerateRequest(idempotency_key="same-key"),
        )
    assert error.value.status_code == 409
    assert len(service.calls) == 1


def test_blueprint_prompt_only_allows_source_task_reordering():
    assert "Return exactly one JSON object" in BLUEPRINT_SYSTEM_INSTRUCTION
    assert "Do not write descriptions or add" in BLUEPRINT_SYSTEM_INSTRUCTION
