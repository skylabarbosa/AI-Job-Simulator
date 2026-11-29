from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.api.routes import learner_client_agent as learner_route
from app.core.auth import AuthenticatedSupabaseContext
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.services import learner_client_agent_context as context_service
from app.services import learner_client_agent_service as agent_service
from app.services import learner_client_conversation_service as conversation_service


LEARNER_ID = str(uuid4())
OTHER_LEARNER_ID = str(uuid4())


def test_require_learner_rejects_business_and_accepts_learner():
    with pytest.raises(HTTPException) as rejected:
        learner_route._require_learner(
            UserProfile(id=LEARNER_ID, role="business")
        )
    assert rejected.value.status_code == 403

    learner_route._require_learner(
        UserProfile(id=LEARNER_ID, role="learner")
    )


def test_exact_release_and_task_relationship_validation(monkeypatch):
    project_id = uuid4()
    active_release = uuid4()
    old_release = uuid4()
    task_id = uuid4()

    monkeypatch.setattr(
        context_service,
        "require_active_published_project",
        lambda _client, project_id: {
            "id": str(project_id),
            "name": "Synthetic project",
            "status": "active",
            "published_release_id": str(active_release),
        },
    )
    monkeypatch.setattr(
        context_service,
        "get_learner_published_blueprint",
        lambda _client, project_id: {
            "id": str(uuid4()),
            "release_id": str(active_release),
            "blueprint_version": 1,
            "content_hash": "a" * 64,
            "content": {
                "schema_version": "project_blueprint_v1",
                "project": {"id": str(project_id), "name": "Synthetic project"},
                "source": {
                    "submission_id": str(uuid4()), "submission_version_id": str(uuid4()),
                    "submission_version": 1, "analysis_run_id": str(uuid4()),
                    "evidence_manifest_id": str(uuid4()), "evidence_hash": "a" * 64,
                    "plan_id": str(uuid4()), "plan_version": 1,
                    "plan_schema_version": "project_plan_v1",
                    "submission_content_hash": "b" * 64,
                },
                "overview": {
                    "business_problem": None, "background": None, "challenges": [],
                    "intended_outcome": None, "objectives": [],
                    "expected_outcomes": [], "success_criteria": [],
                    "stakeholders_and_users": [], "original_submission": {},
                    "missing_information": [],
                },
                "scope": {
                    "included_requirement_ids": [], "excluded_requirements": [],
                    "explicit_exclusions": [], "exclusions_missing": False,
                },
                "functional_requirements": [], "non_functional_requirements": [],
                "modules": [], "tasks": [], "task_execution_order": [],
                "dependencies": [],
                "skills_and_technologies": {
                    "required_skills": [], "technologies": [], "tools": [],
                },
                "resources": {
                    "client_provided": [], "optional_datasets": [],
                    "optional_datasets_missing": False,
                },
                "deliverables": [], "acceptance_criteria": [],
                "constraints_and_assumptions": {
                    "constraints": [], "assumptions": [], "assumptions_missing": False,
                },
                "risks_and_unresolved_items": [],
                "evaluation_criteria": [],
                "traceability": {
                    "submission": {}, "analysis_run_id": str(uuid4()),
                    "evidence_manifest_id": str(uuid4()), "plan": {},
                    "requirements": [], "modules": [], "tasks": [],
                    "deliverables": [], "acceptance_criteria": [],
                },
            },
        },
    )

    with pytest.raises(HTTPException) as rejected:
        context_service.resolve_active_project_release(
            object(),
            project_id=project_id,
            release_id=old_release,
        )
    assert rejected.value.status_code == 409


class _EmptyTaskQuery:
    def __init__(self):
        self._single = False

    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def maybe_single(self):
        self._single = True
        return self

    def execute(self):
        return SimpleNamespace(data=None)


class _UnauthorizedTaskClient:
    def table(self, _name):
        return _EmptyTaskQuery()


def test_unrelated_task_is_rejected():
    with pytest.raises(HTTPException) as rejected:
        context_service.resolve_project_task(
            _UnauthorizedTaskClient(),
            project_id=uuid4(),
            release_id=uuid4(),
            task_id=uuid4(),
        )
    assert rejected.value.status_code == 404


def test_invalid_provider_output_is_rejected(monkeypatch):
    monkeypatch.setattr(
        agent_service,
        "get_llm_provider",
        lambda: SimpleNamespace(
            generate=lambda *_args, **_kwargs: SimpleNamespace(
                content='{"answer":"not valid"}',
                provider="gemini",
                model="test-model",
            )
        ),
    )
    with pytest.raises(HTTPException) as rejected:
        agent_service.generate_learner_client_answer(
            question="What are the requirements?",
            history=[],
            concise_context={"project": {"project_name": "Test"}},
            detail_context={"retrieval_intent": "requirement"},
        )
    assert rejected.value.status_code == 503


def test_provider_configuration_failure_is_visible(monkeypatch):
    def unavailable():
        raise agent_service.LLMConfigurationError("missing provider")

    monkeypatch.setattr(agent_service, "get_llm_provider", unavailable)
    with pytest.raises(HTTPException) as rejected:
        agent_service.generate_learner_client_answer(
            question="What is the scope?",
            history=[],
            concise_context={"project": {"project_name": "Test"}},
            detail_context={"retrieval_intent": "scope"},
        )
    assert rejected.value.status_code == 503


def test_prompt_does_not_include_other_agent_tables():
    payload = context_service.classify_learner_client_intent(
        "What are the approved deliverables?"
    )
    assert payload in {"task", "requirement", "general"}

    prompt = agent_service.build_learner_client_metadata(
        answer=agent_service.validate_learner_client_answer({
            "answer": "The approved deliverable is described in the published release.",
            "grounding": "grounded",
            "needs_clarification": False,
            "suggested_follow_up_questions": [],
            "references": [],
        }),
        provider="gemini",
        model="test-model",
        published={
            "release_id": str(uuid4()),
            "id": str(uuid4()),
            "blueprint_version": 1,
            "content_hash": "a" * 64,
        },
        task_id=None,
    )
    assert "persona" in prompt
    assert "project_manager" not in str(prompt).lower()
    assert "business_chat" not in str(prompt).lower()
