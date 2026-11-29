from __future__ import annotations

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.api.routes.project_blueprints import (
    materialize_published_blueprint as materialize_published_blueprint_route,
)
from app.core.auth import AuthenticatedSupabaseContext, AuthenticatedUser
from app.schemas.auth import UserProfile
from app.schemas.project_blueprints import BlueprintRevisionRequestCreate
from app.services import blueprint_review_service


ACTOR_ID = str(uuid4())
PROJECT_ID = str(uuid4())
BLUEPRINT_ID = str(uuid4())


class FakeQuery:
    def __init__(self, client, table):
        self.client = client
        self.table_name = table
        self.filters = {}

    def select(self, *_args):
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def maybe_single(self):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args):
        return self

    def execute(self):
        rows = self.client.rows.get(self.table_name, [])
        matched = [
            row for row in rows
            if all(str(row.get(key)) == str(value) for key, value in self.filters.items())
        ]
        return SimpleNamespace(data=(matched[0] if matched else None))


class FakeClient:
    def __init__(self, rows=None, rpc_data=None):
        self.rows = rows or {}
        self.rpc_data = rpc_data or {}
        self.rpc_calls = []

    def table(self, name):
        return FakeQuery(self, name)

    def rpc(self, name, arguments):
        self.rpc_calls.append((name, arguments))
        return SimpleNamespace(
            execute=lambda: SimpleNamespace(data=self.rpc_data.get(name))
        )


def _revision_request(**overrides):
    return BlueprintRevisionRequestCreate.model_validate({
        "requested_changes": {
            "sections": ["tasks"],
            "task_ids": [str(uuid4())],
            "details": "Clarify the expected result for the selected task.",
        },
        "comments": "Please keep the original client scope.",
        "proposed_requirement_change": False,
        "idempotency_key": "revision-request-key",
        **overrides,
    })


def test_revision_schema_requires_phase4_for_requirement_scope_changes():
    with pytest.raises(ValueError, match="confirmed through Phase 4"):
        _revision_request(requested_changes={
            "sections": ["requirements"],
            "task_ids": [],
            "details": "Add a new capability.",
        })

    request = _revision_request(
        requested_changes={
            "sections": ["requirements"],
            "task_ids": [],
            "details": "Propose adding a new capability.",
        },
        proposed_requirement_change=True,
    )
    assert request.proposed_requirement_change is True


def test_revision_request_rpc_binds_owner_version_and_idempotency(monkeypatch):
    request_id = str(uuid4())
    request = _revision_request()
    client = FakeClient(
        rows={"projects": [{"id": PROJECT_ID, "created_by": ACTOR_ID}]},
        rpc_data={"request_project_blueprint_revision": {
            "revision_request_id": request_id,
        }},
    )

    def get_created_request(user_client, *, actor_id, project_id, request_id):
        return {
            "id": request_id,
            "project_id": str(project_id),
            "client_id": actor_id,
        }

    monkeypatch.setattr(blueprint_review_service, "get_revision_request", get_created_request)
    result = blueprint_review_service.create_revision_request(
        client,
        actor_id=ACTOR_ID,
        project_id=UUID(PROJECT_ID),
        blueprint_id=UUID(BLUEPRINT_ID),
        request=request,
    )

    name, arguments = client.rpc_calls[0]
    assert name == "request_project_blueprint_revision"
    assert arguments["p_project_id"] == PROJECT_ID
    assert arguments["p_blueprint_id"] == BLUEPRINT_ID
    assert arguments["p_idempotency_key"] == "revision-request-key"
    assert arguments["p_requested_changes"]["sections"] == ["tasks"]
    assert str(result["id"]) == request_id


def test_cross_client_revision_request_is_rejected_before_rpc():
    client = FakeClient(rows={"projects": [{"id": PROJECT_ID, "created_by": str(uuid4())}]})

    with pytest.raises(HTTPException) as error:
        blueprint_review_service.create_revision_request(
            client,
            actor_id=ACTOR_ID,
            project_id=UUID(PROJECT_ID),
            blueprint_id=UUID(BLUEPRINT_ID),
            request=_revision_request(),
        )

    assert error.value.status_code == 404
    assert client.rpc_calls == []


def test_approval_rpc_binds_exact_hash_and_actor_owned_project():
    approval_id = str(uuid4())
    content_hash = "b" * 64
    client = FakeClient(
        rows={"projects": [{"id": PROJECT_ID, "created_by": ACTOR_ID}]},
        rpc_data={"approve_project_blueprint": {
            "approval_id": approval_id,
            "blueprint_id": BLUEPRINT_ID,
            "content_hash": content_hash,
            "approved_by": ACTOR_ID,
            "approved_at": "2026-01-01T00:00:00Z",
        }},
    )

    result = blueprint_review_service.approve_blueprint(
        client,
        actor_id=ACTOR_ID,
        project_id=UUID(PROJECT_ID),
        blueprint_id=UUID(BLUEPRINT_ID),
        content_hash=content_hash,
    )

    assert client.rpc_calls == [(
        "approve_project_blueprint",
        {
            "p_project_id": PROJECT_ID,
            "p_blueprint_id": BLUEPRINT_ID,
            "p_content_hash": content_hash,
        },
    )]
    assert result["id"] == approval_id
    assert result["approved_by"] == ACTOR_ID


def test_publication_rpc_requires_exact_approval_and_hash():
    publication_id = str(uuid4())
    approval_id = str(uuid4())
    content_hash = "c" * 64
    client = FakeClient(
        rows={"projects": [{"id": PROJECT_ID, "created_by": ACTOR_ID}]},
        rpc_data={"publish_approved_project_blueprint": {
            "publication_id": publication_id,
            "blueprint_id": BLUEPRINT_ID,
            "approval_id": approval_id,
            "content_hash": content_hash,
            "published_by": ACTOR_ID,
            "published_at": "2026-01-01T00:00:00Z",
        }},
    )

    result = blueprint_review_service.publish_blueprint(
        client,
        actor_id=ACTOR_ID,
        project_id=UUID(PROJECT_ID),
        blueprint_id=UUID(BLUEPRINT_ID),
        approval_id=UUID(approval_id),
        content_hash=content_hash,
    )

    assert client.rpc_calls[0][1] == {
        "p_project_id": PROJECT_ID,
        "p_blueprint_id": BLUEPRINT_ID,
        "p_approval_id": approval_id,
        "p_content_hash": content_hash,
    }
    assert result["id"] == publication_id


def test_authenticated_business_materializes_the_exact_published_blueprint_version():
    release_id = str(uuid4())
    client = FakeClient(
        rows={"projects": [{"id": PROJECT_ID, "created_by": ACTOR_ID}]},
        rpc_data={"materialize_published_project_blueprint": {
            "status": "materialized",
            "blueprint_id": BLUEPRINT_ID,
            "blueprint_version": 2,
            "release_id": release_id,
            "content_hash": "d" * 64,
            "modules_created": 1,
            "tasks_created": 1,
        }},
    )
    user = AuthenticatedUser(id=ACTOR_ID, email="business@example.com")
    context = AuthenticatedSupabaseContext(user=user, client=client)
    profile = UserProfile(id=ACTOR_ID, email=user.email, role="business")

    result = materialize_published_blueprint_route(
        UUID(PROJECT_ID),
        UUID(BLUEPRINT_ID),
        context,
        profile,
    )

    assert result.status == "materialized"
    assert result.blueprint_id == UUID(BLUEPRINT_ID)
    assert result.release_id == UUID(release_id)
    assert client.rpc_calls == [(
        "materialize_published_project_blueprint",
        {
            "p_project_id": PROJECT_ID,
            "p_blueprint_id": BLUEPRINT_ID,
        },
    )]


def test_learner_cannot_call_business_blueprint_materialization_route():
    client = FakeClient(rows={"projects": [{"id": PROJECT_ID, "created_by": ACTOR_ID}]})
    user = AuthenticatedUser(id=ACTOR_ID, email="learner@example.com")
    context = AuthenticatedSupabaseContext(user=user, client=client)
    profile = UserProfile(id=ACTOR_ID, email=user.email, role="learner")

    with pytest.raises(HTTPException) as error:
        materialize_published_blueprint_route(
            UUID(PROJECT_ID),
            UUID(BLUEPRINT_ID),
            context,
            profile,
        )

    assert error.value.status_code == 403
    assert client.rpc_calls == []
