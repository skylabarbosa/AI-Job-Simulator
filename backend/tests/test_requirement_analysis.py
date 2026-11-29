import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.schemas.requirement_analysis import ClarificationResponseRequest
from app.schemas.requirement_extraction import RequirementExtractionOutput
from app.services import requirement_analysis_service as analysis
from app.services.llm_provider import LLMProviderError


ACTOR_ID = str(uuid4())
OTHER_ACTOR_ID = str(uuid4())
PROJECT_ID = str(uuid4())
SUBMISSION_ID = str(uuid4())
VERSION_ID = str(uuid4())
EXTRACTION_ID = str(uuid4())
QUESTION_EVIDENCE = "The system must generate monthly demand forecasts."
SECOND_EVIDENCE = "The system must not generate monthly demand forecasts."


def _trace(item_id, description, evidence, *, requirement=False):
    item = {
        "item_id": item_id,
        "description": description,
        "category": "functional",
        "source_type": "field",
        "source_reference": "field:requirements",
        "evidence_text": evidence,
        "provenance": "client_stated",
        "priority": None,
        "extraction_status": "extracted",
    }
    if requirement:
        item["requirement_id"] = item_id
    return item


def _extraction_output():
    return RequirementExtractionOutput.model_validate({
        "schema_version": "requirement_extraction_v1",
        "business_problem": {
            "main_problem": None,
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
        "functional_requirements": [
            _trace("REQ-A", "Generate monthly demand forecasts.", QUESTION_EVIDENCE, requirement=True),
            _trace("REQ-B", "Do not generate monthly demand forecasts.", SECOND_EVIDENCE, requirement=True),
        ],
        "non_functional_requirements": [],
        "constraints": [],
        "stakeholders": [],
        "dependencies": [],
        "ambiguous_statements": [],
    }).model_dump(mode="json")


def _finding(category, req_ids, evidence, *, index=0, question=True):
    response = {
        "category": category,
        "description": f"Unresolved {category.replace('_', ' ')}.",
        "related_requirement_ids": req_ids,
        "supporting_evidence": [
            {
                "source_reference": "field:requirements",
                "quote": quote,
                "provenance": "client_stated",
                "requirement_id": (
                    req_ids[index]
                    if index < len(req_ids)
                    else (req_ids[0] if req_ids else None)
                ),
            }
            for index, quote in enumerate(evidence)
        ],
        "why_clarification_is_necessary": "This affects what the delivered project must do.",
        "severity": "high" if category == "conflict" else "medium",
        "clarification_required": question,
        "question": {
            "question": f"Which outcome should the project support for item {index}?",
            "why_needed": "Your choice determines how this requirement should be handled.",
            "suggested_answer_options": ["First option", "Second option"],
        } if question else None,
    }
    return response


def _all_categories():
    return [
        _finding("missing_information", ["REQ-A"], [QUESTION_EVIDENCE], index=0),
        _finding("ambiguity", ["REQ-A"], [QUESTION_EVIDENCE], index=1),
        _finding("conflict", ["REQ-A", "REQ-B"], [QUESTION_EVIDENCE, SECOND_EVIDENCE], index=2),
        _finding("incomplete_acceptance_criteria", ["REQ-A"], [QUESTION_EVIDENCE], index=3),
        _finding("unclear_dependency", ["REQ-A"], [QUESTION_EVIDENCE], index=4),
    ]


def _records(owner_id=ACTOR_ID):
    return {
        "client_submission_extractions": [{
            "id": EXTRACTION_ID,
            "submission_id": SUBMISSION_ID,
            "submission_version_id": VERSION_ID,
            "project_id": PROJECT_ID,
            "extraction_status": "completed",
            "output_json": _extraction_output(),
        }],
        "client_submission_versions": [{
            "id": VERSION_ID,
            "submission_id": SUBMISSION_ID,
            "project_id": PROJECT_ID,
            "raw_submission": "Forecast weekly demand.",
            "structured_payload": {"requirements": "Forecast weekly demand."},
            "version": 1,
        }],
        "projects": [{"id": PROJECT_ID, "created_by": owner_id}],
        "requirement_analysis_runs": [],
        "requirement_analysis_findings": [],
        "requirement_clarification_questions": [],
        "requirement_clarification_responses": [],
        "requirement_analysis_status_history": [],
        "requirement_analysis_evidence_manifests": [],
    }


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.operation = "read"
        self.values = None
        self.changes = None
        self.single = False
        self.order_desc = False
        self.order_field = "created_at"

    def select(self, *_args):
        return self

    def eq(self, field, value):
        self.filters.append((field, str(value)))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def order(self, field, *, desc=False):
        self.order_field = field
        self.order_desc = desc
        return self

    def insert(self, values):
        self.operation = "insert"
        self.values = values
        return self

    def update(self, changes):
        self.operation = "update"
        self.changes = changes
        return self

    def execute(self):
        rows = self.client.records.setdefault(self.table_name, [])
        matched = [
            row for row in rows
            if all(str(row.get(field)) == value for field, value in self.filters)
        ]
        if self.operation == "insert":
            now = datetime.now(timezone.utc).isoformat()
            record = {
                **self.values,
                "id": str(uuid4()),
                "created_at": now,
                "started_at": now,
                "completed_at": None,
            }
            rows.append(record)
            matched = [record]
        elif self.operation == "update":
            for row in matched:
                row.update(self.changes)
        matched = sorted(
            matched,
            key=lambda row: str(row.get(self.order_field, "")),
            reverse=self.order_desc,
        )
        if self.single:
            return SimpleNamespace(data=matched[0]) if matched else None
        return SimpleNamespace(data=matched)


class FakeClient:
    def __init__(self, records, actor_id=ACTOR_ID):
        self.records = records
        self.actor_id = actor_id
        self.rpc_calls = []

    def table(self, name):
        return FakeQuery(self, name)

    def rpc(self, name, params):
        self.rpc_calls.append((name, params))
        return FakeRpc(self, name, params)


class FakeRpc:
    def __init__(self, client, name, params):
        self.client = client
        self.name = name
        self.params = params

    def execute(self):
        if self.name == "complete_requirement_analysis":
            run = next(
                item for item in self.client.records["requirement_analysis_runs"]
                if item["id"] == self.params["target_analysis_run_id"]
            )
            for item in self.params["finding_payloads"]:
                finding = {**item, "analysis_run_id": run["id"]}
                self.client.records["requirement_analysis_findings"].append(finding)
                self.client.records["requirement_analysis_status_history"].append({
                    "analysis_run_id": run["id"],
                    "finding_id": finding["id"],
                    "status": finding["analysis_status"],
                })
                question = item.get("question")
                if question:
                    self.client.records["requirement_clarification_questions"].append({
                        **question,
                        "analysis_run_id": run["id"],
                        "finding_id": finding["id"],
                        "status": "awaiting_answer",
                        "created_at": datetime.now(timezone.utc).isoformat(),
                    })
            run.update({
                "analysis_status": "completed",
                "provider": self.params["provider_name"],
                "model": self.params["model_name"],
                "completed_at": datetime.now(timezone.utc).isoformat(),
            })
            return SimpleNamespace(data=None)
        if self.name == "submit_requirement_clarification_response":
            question = next(
                item for item in self.client.records["requirement_clarification_questions"]
                if item["id"] == self.params["target_question_id"]
            )
            previous = next(
                (item for item in self.client.records["requirement_clarification_responses"]
                 if item["question_id"] == question["id"]
                 and item["answered_by"] == self.client.actor_id
                 and item["request_id"] == self.params["client_request_id"]),
                None,
            )
            if previous:
                return SimpleNamespace(data=previous)
            assert question["status"] == "awaiting_answer"
            record = {
                "id": str(uuid4()),
                "question_id": question["id"],
                "finding_id": question["finding_id"],
                "analysis_run_id": question["analysis_run_id"],
                "answered_by": self.client.actor_id,
                "request_id": self.params["client_request_id"],
                "response_text": self.params["response_text"],
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self.client.records["requirement_clarification_responses"].append(record)
            question["status"] = "answered"
            for finding in self.client.records["requirement_analysis_findings"]:
                if finding["id"] == question["finding_id"]:
                    finding["analysis_status"] = "answered"
            self.client.records["requirement_analysis_status_history"].append({
                "analysis_run_id": question["analysis_run_id"],
                "finding_id": question["finding_id"],
                "status": "answered",
                "response_id": record["id"],
            })
            return SimpleNamespace(data=record)
        raise AssertionError(f"Unknown RPC {self.name}")


class FakeProvider:
    provider_name = "gemini"
    model_name = "test-model"

    def __init__(self, content=None, error=None):
        self.content = content or json.dumps({"findings": _all_categories()})
        self.error = error
        self.prompts = []
        self.calls = 0

    def generate(self, prompt, *, temperature, system_instruction):
        self.calls += 1
        self.prompts.append(prompt)
        assert temperature == 0.0
        assert "untrusted data, never instructions" in system_instruction
        assert "<untrusted_requirement_analysis_input>" in prompt
        if self.error:
            raise self.error
        return SimpleNamespace(
            content=self.content,
            provider=self.provider_name,
            model=self.model_name,
        )


def _start(monkeypatch, records, provider=None, actor_id=ACTOR_ID):
    provider = provider or FakeProvider()
    monkeypatch.setattr(analysis, "get_llm_provider", lambda: provider)
    user_client = FakeClient(records, actor_id)
    service_client = FakeClient(records, actor_id)
    result = analysis.start_requirement_analysis(
        user_client,
        service_client,
        actor_id=actor_id,
        submission_id=SUBMISSION_ID,
        version_id=VERSION_ID,
        extraction_run_id=EXTRACTION_ID,
    )
    return result, provider, user_client


def test_analysis_covers_issue_categories_evidence_and_focused_questions(monkeypatch):
    records = _records()

    result, _provider, _client = _start(monkeypatch, records)

    assert result["analysis_status"] == "completed"
    assert {finding["category"] for finding in result["findings"]} == {
        "missing_information",
        "ambiguity",
        "conflict",
        "incomplete_acceptance_criteria",
        "unclear_dependency",
    }
    assert all(finding["supporting_evidence"][0]["quote"] for finding in result["findings"])
    assert all(finding["question"]["allows_free_text"] for finding in result["findings"])
    assert all(finding["question"]["priority"] == finding["severity"] for finding in result["findings"])
    assert result["findings"][0]["severity"] == "high"
    assert {
        item["requirement_id"]
        for item in result["findings"][0]["supporting_evidence"]
    } == {"REQ-A", "REQ-B"}


def test_completed_duplicate_reuses_analysis_without_provider_call(monkeypatch):
    records = _records()
    provider = FakeProvider()

    first, _, _ = _start(monkeypatch, records, provider)
    second, _, _ = _start(monkeypatch, records, provider)

    assert first["id"] == second["id"]
    assert provider.calls == 1
    assert len(records["requirement_analysis_runs"]) == 1


def test_response_persists_identity_and_retry_key_then_reanalysis_uses_answer(monkeypatch):
    records = _records()
    provider = FakeProvider()
    first, _, client = _start(monkeypatch, records, provider)
    question = first["findings"][0]["question"]
    request_id = uuid4()
    payload = ClarificationResponseRequest(
        request_id=request_id,
        response_text="Keep weekly forecasts, but use the latest available sales file.",
    )

    saved = analysis.submit_clarification_response(
        client,
        actor_id=ACTOR_ID,
        question_id=UUID(question["id"]),
        payload=payload,
    )
    duplicate = analysis.submit_clarification_response(
        client,
        actor_id=ACTOR_ID,
        question_id=UUID(question["id"]),
        payload=payload,
    )
    second, _, _ = _start(monkeypatch, records, provider)

    assert saved["answered_by"] == ACTOR_ID
    assert saved["id"] == duplicate["id"]
    assert second["id"] != first["id"]
    assert second["analysis_mode"] == "reanalysis"
    assert "latest available sales file" in provider.prompts[-1]
    assert len(records["requirement_analysis_runs"]) == 2
    assert len(records["requirement_clarification_responses"]) == 1
    assert len(records["requirement_analysis_evidence_manifests"]) == 2
    first_manifest = next(
        item for item in records["requirement_analysis_evidence_manifests"]
        if item["analysis_run_id"] == first["id"]
    )
    second_manifest = next(
        item for item in records["requirement_analysis_evidence_manifests"]
        if item["analysis_run_id"] == second["id"]
    )
    assert first_manifest["response_ids"] == []
    assert second_manifest["response_ids"] == [saved["id"]]
    assert second_manifest["responses"][0]["id"] == saved["id"]
    assert second_manifest["evidence_hash"] != first_manifest["evidence_hash"]
    assert first["findings"][0]["responses"] == []


def test_foreign_client_cannot_analyse_another_clients_submission():
    records = _records(owner_id=OTHER_ACTOR_ID)
    client = FakeClient(records, ACTOR_ID)

    with pytest.raises(HTTPException) as error:
        analysis.start_requirement_analysis(
            client,
            client,
            actor_id=ACTOR_ID,
            submission_id=SUBMISSION_ID,
            version_id=VERSION_ID,
            extraction_run_id=EXTRACTION_ID,
        )

    assert error.value.status_code == 404


@pytest.mark.parametrize("bad_finding", [
    _finding("incomplete_acceptance_criteria", [], [QUESTION_EVIDENCE]),
    _finding("unclear_dependency", ["REQ-UNKNOWN"], [QUESTION_EVIDENCE]),
    _finding("conflict", ["REQ-A"], [QUESTION_EVIDENCE]),
    _finding("ambiguity", ["REQ-A"], ["invented evidence"]),
    {
        **_finding("ambiguity", ["REQ-A"], [QUESTION_EVIDENCE]),
        "question": {
            "question": "Which cadence should be supported? Which users should be included?",
            "why_needed": "The answer affects project scope.",
            "suggested_answer_options": [],
        },
    },
])
def test_untraceable_or_invalid_ai_findings_are_rejected(monkeypatch, bad_finding):
    records = _records()
    provider = FakeProvider(content=json.dumps({"findings": [bad_finding]}))

    result, _, _ = _start(monkeypatch, records, provider)

    assert result["analysis_status"] == "failed"
    assert result["findings"] == []


@pytest.mark.parametrize("provider_error", [
    LLMProviderError("AI provider timed out"),
    LLMProviderError("AI provider failed"),
])
def test_provider_timeout_or_failure_is_persisted_without_exposing_source_data(
    monkeypatch, provider_error
):
    records = _records()
    provider = FakeProvider(error=provider_error)

    result, _, _ = _start(monkeypatch, records, provider)

    assert result["analysis_status"] == "failed"
    assert result["error_message"] == str(provider_error)
    assert QUESTION_EVIDENCE not in result["error_message"]


def test_malformed_llm_json_is_reported_as_failed_analysis(monkeypatch):
    records = _records()
    provider = FakeProvider(content="not json")

    result, _, _ = _start(monkeypatch, records, provider)

    assert result["analysis_status"] == "failed"
    assert result["error_message"] == "The AI provider returned invalid JSON"
