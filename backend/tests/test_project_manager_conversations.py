from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi import FastAPI
from fastapi.testclient import TestClient
from postgrest.exceptions import APIError

from app.api.routes import project_manager as project_manager_route
from app.api.routes.project_manager import _require_learner, router
from app.core.auth import AuthenticatedSupabaseContext, get_authenticated_supabase_context, get_current_profile
from app.schemas.auth import AuthenticatedUser, UserProfile
from app.schemas.project_manager_conversations import ProjectManagerMessageCreate
from app.services import project_manager_conversation_service as service


LEARNER_ID = "00000000-0000-4000-8000-000000000001"
OTHER_LEARNER_ID = "00000000-0000-4000-8000-000000000002"


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.operation = "read"
        self.values = None
        self.single = False
        self.ordering = []
        self.limit_value = None

    def select(self, *_args):
        return self

    def eq(self, field, value):
        self.filters.append((field, value))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def order(self, field, desc=False):
        self.ordering.append((field, desc))
        return self

    def limit(self, value):
        self.limit_value = value
        return self

    def insert(self, values):
        self.operation = "insert"
        self.values = values
        return self

    def execute(self):
        rows = self.client.records.setdefault(self.table_name, [])
        if self.operation == "insert":
            now = (
                datetime.now(timezone.utc) + timedelta(microseconds=len(rows))
            ).isoformat()
            record = {
                **self.values,
                "id": str(uuid4()),
                "created_at": now,
                "updated_at": now,
            }
            if self.table_name == "project_manager_conversations":
                record.setdefault("title", "New conversation")
            else:
                record.setdefault("metadata", {})
                conversation = next(
                    item
                    for item in self.client.records["project_manager_conversations"]
                    if item["id"] == record["conversation_id"]
                )
                if conversation["title"] == "New conversation":
                    conversation["title"] = record["content"][:120]
                conversation["updated_at"] = now
            rows.append(record)
            matches = [record]
        else:
            matches = [
                row for row in rows
                if all(str(row.get(field)) == str(value) for field, value in self.filters)
            ]
        for field, desc in reversed(self.ordering):
            matches.sort(key=lambda row: row[field], reverse=desc)
        if self.limit_value is not None:
            matches = matches[:self.limit_value]
        if self.single:
            return SimpleNamespace(data=matches[0]) if matches else None
        return SimpleNamespace(data=matches)


class FakeClient:
    def __init__(self, records=None):
        self.records = records if records is not None else {
            "project_manager_conversations": [],
            "project_manager_messages": [],
        }
        self.rpc_calls = []

    def table(self, table_name):
        return FakeQuery(self, table_name)

    def rpc(self, function_name, parameters):
        assert function_name == "save_project_manager_exchange"
        self.rpc_calls.append((function_name, parameters))
        self.exchange_parameters = parameters
        self.table("project_manager_messages").insert({
            "conversation_id": parameters["p_conversation_id"],
            "learner_id": parameters["p_learner_id"],
            "sender_id": parameters["p_learner_id"],
            "sender_role": "learner",
            "content": parameters["p_user_content"],
        }).execute()
        return FakeQuery(self, "project_manager_messages").insert({
            "conversation_id": parameters["p_conversation_id"],
            "learner_id": parameters["p_learner_id"],
            "sender_id": parameters["p_learner_id"],
            "sender_role": "assistant",
            "content": parameters["p_assistant_content"],
            "metadata": parameters["p_assistant_metadata"],
        })


def _bypass_membership_check(monkeypatch):
    monkeypatch.setattr(service, "_require_project_membership", lambda *_args, **_kwargs: None)


def test_create_list_and_continue_persists_ordered_history(monkeypatch):
    _bypass_membership_check(monkeypatch)
    client = FakeClient()
    project_id = uuid4()
    conversation = service.create_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )

    first = service.send_message(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
        conversation_id=UUID(conversation["id"]),
        content="What should I work on next?",
    )
    second = service.send_message(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
        conversation_id=UUID(conversation["id"]),
        content="How do I handle the blocker?",
    )
    listed = service.list_conversations(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )
    result = service.get_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
        conversation_id=UUID(conversation["id"]),
    )

    assert len(listed) == 1
    assert listed[0]["title"] == "What should I work on next?"
    assert [message["id"] for message in result["messages"]] == [first["id"], second["id"]]
    assert all(message["sender_role"] == "learner" for message in result["messages"])
    assert all(message["metadata"] == {} for message in result["messages"])


def test_other_learner_or_project_cannot_read_or_send(monkeypatch):
    _bypass_membership_check(monkeypatch)
    client = FakeClient()
    project_id, other_project_id = uuid4(), uuid4()
    conversation = service.create_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )
    conversation_id = UUID(conversation["id"])

    with pytest.raises(HTTPException) as other_learner_error:
        service.get_conversation(
            client,
            learner_id=OTHER_LEARNER_ID,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    with pytest.raises(HTTPException) as wrong_project_error:
        service.send_message(
            client,
            learner_id=LEARNER_ID,
            project_id=other_project_id,
            conversation_id=conversation_id,
            content="Must not persist",
        )

    assert other_learner_error.value.status_code == 404
    assert wrong_project_error.value.status_code == 404
    assert client.records["project_manager_messages"] == []


def test_exchange_uses_persisted_follow_up_history_and_saves_grounded_metadata(monkeypatch):
    _bypass_membership_check(monkeypatch)
    client = FakeClient()
    service_client = FakeClient(records=client.records)
    monkeypatch.setattr(service, "get_supabase_client", lambda: service_client)
    project_id = uuid4()
    conversation = service.create_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )
    project_context = SimpleNamespace(release_id=uuid4())
    observed_turns = []
    answers = iter(["The project has a dependency risk.", "Task 2 is blocked by Task 1."])

    monkeypatch.setattr(service, "get_project_manager_context", lambda *_args, **_kwargs: project_context)
    monkeypatch.setattr(
        service,
        "answer_project_manager_question_for_context",
        lambda *, context, question, history: (
            observed_turns.append((question, history))
            or SimpleNamespace(
                answer=next(answers),
                recommendations=[],
                provider="synthetic",
                model="synthetic-model",
            )
        ),
    )
    monkeypatch.setattr(
        service,
        "build_conversation_assistant_metadata",
        lambda **_kwargs: {
            "provider": "synthetic",
            "model": "synthetic-model",
            "references": [],
            "recommendations": [],
            "suggested_questions": [],
        },
    )

    first = service.send_project_manager_exchange(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
        conversation_id=UUID(conversation["id"]),
        content="Why is my project at risk?",
    )
    second = service.send_project_manager_exchange(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
        conversation_id=UUID(conversation["id"]),
        content="Which tasks are causing this?",
    )

    assert first["sender_role"] == second["sender_role"] == "assistant"
    assert observed_turns[0] == ("Why is my project at risk?", [])
    assert observed_turns[1] == (
        "Which tasks are causing this?",
        [
            {"role": "user", "content": "Why is my project at risk?"},
            {"role": "assistant", "content": "The project has a dependency risk."},
        ],
    )
    assert len(client.records["project_manager_messages"]) == 4
    assert client.records["project_manager_messages"][-1]["metadata"]["provider"] == "synthetic"
    assert client.rpc_calls == []
    assert len(service_client.rpc_calls) == 2
    assert service_client.exchange_parameters["p_learner_id"] == LEARNER_ID
    assert service_client.exchange_parameters["p_release_id"] == str(project_context.release_id)


def test_provider_failure_does_not_persist_a_partial_exchange(monkeypatch):
    _bypass_membership_check(monkeypatch)
    client = FakeClient()
    project_id = uuid4()
    conversation = service.create_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )
    monkeypatch.setattr(
        service,
        "get_project_manager_context",
        lambda *_args, **_kwargs: SimpleNamespace(release_id=uuid4()),
    )

    def failed_answer(**_kwargs):
        raise HTTPException(status_code=503, detail="provider unavailable")

    monkeypatch.setattr(service, "answer_project_manager_question_for_context", failed_answer)

    with pytest.raises(HTTPException) as error:
        service.send_project_manager_exchange(
            client,
            learner_id=LEARNER_ID,
            project_id=project_id,
            conversation_id=UUID(conversation["id"]),
            content="Why is my project at risk?",
        )

    assert error.value.status_code == 503
    assert client.records["project_manager_messages"] == []


def test_persistence_failure_returns_a_safe_retryable_error(monkeypatch):
    _bypass_membership_check(monkeypatch)
    client = FakeClient()
    project_id = uuid4()
    conversation = service.create_conversation(
        client,
        learner_id=LEARNER_ID,
        project_id=project_id,
    )
    monkeypatch.setattr(
        service,
        "get_project_manager_context",
        lambda *_args, **_kwargs: SimpleNamespace(release_id=uuid4()),
    )
    monkeypatch.setattr(
        service,
        "answer_project_manager_question_for_context",
        lambda **_kwargs: SimpleNamespace(
            answer="Grounded response.",
            recommendations=[],
            provider="synthetic",
            model="synthetic-model",
        ),
    )
    monkeypatch.setattr(
        service,
        "build_conversation_assistant_metadata",
        lambda **_kwargs: {},
    )

    class FailedPersistence:
        def rpc(self, *_args, **_kwargs):
            raise APIError({"message": "database unavailable"})

    monkeypatch.setattr(service, "get_supabase_client", lambda: FailedPersistence())

    with pytest.raises(HTTPException) as error:
        service.send_project_manager_exchange(
            client,
            learner_id=LEARNER_ID,
            project_id=project_id,
            conversation_id=UUID(conversation["id"]),
            content="What should I do next?",
        )

    assert error.value.status_code == 503
    assert "saved safely" in error.value.detail
    assert client.records["project_manager_messages"] == []


def test_project_must_have_a_published_learner_release(monkeypatch):
    project_id = uuid4()
    monkeypatch.setattr(
        service,
        "require_active_published_project",
        lambda _client, requested_id: {"id": str(requested_id)},
    )

    with pytest.raises(HTTPException) as error:
        service.list_conversations(FakeClient(), learner_id=LEARNER_ID, project_id=project_id)

    assert error.value.status_code == 404


def test_message_schema_trims_and_bounds_content():
    assert ProjectManagerMessageCreate(content="  Follow-up question  ").content == "Follow-up question"
    with pytest.raises(ValueError):
        ProjectManagerMessageCreate(content="   ")
    with pytest.raises(ValueError):
        ProjectManagerMessageCreate(content="x" * 4_001)
    with pytest.raises(ValueError):
        ProjectManagerMessageCreate(content="Valid", unexpected="not allowed")


def test_conversation_routes_create_send_list_history_and_reject_invalid_messages(monkeypatch):
    _bypass_membership_check(monkeypatch)
    learner = AuthenticatedUser(id=LEARNER_ID, email="learner@example.test")
    profile = UserProfile(
        id=LEARNER_ID,
        email="learner@example.test",
        display_name="Learner",
        role="learner",
    )
    database = FakeClient()

    def fake_exchange(
        client,
        *,
        learner_id,
        project_id,
        conversation_id,
        content,
    ):
        service.send_message(
            client,
            learner_id=learner_id,
            project_id=project_id,
            conversation_id=conversation_id,
            content=content,
        )
        return client.table("project_manager_messages").insert({
            "conversation_id": str(conversation_id),
            "learner_id": learner_id,
            "sender_id": learner_id,
            "sender_role": "assistant",
            "content": "Persisted project response.",
            "metadata": {"recommendations": [], "references": []},
        }).execute().data[0]

    monkeypatch.setattr(
        project_manager_route,
        "send_project_manager_exchange",
        fake_exchange,
    )
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_authenticated_supabase_context] = lambda: (
        AuthenticatedSupabaseContext(user=learner, client=database)
    )
    app.dependency_overrides[get_current_profile] = lambda: profile

    with TestClient(app) as client:
        project_id = str(uuid4())
        create_response = client.post(f"/learner/projects/{project_id}/manager/conversations")
        assert create_response.status_code == 201
        conversation_id = create_response.json()["id"]

        message_response = client.post(
            f"/learner/projects/{project_id}/manager/conversations/{conversation_id}/messages",
            json={"content": "  A follow-up question  "},
        )
        history_response = client.get(
            f"/learner/projects/{project_id}/manager/conversations/{conversation_id}",
        )
        list_response = client.get(f"/learner/projects/{project_id}/manager/conversations")
        invalid_response = client.post(
            f"/learner/projects/{project_id}/manager/conversations/{conversation_id}/messages",
            json={"content": "   "},
        )

    assert message_response.status_code == 201
    assert message_response.json()["content"] == "Persisted project response."
    assert message_response.json()["sender_role"] == "assistant"
    assert history_response.status_code == 200
    assert len(history_response.json()["messages"]) == 2
    assert list_response.status_code == 200
    assert len(list_response.json()) == 1
    assert invalid_response.status_code == 422


def test_project_manager_conversation_is_learner_only():
    learner = UserProfile(
        id=LEARNER_ID,
        email="learner@example.test",
        display_name="Learner",
        role="learner",
    )
    business = UserProfile(
        id=OTHER_LEARNER_ID,
        email="business@example.test",
        display_name="Business",
        role="business",
    )

    _require_learner(learner)
    with pytest.raises(HTTPException) as error:
        _require_learner(business)

    assert error.value.status_code == 403
