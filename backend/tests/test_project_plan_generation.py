import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.prompts.project_planning import (
    PLANNING_SYSTEM_INSTRUCTION,
    build_project_planning_prompt,
)
from app.schemas.project_planning import (
    ProjectPlanGenerationRequest,
)
from app.services import project_plan_generation_service as generation
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
)
from app.services.project_planning_service import validate_project_plan


def _draft(project_name, requirement_id):
    return {
        "modules": [{
            "temporary_key": "module-1",
            "name": f"{project_name} work",
            "description": "Complete the client-confirmed project outcome.",
            "objective": "Deliver the requested result.",
            "requirement_ids": [requirement_id],
            "expected_outputs": ["Completed project output"],
            "position": 0,
        }],
        "tasks": [{
            "temporary_key": "task-1",
            "module_temporary_key": "module-1",
            "title": f"Complete {project_name} work",
            "description": "Carry out the work required by the cited client requirement.",
            "objective": "Produce a verifiable result.",
            "task_type": "functional",
            "requirement_ids": [requirement_id],
            "required_skills": ["Project delivery"],
            "technologies": [],
            "tools": [],
            "expected_output": "A verified project result",
            "complexity": "medium",
            "initial_status": "planned",
            "position": 0,
        }],
        "dependencies": [],
        "deliverables": [{
            "temporary_key": "deliverable-1",
            "description": "Completed project result",
            "format_type": "report",
            "task_temporary_keys": ["task-1"],
            "requirement_ids": [requirement_id],
        }],
        "acceptance_criteria": [{
            "temporary_key": "criterion-1",
            "description": "The project result meets the confirmed requirement.",
            "task_temporary_key": "task-1",
            "deliverable_temporary_key": None,
            "validation_metadata": {},
        }],
    }


@pytest.mark.parametrize(
    ("project_name", "requirement_id", "description"),
    [
        ("Retail sales analysis", "REQ-DATA", "Summarize quarterly sales performance."),
        ("Community web application", "REQ-WEB", "Allow members to register and share events."),
        ("Community garden program", "REQ-NONSOFT", "Deliver monthly volunteer planting sessions."),
    ],
)
def test_synthetic_domain_fixtures_validate_without_domain_hardcoding(
    project_name, requirement_id, description
):
    prompt = build_project_planning_prompt(
        source={"analysis_run_id": "analysis-fixture"},
        eligible_requirements=[{
            "requirement_id": requirement_id,
            "description": description,
            "provenance": "client_stated",
            "eligibility_reason": "eligible",
        }],
        excluded_requirements=[],
        analysis_findings=[],
        evidence_manifest={"id": "manifest-fixture", "responses": []},
        original_submission={"requirements": description},
    )
    response = _draft(project_name, requirement_id)
    parsed = generation._parse_generated_plan(
        json.dumps(response),
        idempotency_key="caller-key",
    )
    findings, summary, _counts = validate_project_plan(
        parsed,
        eligible_requirement_ids={requirement_id},
        known_requirement_ids={requirement_id},
        unresolved_critical_requirement_ids=set(),
    )

    assert findings == []
    assert summary["valid"] is True
    assert parsed.modules[0].name == f"{project_name} work"
    assert parsed.tasks[0].requirement_ids == [requirement_id]
    assert description in prompt
    assert "do not assume" in PLANNING_SYSTEM_INSTRUCTION


def test_prompt_contains_exact_analysis_evidence_and_excludes_ai_requirements():
    prompt = build_project_planning_prompt(
        source={"analysis_run_id": "analysis-exact"},
        eligible_requirements=[{
            "requirement_id": "REQ-CLIENT",
            "provenance": "client_stated",
            "description": "Publish a monthly volunteer schedule.",
        }],
        excluded_requirements=[{
            "requirement_id": "REQ-AI",
            "provenance": "ai_inferred",
            "eligibility_reason": "ai_inferred",
        }],
        analysis_findings=[{
            "severity": "critical",
            "analysis_status": "clarification_pending",
            "related_requirement_ids": ["REQ-CLIENT"],
        }],
        evidence_manifest={
            "id": "manifest-exact",
            "analysis_run_id": "analysis-exact",
            "responses": [],
            "evidence_hash": "e" * 64,
        },
        original_submission={"requirements": "Monthly volunteer schedule"},
    )

    assert "analysis-exact" in prompt
    assert "manifest-exact" in prompt
    assert "REQ-CLIENT" in prompt
    assert "clarification_pending" in prompt
    assert "REQ-AI" in prompt
    assert "do not assume" in PLANNING_SYSTEM_INSTRUCTION


def test_parser_overrides_model_idempotency_key_and_applies_plan_schema():
    response = _draft("Client project", "REQ-1")
    response["idempotency_key"] = "model-chosen-key"
    plan = generation._parse_generated_plan(
        json.dumps(response),
        idempotency_key="caller-chosen-key",
    )

    assert plan.idempotency_key == "caller-chosen-key"
    assert plan.plan_version == 1


def test_provider_transient_error_gets_one_bounded_retry(monkeypatch):
    response = json.dumps(_draft("Garden program", "REQ-1"))
    calls = []

    class Provider:
        def generate(self, _prompt, **_kwargs):
            calls.append(True)
            if len(calls) == 1:
                raise LLMProviderError("temporary")
            return SimpleNamespace(content=response)

    monkeypatch.setattr(generation, "get_llm_provider", lambda: Provider())
    plan = generation._generate_structured_plan(
        prompt="synthetic prompt",
        idempotency_key="request-1",
    )

    assert len(calls) == 2
    assert plan.tasks[0].title == "Complete Garden program work"


def test_malformed_model_output_uses_one_bounded_correction_attempt(monkeypatch):
    responses = iter([
        "not-json",
        json.dumps(_draft("Volunteer program", "REQ-1")),
    ])
    prompts = []

    class Provider:
        def generate(self, prompt, **_kwargs):
            prompts.append(prompt)
            return SimpleNamespace(content=next(responses))

    monkeypatch.setattr(generation, "get_llm_provider", lambda: Provider())
    plan = generation._generate_structured_plan(
        prompt="synthetic prompt",
        idempotency_key="request-1",
    )

    assert plan.modules[0].name == "Volunteer program work"
    assert len(prompts) == 2
    assert "correction_request" in prompts[1]


def test_persistent_malformed_output_is_rejected(monkeypatch):
    class Provider:
        def generate(self, _prompt, **_kwargs):
            return SimpleNamespace(content="not-json")

    monkeypatch.setattr(generation, "get_llm_provider", lambda: Provider())
    with pytest.raises(HTTPException) as error:
        generation._generate_structured_plan(
            prompt="synthetic prompt",
            idempotency_key="request-1",
        )

    assert getattr(error.value, "status_code", None) == 502


def test_generation_identity_binds_exact_sources_versions_and_prompt():
    request = ProjectPlanGenerationRequest(idempotency_key="request-1")
    identity = {
        "request": request,
        "analysis_run_id": uuid4(),
        "extraction_run_id": uuid4(),
        "evidence_manifest_id": uuid4(),
        "evidence_hash": "a" * 64,
        "submission_id": uuid4(),
        "version_id": uuid4(),
        "submission_hash": "b" * 64,
        "submission_version": 2,
    }
    original = generation._generation_identity_hash(**identity)

    assert original != generation._generation_identity_hash(
        **{**identity, "evidence_hash": "c" * 64}
    )
    assert original != generation._generation_identity_hash(
        **{**identity, "submission_version": 3}
    )
    assert original != generation._generation_identity_hash(
        **{**identity, "request": ProjectPlanGenerationRequest(idempotency_key="request-2")}
    )


class _FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.filters = {}
        self.single = False

    def select(self, _columns):
        return self

    def eq(self, column, value):
        self.filters[column] = str(value)
        return self

    def maybe_single(self):
        self.single = True
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, _count):
        return self

    def execute(self):
        rows = [
            row for row in self.rows
            if all(str(row.get(key)) == value for key, value in self.filters.items())
        ]
        return SimpleNamespace(data=(rows[0] if rows else None) if self.single else rows)


class _FakeUserClient:
    def __init__(self, rows):
        self.rows = rows

    def table(self, name):
        return _FakeQuery(self.rows.get(name, []))


class _FakeServiceClient:
    def __init__(self, run_id):
        self.run_id = run_id
        self.calls = []

    def rpc(self, name, parameters):
        self.calls.append((name, parameters))
        data = (
            {"run_id": str(self.run_id), "status": "processing", "claimed": True}
            if name == "claim_project_plan_generation"
            else None
        )
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=data))


def _generation_clients(*, analysis_status="completed", latest_analysis_id=None):
    actor_id = uuid4()
    project_id = uuid4()
    submission_id = uuid4()
    version_id = uuid4()
    extraction_id = uuid4()
    analysis_id = uuid4()
    manifest_id = uuid4()
    eligible = {
        "requirement_id": "REQ-OK",
        "description": "Deliver a monthly schedule.",
        "category": "functional",
        "source_reference": "field:requirements",
        "provenance": "client_stated",
        "extraction_status": "extracted",
    }
    excluded = {
        "requirement_id": "REQ-AI",
        "description": "AI inferred additional analytics.",
        "category": "functional",
        "source_reference": "field:requirements",
        "provenance": "ai_inferred",
        "extraction_status": "extracted",
    }
    unresolved = {
        "id": str(uuid4()),
        "analysis_run_id": str(analysis_id),
        "severity": "critical",
        "analysis_status": "clarification_pending",
        "related_requirement_ids": ["REQ-OPEN"],
    }
    rows = {
        "client_submission_extractions": [{
            "id": str(extraction_id),
            "submission_id": str(submission_id),
            "submission_version_id": str(version_id),
            "extraction_status": "completed",
            "output_json": {
                "functional_requirements": [eligible, excluded, {
                    **eligible,
                    "requirement_id": "REQ-OPEN",
                    "description": "Confirm the schedule audience.",
                }],
                "non_functional_requirements": [],
            },
        }],
        "requirement_analysis_runs": [{
            "id": str(analysis_id),
            "extraction_run_id": str(extraction_id),
            "submission_id": str(submission_id),
            "submission_version_id": str(version_id),
            "project_id": str(project_id),
            "requested_by": str(actor_id),
            "analysis_status": analysis_status,
            "evidence_hash": "a" * 64,
        }],
        "requirement_analysis_evidence_manifests": [{
            "id": str(manifest_id),
            "analysis_run_id": str(analysis_id),
            "evidence_hash": "a" * 64,
            "response_ids": [],
            "responses": [],
        }],
        "client_submission_versions": [{
            "id": str(version_id),
            "submission_id": str(submission_id),
            "project_id": str(project_id),
            "version": 4,
            "content_hash": "b" * 64,
            "structured_payload": {
                "requirements": "Deliver a monthly schedule.",
                "industry": "Community services",
            },
            "domain_key": "community",
        }],
        "projects": [{"id": str(project_id), "created_by": str(actor_id)}],
        "requirement_analysis_findings": [unresolved],
    }
    if latest_analysis_id is not None:
        rows["requirement_analysis_runs"].insert(0, {
            "id": str(latest_analysis_id),
            "project_id": str(project_id),
            "analysis_status": "completed",
            "completed_at": "later",
        })
    ids = {
        "actor_id": actor_id,
        "project_id": project_id,
        "submission_id": submission_id,
        "version_id": version_id,
        "extraction_id": extraction_id,
        "analysis_id": analysis_id,
        "manifest_id": manifest_id,
    }
    return _FakeUserClient(rows), ids


def test_generation_uses_the_selected_analysis_and_only_eligible_requirements(monkeypatch):
    user_client, ids = _generation_clients()
    run_id = uuid4()
    service_client = _FakeServiceClient(run_id)
    created = {}
    plan_output = _draft("Community schedule", "REQ-OK")
    prompts = []

    class Provider:
        def generate(self, prompt, **_kwargs):
            prompts.append(prompt)
            return SimpleNamespace(content=json.dumps(plan_output))

    monkeypatch.setattr(generation, "get_llm_provider", lambda: Provider())
    monkeypatch.setattr(generation, "create_project_plan", lambda *args, **kwargs: (
        created.update({"payload": kwargs["payload"], "kwargs": kwargs})
        or {"id": str(uuid4()), "status": "validated"}
    ))
    monkeypatch.setattr(
        generation,
        "get_project_plan",
        lambda *_args, **_kwargs: pytest.fail("A new generation must not read an existing plan"),
    )

    result = generation.generate_project_plan(
        user_client,
        service_client,
        actor_id=str(ids["actor_id"]),
        submission_id=ids["submission_id"],
        version_id=ids["version_id"],
        extraction_run_id=ids["extraction_id"],
        analysis_run_id=ids["analysis_id"],
        request=ProjectPlanGenerationRequest(idempotency_key="exact-source-key"),
    )

    prompt_body = prompts[0].split("<untrusted_project_planning_input>\n", 1)[1]
    prompt_body = prompt_body.split("\n</untrusted_project_planning_input>", 1)[0]
    prompt_data = json.loads(prompt_body)
    assert [item["requirement_id"] for item in prompt_data["eligible_client_confirmed_requirements"]] == ["REQ-OK"]
    assert {item["requirement_id"] for item in prompt_data["excluded_requirements"]} == {"REQ-AI", "REQ-OPEN"}
    assert prompt_data["exact_evidence_manifest"]["id"] == str(ids["manifest_id"])
    assert created["payload"].idempotency_key == "exact-source-key"
    assert created["kwargs"]["prompt_version"] == generation.PROMPT_VERSION
    assert service_client.calls[0][1]["p_analysis_run_id"] == str(ids["analysis_id"])
    assert service_client.calls[1][1]["p_status"] == "completed"
    assert result["status"] == "validated"


def test_generation_rejects_a_superseded_analysis_before_claim_or_llm(monkeypatch):
    user_client, ids = _generation_clients(latest_analysis_id=uuid4())
    service_client = _FakeServiceClient(uuid4())
    monkeypatch.setattr(
        generation,
        "get_llm_provider",
        lambda: pytest.fail("A stale analysis must be rejected before an LLM call"),
    )

    with pytest.raises(HTTPException) as error:
        generation.generate_project_plan(
            user_client,
            service_client,
            actor_id=str(ids["actor_id"]),
            submission_id=ids["submission_id"],
            version_id=ids["version_id"],
            extraction_run_id=ids["extraction_id"],
            analysis_run_id=ids["analysis_id"],
            request=ProjectPlanGenerationRequest(idempotency_key="stale-source-key"),
        )

    assert error.value.status_code == 409
    assert service_client.calls == []


def test_generation_rejects_incomplete_analysis_runs(monkeypatch):
    user_client, ids = _generation_clients(analysis_status="failed")
    service_client = _FakeServiceClient(uuid4())
    monkeypatch.setattr(
        generation,
        "get_llm_provider",
        lambda: pytest.fail("An incomplete analysis must not reach the LLM"),
    )

    with pytest.raises(HTTPException) as error:
        generation.generate_project_plan(
            user_client,
            service_client,
            actor_id=str(ids["actor_id"]),
            submission_id=ids["submission_id"],
            version_id=ids["version_id"],
            extraction_run_id=ids["extraction_id"],
            analysis_run_id=ids["analysis_id"],
            request=ProjectPlanGenerationRequest(idempotency_key="failed-source-key"),
        )

    assert error.value.status_code == 409
    assert service_client.calls == []


@pytest.mark.parametrize(
    ("provider_error", "status_code", "error_code"),
    [
        (LLMConfigurationError("missing configuration"), 503, "configuration_error"),
        (LLMTimeoutError("timeout"), 504, "provider_timeout"),
    ],
)
def test_provider_failures_are_persisted_with_clear_generation_status(
    monkeypatch, provider_error, status_code, error_code
):
    user_client, ids = _generation_clients()
    service_client = _FakeServiceClient(uuid4())

    def get_provider():
        raise provider_error

    monkeypatch.setattr(generation, "get_llm_provider", get_provider)

    with pytest.raises(HTTPException) as error:
        generation.generate_project_plan(
            user_client,
            service_client,
            actor_id=str(ids["actor_id"]),
            submission_id=ids["submission_id"],
            version_id=ids["version_id"],
            extraction_run_id=ids["extraction_id"],
            analysis_run_id=ids["analysis_id"],
            request=ProjectPlanGenerationRequest(idempotency_key="failure-state-key"),
        )

    assert error.value.status_code == status_code
    assert service_client.calls[-1][0] == "finish_project_plan_generation"
    assert service_client.calls[-1][1]["p_status"] == "failed"
    assert service_client.calls[-1][1]["p_error_code"] == error_code


def test_invalid_model_output_is_marked_failed_after_one_correction(monkeypatch):
    user_client, ids = _generation_clients()
    service_client = _FakeServiceClient(uuid4())
    prompts = []

    class Provider:
        def generate(self, prompt, **_kwargs):
            prompts.append(prompt)
            return SimpleNamespace(content="malformed")

    monkeypatch.setattr(generation, "get_llm_provider", lambda: Provider())

    with pytest.raises(HTTPException) as error:
        generation.generate_project_plan(
            user_client,
            service_client,
            actor_id=str(ids["actor_id"]),
            submission_id=ids["submission_id"],
            version_id=ids["version_id"],
            extraction_run_id=ids["extraction_id"],
            analysis_run_id=ids["analysis_id"],
            request=ProjectPlanGenerationRequest(idempotency_key="malformed-output-key"),
        )

    assert error.value.status_code == 502
    assert len(prompts) == 2
    assert service_client.calls[-1][1]["p_status"] == "failed"
    assert service_client.calls[-1][1]["p_error_code"] == "invalid_model_output"
