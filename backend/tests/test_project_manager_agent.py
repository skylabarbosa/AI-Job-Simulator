import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from postgrest.exceptions import APIError

from app.api.routes import project_manager as project_manager_route
from app.core.auth import AuthenticatedSupabaseContext
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.services import project_manager_service as service


PROJECT_ID = uuid4()
RELEASE_ID = uuid4()
BLUEPRINT_ID = uuid4()
LEARNER_ID = str(uuid4())
OTHER_LEARNER_ID = str(uuid4())
LEARNER_SIMULATION_ID = str(uuid4())
OTHER_SIMULATION_ID = str(uuid4())
MODULE_BLUEPRINT_ID = uuid4()
MODULE_RUNTIME_ID = uuid4()
TASK_BLUEPRINT_IDS = [uuid4() for _ in range(4)]
TASK_RUNTIME_IDS = [uuid4() for _ in range(4)]
DELIVERABLE_BLUEPRINT_ID = uuid4()
DELIVERABLE_RUNTIME_ID = uuid4()


def _item(**kwargs):
    return SimpleNamespace(**kwargs)


def _blueprint_content():
    tasks = [
        _item(
            id=task_id,
            title=f"Task {index + 1}",
            description=f"Task {index + 1} description",
            objective=f"Task {index + 1} objective",
            module_id=MODULE_BLUEPRINT_ID,
            required_skills=["Reporting"] if index < 2 else ([] if index == 3 else ["Analysis"]),
            requirement_ids=["REQ-1"] if index < 2 else [],
            complexity=["low", "medium", "high", "medium"][index],
            status=["ready", "ready", "blocked", "planned"][index],
        )
        for index, task_id in enumerate(TASK_BLUEPRINT_IDS)
    ]
    return _item(
        project=_item(name="Synthetic project"),
        overview=_item(
            business_problem=_item(description="Synthetic business problem"),
            objectives=[_item(description="Improve synthetic reporting")],
            expected_outcomes=[_item(description="A verified report")],
        ),
        scope=_item(
            included_requirement_ids=["REQ-1"],
            excluded_requirements=[_item(id="REQ-2", description="Mobile app")],
            explicit_exclusions=["No external integrations"],
            exclusions_missing=False,
        ),
        functional_requirements=[],
        non_functional_requirements=[
            _item(id="REQ-1", description="Report accuracy")
        ],
        modules=[
            _item(
                id=MODULE_BLUEPRINT_ID,
                name="Analysis",
                description="Analyze project data",
                objective="Produce a report",
                expected_outputs=["Analysis report"],
            )
        ],
        tasks=tasks,
        dependencies=[
            _item(
                source_task_id=TASK_BLUEPRINT_IDS[1],
                prerequisite_task_id=TASK_BLUEPRINT_IDS[0],
                dependency_type="finish_to_start",
            ),
            _item(
                source_task_id=TASK_BLUEPRINT_IDS[2],
                prerequisite_task_id=TASK_BLUEPRINT_IDS[1],
                dependency_type="finish_to_start",
            ),
        ],
        deliverables=[
            _item(
                id=DELIVERABLE_BLUEPRINT_ID,
                description="Final report",
                requirement_ids=["REQ-1"],
            )
        ],
        acceptance_criteria=[
            _item(description="All totals reconcile")
        ],
    )


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.ordering = None

    def select(self, *_args):
        return self

    def eq(self, field, value):
        self.filters.append(("eq", field, value))
        return self

    def in_(self, field, values):
        self.filters.append(("in", field, set(values)))
        return self

    def order(self, field, **_kwargs):
        self.ordering = field
        return self

    def maybe_single(self):
        self.client.queries.append(self)
        return self

    def execute(self):
        self.client.queries.append(self)
        rows = list(self.client.data.get(self.table_name, []))
        for operator, field, value in self.filters:
            if operator == "eq":
                rows = [row for row in rows if str(row.get(field)) == str(value)]
            elif operator == "in":
                rows = [row for row in rows if str(row.get(field)) in value]
        if self.ordering:
            rows.sort(key=lambda row: row.get(self.ordering, 0))
        return SimpleNamespace(data=(rows[0] if rows else None) if self._single else rows)

    @property
    def _single(self):
        return any(operator == "single" for operator, *_ in self.filters)

    def insert(self, *_args, **_kwargs):
        raise AssertionError("Project Manager Agent must not write database records")

    def update(self, *_args, **_kwargs):
        raise AssertionError("Project Manager Agent must not update database records")

    def delete(self, *_args, **_kwargs):
        raise AssertionError("Project Manager Agent must not delete database records")


class FakeClient:
    def __init__(self):
        self.queries = []
        self.data = {
            "projects": [{
                "id": str(PROJECT_ID),
                "name": "Synthetic project",
                "status": "active",
                "published_release_id": str(RELEASE_ID),
            }],
            "tasks": [
                {
                    "id": str(task_id),
                    "source_blueprint_task_id": str(blueprint_id),
                    "module_id": str(MODULE_RUNTIME_ID),
                    "project_id": str(PROJECT_ID),
                    "release_id": str(RELEASE_ID),
                    "status": "active",
                    "position": index,
                }
                for index, (task_id, blueprint_id) in enumerate(
                    zip(TASK_RUNTIME_IDS, TASK_BLUEPRINT_IDS)
                )
            ],
            "modules": [{
                "id": str(MODULE_RUNTIME_ID),
                "source_blueprint_module_id": str(MODULE_BLUEPRINT_ID),
                "project_id": str(PROJECT_ID),
                "release_id": str(RELEASE_ID),
                "status": "active",
                "position": 0,
            }],
            "task_dependencies": [
                {
                    "task_id": str(TASK_RUNTIME_IDS[1]),
                    "prerequisite_task_id": str(TASK_RUNTIME_IDS[0]),
                    "dependency_type": "finish_to_start",
                    "release_id": str(RELEASE_ID),
                },
                {
                    "task_id": str(TASK_RUNTIME_IDS[2]),
                    "prerequisite_task_id": str(TASK_RUNTIME_IDS[1]),
                    "dependency_type": "finish_to_start",
                    "release_id": str(RELEASE_ID),
                },
            ],
            "simulations": [
                {
                    "id": LEARNER_SIMULATION_ID,
                    "learner_id": LEARNER_ID,
                    "project_id": str(PROJECT_ID),
                    "release_id": str(RELEASE_ID),
                    "status": "active",
                    "current_task_id": str(TASK_RUNTIME_IDS[1]),
                },
                {
                    "id": OTHER_SIMULATION_ID,
                    "learner_id": OTHER_LEARNER_ID,
                    "project_id": str(PROJECT_ID),
                    "release_id": str(RELEASE_ID),
                    "status": "active",
                    "current_task_id": str(TASK_RUNTIME_IDS[3]),
                },
            ],
            "submissions": [
                {
                    "id": "submission-passed",
                    "task_id": str(TASK_RUNTIME_IDS[0]),
                    "simulation_id": LEARNER_SIMULATION_ID,
                    "learner_id": LEARNER_ID,
                    "status": "submitted",
                },
                {
                    "id": "submission-failed",
                    "task_id": str(TASK_RUNTIME_IDS[1]),
                    "simulation_id": LEARNER_SIMULATION_ID,
                    "learner_id": LEARNER_ID,
                    "status": "submitted",
                },
                {
                    "id": "other-learner-submission",
                    "task_id": str(TASK_RUNTIME_IDS[3]),
                    "simulation_id": OTHER_SIMULATION_ID,
                    "learner_id": OTHER_LEARNER_ID,
                    "status": "submitted",
                },
            ],
            "evaluations": [
                {
                    "submission_id": "submission-passed",
                    "status": "completed",
                    "deterministic_result": {"status": "passed"},
                },
                {
                    "submission_id": "submission-failed",
                    "status": "completed",
                    "deterministic_result": {"status": "failed"},
                },
                {
                    "submission_id": "other-learner-submission",
                    "status": "completed",
                    "deterministic_result": {"status": "passed"},
                },
            ],
            "project_release_deliverables": [{
                "id": str(DELIVERABLE_RUNTIME_ID),
                "source_blueprint_deliverable_id": str(DELIVERABLE_BLUEPRINT_ID),
                "description": "Final report",
                "release_id": str(RELEASE_ID),
            }],
            "project_release_deliverable_tasks": [{
                "task_id": str(TASK_RUNTIME_IDS[1]),
                "deliverable_id": str(DELIVERABLE_RUNTIME_ID),
                "release_id": str(RELEASE_ID),
            }],
            "project_release_acceptance_criteria": [            {
                "task_id": str(TASK_RUNTIME_IDS[1]),
                "deliverable_id": None,
                "description": "All totals reconcile",
                "release_id": str(RELEASE_ID),
            }],
            "task_competencies": [
            {
                "task_id": str(TASK_RUNTIME_IDS[0]),
                "competency_id": str(uuid4()),
            },
            {
                "task_id": str(TASK_RUNTIME_IDS[1]),
                "competency_id": str(uuid4()),
            },
            ],
            "competencies": [],
            "user_skills": [],
        }

    def table(self, table_name):
        query = FakeQuery(self, table_name)
        if table_name == "projects":
            query.filters.append(("single", "", ""))
        return query


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(
        service,
        "get_learner_published_blueprint",
        lambda user_client, *, project_id: {
            "id": str(BLUEPRINT_ID),
            "project_id": str(project_id),
            "blueprint_version": 7,
            "release_id": str(RELEASE_ID),
            "content": {"synthetic": "blueprint"},
        },
    )
    monkeypatch.setattr(
        service.ProjectBlueprintContent,
        "model_validate",
        lambda _content: _blueprint_content(),
    )
    return fake


def test_context_reads_current_published_blueprint_and_learner_runtime(client):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )

    assert context.blueprint_id == BLUEPRINT_ID
    assert context.project_status == "active"
    assert context.blueprint_version == 7
    assert context.release_id == RELEASE_ID
    assert [task.status for task in context.tasks] == [
        "completed",
        "in_progress",
        "blocked",
        "pending",
    ]
    assert context.tasks[2].incomplete_dependencies[0].title == "Task 2"
    assert context.tasks[1].dependencies[0].completed is True
    assert context.tasks[0].submission_count == 1
    assert context.tasks[0].evaluation_count == 1
    assert context.tasks[0].passed_evaluation_count == 1
    assert context.tasks[1].failed_evaluation_count == 1
    assert context.tasks[3].submission_count == 0
    assert context.tasks[1].deliverables == ["Final report"]
    assert context.tasks[1].acceptance_criteria == ["All totals reconcile"]
    assert context.status_counts.model_dump() == {
        "pending": 1,
        "in_progress": 1,
        "blocked": 1,
        "completed": 1,
    }
    assert context.progress_summary == (
        "1 of 4 tasks are completed (25.0%). 1 in progress, "
        "1 blocked by incomplete dependencies, and 1 pending."
    )
    assert context.objectives == ["Improve synthetic reporting"]
    assert context.included_scope == ["Report accuracy"]
    assert context.excluded_scope == ["No external integrations", "Mobile app"]
    assert context.milestones == []
    assert context.milestones_unavailable_reason
    assert not any(
        query.table_name in {"submissions", "evaluations", "simulations"}
        and any(
            operator == "eq" and field == "learner_id" and str(value) != LEARNER_ID
            for operator, field, value in query.filters
        )
        for query in client.queries
    )
    assert context.team_data_available is False
    assert "does not persist" in context.team_data_limitation
    assert len(context.allocation_recommendations) == 3
    assert all(item.confidence == "insufficient" for item in context.allocation_recommendations)
    assert len(context.priority_recommendations) == 3
    assert context.priority_recommendations[0].can_start_now is True
    assert any(alert.code == "dependency-blockers" for alert in context.coordination_alerts)
    assert context.phase1c.health.overall_status == "at_risk"
    assert any(risk.risk_type == "blocked_dependency" for risk in context.phase1c.risks)
    assert context.phase1c.monitoring.submission_count == 2
    assert context.phase1c.monitoring.evaluation_count == 2
    assert context.phase1c.monitoring.deadline_data_available is False


def test_requirement_changes_resolve_runtime_task_and_deliverable_traceability(
    client,
    monkeypatch,
):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    current_content = _blueprint_content()
    previous_content = _blueprint_content()
    previous_content.non_functional_requirements[0].description = "Previous report accuracy"
    monkeypatch.setattr(
        service,
        "_previous_published_blueprint",
        lambda *_args, **_kwargs: {
            "content": {"previous": "blueprint"},
            "blueprint_version": 6,
            "published_at": "2026-01-01T00:00:00Z",
        },
    )
    monkeypatch.setattr(
        service.ProjectBlueprintContent,
        "model_validate",
        lambda _content: previous_content,
    )

    phase1c = service.build_phase1c(
        client=client,
        project_id=PROJECT_ID,
        published={
            "blueprint_version": 7,
            "published_at": "2026-02-01T00:00:00Z",
        },
        content=current_content,
        tasks=context.tasks,
        task_id_by_blueprint_id={
            str(blueprint_id): str(runtime_id)
            for blueprint_id, runtime_id in zip(TASK_BLUEPRINT_IDS, TASK_RUNTIME_IDS)
        },
        submissions=client.data["submissions"][:2],
        evaluations=client.data["evaluations"][:2],
        dependency_rows=client.data["task_dependencies"],
        deliverable_links=client.data["project_release_deliverable_tasks"],
        deliverables=client.data["project_release_deliverables"],
    )

    impact = phase1c.requirement_impact
    assert impact.status == "changed"
    assert impact.previous_version == 6
    change = impact.changes[0]
    assert change.requirement_id == "REQ-1"
    assert change.affected_task_ids == [TASK_RUNTIME_IDS[0], TASK_RUNTIME_IDS[1]]
    assert change.affected_task_ids[0] != TASK_BLUEPRINT_IDS[0]
    assert change.affected_deliverable_ids == [DELIVERABLE_RUNTIME_ID]
    assert change.affected_deliverable_titles == ["Final report"]


def test_workload_and_allocation_recommendations_respect_available_skill_evidence(client):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    workload, allocations, _priorities, _alerts = service.build_phase_1b_recommendations(
        learner_id=LEARNER_ID,
        tasks=context.tasks,
        skill_rows=[{
            "competency_id": "reporting-competency",
            "current_score": 0.9,
            "level": "advanced",
        }],
        skill_names={"reporting-competency": "Reporting"},
    )

    reporting_recommendation = next(
        item for item in allocations if item.title == "Task 2"
    )
    assert reporting_recommendation.confidence == "high"
    assert reporting_recommendation.skill_matches[0].evidence_status == "demonstrated"
    assert reporting_recommendation.match_score == 100
    assert workload[0].classification == "insufficient_data"
    assert workload[0].assigned_tasks == 0
    assert any("No team roster" in reason for reason in workload[0].reasons)


def test_runtime_release_mismatch_is_not_reported_as_project_progress(client):
    client.data["projects"][0]["published_release_id"] = str(uuid4())

    with pytest.raises(HTTPException) as error:
        service.get_project_manager_context(
            client,
            learner_id=LEARNER_ID,
            project_id=PROJECT_ID,
        )

    assert error.value.status_code == 404


def test_missing_or_unpublished_blueprint_is_reported_as_unavailable(client, monkeypatch):
    def no_published_blueprint(*_args, **_kwargs):
        raise HTTPException(status_code=404, detail="No current approved blueprint")

    monkeypatch.setattr(service, "get_learner_published_blueprint", no_published_blueprint)

    with pytest.raises(HTTPException) as error:
        service.get_project_manager_context(
            client,
            learner_id=LEARNER_ID,
            project_id=PROJECT_ID,
        )

    assert error.value.status_code == 404
    assert client.queries == []


def test_unavailable_persisted_context_returns_service_unavailable(monkeypatch):
    class FailedQuery:
        def select(self, *_args):
            return self

        def eq(self, *_args):
            return self

        def maybe_single(self):
            return self

        def execute(self):
            raise APIError({"message": "database unavailable"})

    class FailedClient:
        def table(self, _table):
            return FailedQuery()

    monkeypatch.setattr(
        service,
        "get_learner_published_blueprint",
        lambda *_args, **_kwargs: {"release_id": str(RELEASE_ID)},
    )

    with pytest.raises(HTTPException) as error:
        service.get_project_manager_context(
            FailedClient(),
            learner_id=LEARNER_ID,
            project_id=PROJECT_ID,
        )

    assert error.value.status_code == 503
    assert "context is temporarily unavailable" in error.value.detail


def test_inconsistent_persisted_dependency_data_is_rejected(client):
    client.data["task_dependencies"].clear()

    with pytest.raises(HTTPException) as error:
        service.get_project_manager_context(
            client,
            learner_id=LEARNER_ID,
            project_id=PROJECT_ID,
        )

    assert error.value.status_code == 409
    assert "dependencies" in error.value.detail


def test_business_users_cannot_access_project_manager_route():
    with pytest.raises(HTTPException) as error:
        project_manager_route._require_learner(
            UserProfile(id=str(uuid4()), role="business")
        )

    assert error.value.status_code == 403


def test_route_uses_authenticated_learner_identity(monkeypatch):
    expected = object()
    received = {}

    def context_loader(_client, *, learner_id, project_id):
        received.update(learner_id=learner_id, project_id=project_id)
        return expected

    monkeypatch.setattr(project_manager_route, "get_project_manager_context", context_loader)
    auth_context = AuthenticatedSupabaseContext(
        user=AuthenticatedUser(id=LEARNER_ID),
        client=object(),
    )
    result = project_manager_route.read_project_manager_context(
        PROJECT_ID,
        auth_context,
        UserProfile(id=LEARNER_ID, role="learner"),
    )

    assert result is expected
    assert received == {"learner_id": LEARNER_ID, "project_id": PROJECT_ID}


def test_question_answers_with_provider_and_separates_recommendations(client, monkeypatch):
    class FakeProvider:
        def generate(self, prompt, **_kwargs):
            assert "1 of 4 tasks are completed" in prompt
            return SimpleNamespace(
                content=json.dumps({
                    "intent": "task_status_blockers",
                    "answer": "Task 3 is blocked by Task 2, which is not complete.",
                    "recommendations": ["Review Task 2's remaining work."],
                    "needs_clarification": False,
                }),
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    answer = service.answer_project_manager_question(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
        question="What is blocked?",
        history=[],
    )

    assert answer.answer == "Task 3 is blocked by Task 2, which is not complete."
    assert answer.intent == "task_status_blockers"
    assert not answer.needs_clarification
    assert answer.recommendations == ["Review Task 2's remaining work."]
    assert answer.provider == "synthetic"
    assert answer.model == "synthetic-model"


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("How far along is the project?", "project_status_progress"),
        ("Which task is blocked?", "task_status_blockers"),
        ("What does Task 3 depend on?", "task_dependencies"),
        ("What should I do next?", "next_action"),
        ("Which task should I prioritize?", "task_priorities"),
        ("What risks are recorded?", "project_risks"),
        ("What changed in the requirements?", "requirement_changes"),
        ("Can you explain my project?", "general_project"),
    ],
)
def test_question_intents_are_classified_with_project_context(
    client,
    monkeypatch,
    question,
    intent,
):
    class FakeProvider:
        def generate(self, prompt, *, system_instruction, **_kwargs):
            assert question in prompt
            assert "published blueprint" in system_instruction
            assert intent in system_instruction
            return SimpleNamespace(
                content=json.dumps({
                    "intent": intent,
                    "answer": "Task 3 is blocked by the incomplete Task 2 dependency.",
                    "recommendations": [],
                    "needs_clarification": False,
                }),
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    answer = service.answer_project_manager_question(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
        question=question,
        history=[],
    )

    assert answer.intent == intent
    assert answer.answer == "Task 3 is blocked by the incomplete Task 2 dependency."


@pytest.mark.parametrize(
    ("question", "included_key", "excluded_key"),
    [
        ("How is project progress?", "project_monitoring_summary", "requirement_impact"),
        ("What should I work on next?", "priority_recommendations", "requirement_impact"),
        ("Which tasks are blocked?", "risks", "priority_recommendations"),
        ("What does Task 3 depend on?", "dependency_impacts", "priority_recommendations"),
        ("Did the requirements change?", "requirement_impact", "priority_recommendations"),
        ("What risks are recorded?", "health", "requirement_impact"),
    ],
)
def test_question_aware_context_retrieves_only_relevant_intelligence(
    client,
    question,
    included_key,
    excluded_key,
):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    assembled = service.build_project_manager_intelligence_context(
        context=context,
        question=question,
    )

    assert included_key in assembled
    assert excluded_key not in assembled


def test_ambiguous_question_returns_a_validated_clarification(client, monkeypatch):
    class FakeProvider:
        def generate(self, *_args, **_kwargs):
            return SimpleNamespace(
                content=json.dumps({
                    "intent": "task_status_blockers",
                    "answer": "Which task are you referring to?",
                    "recommendations": [],
                    "needs_clarification": True,
                }),
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    answer = service.answer_project_manager_question(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
        question="What about that one?",
        history=[],
    )

    assert answer.needs_clarification
    assert answer.answer == "Which task are you referring to?"
    assert answer.recommendations == []


def test_unrecorded_milestone_is_explicit_in_context_and_answer(client, monkeypatch):
    project_context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    assert project_context.milestones_unavailable_reason

    class FakeProvider:
        def generate(self, prompt, **_kwargs):
            assert project_context.milestones_unavailable_reason in prompt
            return SimpleNamespace(
                content=json.dumps({
                    "intent": "general_project",
                    "answer": "Milestone information is not recorded for this project.",
                    "recommendations": [],
                    "needs_clarification": False,
                }),
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    answer = service.answer_project_manager_question_for_context(
        context=project_context,
        question="What milestone is next?",
        history=[],
    )

    assert "not recorded" in answer.answer


def test_conversation_prompt_excludes_other_learners_private_data(client, monkeypatch):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    other_learner_id = uuid4()
    context = context.model_copy(update={
        "team_workload": [
            service.ProjectManagerMemberWorkload(
                learner_id=other_learner_id,
                learner_name="Private teammate name",
                assigned_tasks=3,
                active_tasks=2,
                completed_tasks=1,
                blocked_tasks=0,
                weighted_workload=2.5,
                classification="balanced",
                evidence_status="available",
                reasons=[],
            )
        ],
        "allocation_recommendations": [
            service.ProjectManagerAllocationRecommendation(
                task_id=uuid4(),
                title="Private teammate task",
                status="pending",
                learner_id=other_learner_id,
                learner_name="Private teammate name",
                match_score=0.8,
                confidence="high",
                reasons=[],
                skill_matches=[],
                evidence_limitations=[],
            )
        ],
        "team_data_available": True,
    })
    observed_prompt = {}

    class FakeProvider:
        def generate(self, prompt, **_kwargs):
            observed_prompt["value"] = prompt
            return SimpleNamespace(
                content=json.dumps({
                    "intent": "general_project",
                    "answer": "Individual learner workload is not available in this conversation.",
                    "recommendations": [],
                    "needs_clarification": False,
                }),
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    service.answer_project_manager_question_for_context(
        context=context,
        question="How busy is the other learner?",
        history=[],
    )

    assert str(other_learner_id) not in observed_prompt["value"]
    assert "Private teammate name" not in observed_prompt["value"]
    assert "Private teammate task" not in observed_prompt["value"]
    assert "excluded from chatbot context" in observed_prompt["value"]


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({
            "intent": "unsupported",
            "answer": "Some answer.",
            "recommendations": [],
            "needs_clarification": False,
        }),
        json.dumps({
            "intent": "task_status_blockers",
            "answer": "Which task?",
            "recommendations": ["Start with Task 1."],
            "needs_clarification": True,
        }),
        json.dumps({
            "intent": "task_status_blockers",
            "answer": "Some answer.",
            "recommendations": [],
        }),
    ],
)
def test_malformed_provider_responses_are_rejected(client, monkeypatch, content):
    project_context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )

    class FakeProvider:
        def generate(self, *_args, **_kwargs):
            return SimpleNamespace(
                content=content,
                provider="synthetic",
                model="synthetic-model",
            )

    monkeypatch.setattr(service, "get_llm_provider", FakeProvider)
    with pytest.raises(HTTPException) as error:
        service.answer_project_manager_question_for_context(
            context=project_context,
            question="What is blocked?",
            history=[],
        )

    assert error.value.status_code == 503


def test_assistant_metadata_cites_only_records_present_in_project_context(client):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    answer = service.ProjectManagerAnswer(
        intent="task_status_blockers",
        answer="Task 2 is in progress and Task 3 is blocked by Task 2.",
        recommendations=["Finish Task 2 first because it unblocks Task 3."],
        provider="synthetic",
        model="synthetic-model",
    )

    metadata = service.build_conversation_assistant_metadata(
        context=context,
        answer=answer,
    )

    assert {item["type"] for item in metadata["references"]} == {"project", "task"}
    assert {item["label"] for item in metadata["references"]} >= {
        "Synthetic project · published release v7",
        "Task 2",
        "Task 3",
    }
    recommendation = metadata["recommendations"][0]
    assert recommendation["reasoning"]
    assert any("Task 2 is in_progress" in item for item in recommendation["evidence"])
    assert any("Task 2" in item for item in recommendation["evidence"])
    assert metadata["intent"] == "task_status_blockers"
    assert metadata["needs_clarification"] is False
    assert metadata["suggested_questions"]


def test_missing_skill_evidence_is_explicit_and_provider_failure_is_grounded(client, monkeypatch):
    context = service.get_project_manager_context(
        client,
        learner_id=LEARNER_ID,
        project_id=PROJECT_ID,
    )
    missing_match = context.allocation_recommendations[0].skill_matches[0]
    assert missing_match.evidence_status == "missing"
    assert "No learner skill record" in missing_match.reason

    class FailedProvider:
        def generate(self, *_args, **_kwargs):
            raise service.LLMProviderError("synthetic provider unavailable")

    monkeypatch.setattr(service, "get_llm_provider", FailedProvider)
    with pytest.raises(HTTPException) as error:
        service.answer_project_manager_question(
            client,
            learner_id=LEARNER_ID,
            project_id=PROJECT_ID,
            question="Give me a recommendation.",
            history=[],
        )
    assert error.value.status_code == 503
    assert "could not generate" in error.value.detail
