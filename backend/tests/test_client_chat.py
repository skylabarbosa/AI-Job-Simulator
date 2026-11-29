from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

from app.api.routes.client_chat import _require_business_client
from app.schemas.auth import UserProfile
from app.schemas.client_chat import ClientChatMessageCreate
from app.services.client_chat_service import (
    ensure_conversation,
    get_conversation,
    send_message,
)


ACTOR_ID = "00000000-0000-4000-8000-000000000001"
OTHER_ACTOR_ID = "00000000-0000-4000-8000-000000000002"


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.operation = "read"
        self.values = None
        self.single = False
        self.order_field = None

    def select(self, *_args):
        return self

    def eq(self, field, value):
        self.filters.append((field, value))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def order(self, field):
        self.order_field = field
        return self

    def insert(self, values):
        self.operation = "insert"
        self.values = values
        return self

    def execute(self):
        rows = self.client.records.setdefault(self.table_name, [])
        matched = [
            row for row in rows
            if all(str(row.get(field)) == str(value) for field, value in self.filters)
        ]
        if self.operation == "insert":
            record = {
                **self.values,
                "id": str(uuid4()),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            rows.append(record)
            matched = [record]
        if self.order_field:
            matched = sorted(matched, key=lambda row: row[self.order_field])
        if self.single:
            return SimpleNamespace(data=matched[0]) if matched else None
        return SimpleNamespace(data=matched)


class FakeClient:
    def __init__(self, records):
        self.records = records

    def table(self, table_name):
        return FakeQuery(self, table_name)


def owned_records(project_id: UUID, submission_id: UUID, conversation_id: UUID | None = None):
    conversation_id = conversation_id or uuid4()
    now = datetime.now(timezone.utc).isoformat()
    records = {
        "projects": [{"id": str(project_id), "created_by": ACTOR_ID}],
        "client_submissions": [{
            "id": str(submission_id),
            "project_id": str(project_id),
            "created_by": ACTOR_ID,
        }],
        "client_chat_conversations": [{
            "id": str(conversation_id),
            "project_id": str(project_id),
            "submission_id": str(submission_id),
            "client_id": ACTOR_ID,
            "created_at": now,
            "updated_at": now,
        }],
        "client_chat_messages": [],
    }
    return records, conversation_id


def test_ensure_conversation_reuses_owned_submission_conversation():
    project_id, submission_id = uuid4(), uuid4()
    records, conversation_id = owned_records(project_id, submission_id)
    client = FakeClient(records)

    existing = ensure_conversation(
        client,
        actor_id=ACTOR_ID,
        project_id=project_id,
        submission_id=submission_id,
    )
    created = ensure_conversation(
        client,
        actor_id=ACTOR_ID,
        project_id=project_id,
        submission_id=submission_id,
    )

    assert existing["id"] == str(conversation_id)
    assert created["id"] == str(conversation_id)
    assert len(records["client_chat_conversations"]) == 1


def test_other_client_cannot_create_or_read_conversation():
    project_id, submission_id = uuid4(), uuid4()
    records, conversation_id = owned_records(project_id, submission_id)
    client = FakeClient(records)

    with pytest.raises(HTTPException) as create_error:
        ensure_conversation(
            client,
            actor_id=OTHER_ACTOR_ID,
            project_id=project_id,
            submission_id=submission_id,
        )
    with pytest.raises(HTTPException) as read_error:
        get_conversation(
            client,
            actor_id=OTHER_ACTOR_ID,
            conversation_id=conversation_id,
        )

    assert create_error.value.status_code == 404
    assert read_error.value.status_code == 404


def test_message_send_and_history_are_scoped_to_conversation():
    project_id, submission_id = uuid4(), uuid4()
    records, conversation_id = owned_records(project_id, submission_id)
    client = FakeClient(records)

    saved = send_message(
        client,
        actor_id=ACTOR_ID,
        conversation_id=conversation_id,
        content="A message",
    )
    result = get_conversation(
        client,
        actor_id=ACTOR_ID,
        conversation_id=conversation_id,
    )

    assert saved["sender_id"] == ACTOR_ID
    assert saved["sender_role"] == "client"
    assert result["messages"] == [saved]


def test_other_client_cannot_send_to_another_clients_conversation():
    project_id, submission_id = uuid4(), uuid4()
    records, conversation_id = owned_records(project_id, submission_id)

    with pytest.raises(HTTPException) as error:
        send_message(
            FakeClient(records),
            actor_id=OTHER_ACTOR_ID,
            conversation_id=conversation_id,
            content="Unauthorized",
        )

    assert error.value.status_code == 404
    assert records["client_chat_messages"] == []


def test_message_content_is_trimmed_and_rejects_blank_input():
    assert ClientChatMessageCreate(content="  Hello  ").content == "Hello"
    with pytest.raises(ValueError):
        ClientChatMessageCreate(content="   ")


def test_client_chat_is_limited_to_business_profiles():
    business = UserProfile(
        id=ACTOR_ID,
        email="business@example.test",
        display_name="Business",
        role="business",
    )
    learner = UserProfile(
        id=OTHER_ACTOR_ID,
        email="learner@example.test",
        display_name="Learner",
        role="learner",
    )

    _require_business_client(business)
    with pytest.raises(HTTPException) as error:
        _require_business_client(learner)

    assert error.value.status_code == 403
