from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.schemas.client_submissions import ClientSubmissionDraft
from app.schemas.auth import UserProfile
from app.api.routes.client_submissions import _require_business_client
from app.services.client_submission_service import (
    add_attachment,
    create_draft,
    get_attachment_url,
    get_draft,
    save_draft,
    start_new_draft,
    submit_version,
)


ACTOR_ID = "00000000-0000-4000-8000-000000000001"
OTHER_ACTOR_ID = "00000000-0000-4000-8000-000000000002"


def draft(**changes):
    values = {
        "project_title": "Inventory forecasting",
        "business_problem": "Forecasting is unreliable.",
        "industry": "Retail",
        "current_situation": "Planners use weekly spreadsheets.",
        "expected_outcome": "Reduce forecast error.",
        "requirements": "Use the historical sales dataset.",
        "constraints": "Do not expose customer data.",
    }
    values.update(changes)
    return ClientSubmissionDraft.model_validate(values)


def project_record(project_id, *, owner_id=ACTOR_ID, status="draft"):
    return {"id": str(project_id), "created_by": owner_id, "status": status}


def submission_record(project_id, *, owner_id=ACTOR_ID, submission_id=None, payload=None):
    now = datetime.now(timezone.utc).isoformat()
    return {
        "id": str(submission_id or uuid4()),
        "project_id": str(project_id),
        "status": "draft",
        "created_by": owner_id,
        "created_at": now,
        "updated_at": now,
        "submitted_at": None,
        "draft_raw_submission": "Forecasting is unreliable.",
        "draft_structured_payload": payload or draft().model_dump() | {"attachments": []},
        "draft_domain_key": "retail",
    }


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = []
        self.operation = "read"
        self.changes = None
        self.values = None
        self.single = False
        self.descending = False

    def select(self, *_args):
        return self

    def eq(self, field, value):
        self.filters.append((field, value))
        return self

    def maybe_single(self):
        self.single = True
        return self

    def order(self, _field, *, desc=False):
        self.descending = desc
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
            if all(str(row.get(field)) == str(value) for field, value in self.filters)
        ]
        if self.operation == "insert":
            record = {
                **self.values,
                "id": str(uuid4()),
                "status": "draft",
                "created_by": self.client.actor_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "submitted_at": None,
            }
            rows.append(record)
            matched = [record]
        elif self.operation == "update":
            for row in matched:
                row.update(self.changes)
                row["updated_at"] = datetime.now(timezone.utc).isoformat()
        if self.descending:
            matched = sorted(matched, key=lambda row: row.get("version", 0), reverse=True)
        if self.single:
            return SimpleNamespace(data=matched[0]) if matched else None
        return SimpleNamespace(data=matched)


class FakeClient:
    def __init__(self, records, actor_id=ACTOR_ID, rpc_response=None):
        self.records = records
        self.actor_id = actor_id
        self.rpc_response = rpc_response
        self.rpc_calls = []

    def table(self, table_name):
        return FakeQuery(self, table_name)

    def rpc(self, name, args):
        self.rpc_calls.append((name, args))
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=self.rpc_response))


def owned_records(project_id, submission_id=None):
    submission = submission_record(project_id, submission_id=submission_id)
    return {
        "projects": [project_record(project_id)],
        "client_submissions": [submission],
        "client_submission_versions": [],
    }, submission


def test_create_draft_uses_authenticated_owner_and_stores_structured_fields():
    project_id = uuid4()
    client = FakeClient({"projects": [project_record(project_id)]})

    result = create_draft(client, actor_id=ACTOR_ID, project_id=project_id, draft=draft())

    saved = result["submission"]
    assert saved["created_by"] == ACTOR_ID
    assert saved["project_id"] == str(project_id)
    assert saved["draft_structured_payload"]["current_situation"] == "Planners use weekly spreadsheets."
    assert saved["draft_domain_key"] == "retail"


def test_wrong_owner_cannot_retrieve_or_edit_submission():
    project_id = uuid4()
    submission_id = uuid4()
    records, _ = owned_records(project_id, submission_id)
    client = FakeClient(records, actor_id=OTHER_ACTOR_ID)

    with pytest.raises(HTTPException) as error:
        get_draft(client, actor_id=OTHER_ACTOR_ID, submission_id=submission_id)

    assert error.value.status_code == 404


def test_wrong_owner_cannot_create_attachment_download_url():
    project_id = uuid4()
    submission_id = uuid4()
    attachment_id = uuid4()
    payload = draft().model_dump() | {
        "attachments": [{
            "id": str(attachment_id),
            "storage_path": f"{project_id}/client-submissions/{submission_id}/{attachment_id}/private.pdf",
        }],
    }
    records, _ = owned_records(project_id, submission_id)
    records["client_submissions"][0]["draft_structured_payload"] = payload
    storage_client = Mock()

    with pytest.raises(HTTPException) as error:
        get_attachment_url(
            FakeClient(records),
            storage_client,
            actor_id=OTHER_ACTOR_ID,
            submission_id=submission_id,
            attachment_id=attachment_id,
        )

    assert error.value.status_code == 404
    storage_client.storage.from_.assert_not_called()


def test_draft_edit_preserves_private_attachment_references():
    project_id = uuid4()
    submission_id = uuid4()
    attachment = {
        "id": str(uuid4()),
        "file_name": "sales.csv",
        "storage_path": f"{project_id}/client-submissions/{submission_id}/sales.csv",
        "file_type": "text/csv",
        "file_size": 24,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    records, _ = owned_records(project_id, submission_id)
    records["client_submissions"][0]["draft_structured_payload"]["attachments"] = [attachment]
    client = FakeClient(records)

    result = save_draft(
        client,
        actor_id=ACTOR_ID,
        submission_id=submission_id,
        draft=draft(expected_outcome="Improve forecast accuracy."),
    )

    payload = result["submission"]["draft_structured_payload"]
    assert payload["expected_outcome"] == "Improve forecast accuracy."
    assert payload["attachments"] == [attachment]
    assert records["client_submission_versions"] == []


def test_latest_immutable_version_can_be_restored_as_a_mutable_draft():
    project_id = uuid4()
    submission_id = uuid4()
    records, submission = owned_records(project_id, submission_id)
    version_payload = draft(industry="Retail operations").model_dump() | {"attachments": []}
    records["client_submission_versions"].append({
        "id": str(uuid4()),
        "submission_id": str(submission_id),
        "version": 1,
        "raw_submission": version_payload["business_problem"],
        "structured_payload": version_payload,
        "domain_key": "retail-operations",
        "content_hash": "a" * 64,
        "content_hash_format": "source_submission_v1",
        "created_by": ACTOR_ID,
        "created_at": submission["created_at"],
        "submitted_at": submission["created_at"],
    })
    client = FakeClient(records)

    restored = start_new_draft(client, actor_id=ACTOR_ID, submission_id=submission_id)

    assert restored["submission"]["draft_structured_payload"]["industry"] == "Retail operations"
    assert len(records["client_submission_versions"]) == 1


def test_submit_calls_version_rpc_with_user_context_and_returns_database_hash():
    project_id = uuid4()
    submission_id = uuid4()
    records, submission = owned_records(project_id, submission_id)
    persisted_version = {
        "id": str(uuid4()),
        "submission_id": str(submission_id),
        "project_id": str(project_id),
        "version": 1,
        "raw_submission": submission["draft_raw_submission"],
        "structured_payload": submission["draft_structured_payload"],
        "domain_key": "retail",
        "content_hash": "b" * 64,
        "content_hash_format": "source_submission_v1",
        "created_by": ACTOR_ID,
        "created_at": submission["created_at"],
        "submitted_at": submission["created_at"],
    }
    client = FakeClient(records, rpc_response=persisted_version)

    result = submit_version(client, actor_id=ACTOR_ID, submission_id=submission_id)

    assert result["version"]["content_hash"] == "b" * 64
    assert client.rpc_calls[0][0] == "submit_client_submission_version"
    assert client.rpc_calls[0][1]["target_submission_id"] == str(submission_id)
    assert client.rpc_calls[0][1]["structured_payload"] == submission["draft_structured_payload"]


def test_duplicate_unchanged_submit_reuses_latest_persisted_version():
    project_id = uuid4()
    submission_id = uuid4()
    records, submission = owned_records(project_id, submission_id)
    existing = {
        "id": str(uuid4()),
        "submission_id": str(submission_id),
        "version": 1,
        "raw_submission": submission["draft_raw_submission"],
        "structured_payload": submission["draft_structured_payload"],
        "domain_key": "retail",
        "content_hash": "c" * 64,
        "content_hash_format": "source_submission_v1",
        "created_by": ACTOR_ID,
        "created_at": submission["created_at"],
        "submitted_at": submission["created_at"],
    }
    records["client_submission_versions"].append(existing)
    client = FakeClient(records)

    result = submit_version(client, actor_id=ACTOR_ID, submission_id=submission_id)

    assert result["version"]["id"] == existing["id"]
    assert client.rpc_calls == []


def test_database_generated_hash_is_validated_before_returning():
    project_id = uuid4()
    submission_id = uuid4()
    records, submission = owned_records(project_id, submission_id)
    client = FakeClient(records, rpc_response={
        "submission_id": str(submission_id),
        "created_by": ACTOR_ID,
        "content_hash": "not-a-hash",
    })

    with pytest.raises(HTTPException) as error:
        submit_version(client, actor_id=ACTOR_ID, submission_id=submission_id)

    assert error.value.status_code == 500


def test_non_draft_project_cannot_create_or_edit_intake():
    project_id = uuid4()
    client = FakeClient({"projects": [project_record(project_id, status="active")]})

    with pytest.raises(HTTPException) as error:
        create_draft(client, actor_id=ACTOR_ID, project_id=project_id, draft=draft())

    assert error.value.status_code == 409
    assert client.records.get("client_submissions", []) == []


def test_only_business_profiles_can_access_client_intake():
    business = UserProfile(id=ACTOR_ID, role="business")
    admin = UserProfile(id=OTHER_ACTOR_ID, role="admin")

    _require_business_client(business)
    with pytest.raises(HTTPException) as error:
        _require_business_client(admin)

    assert error.value.status_code == 403


def test_attachment_file_type_is_validated_before_storage_upload():
    project_id = uuid4()
    submission_id = uuid4()
    records, _ = owned_records(project_id, submission_id)
    storage = Mock()

    with pytest.raises(HTTPException) as error:
        add_attachment(
            FakeClient(records),
            storage,
            actor_id=ACTOR_ID,
            submission_id=submission_id,
            file_name="payload.html",
            content_type="text/html",
            content=b"<script>alert(1)</script>",
            max_size=10 * 1024 * 1024,
        )

    assert error.value.status_code == 422
    storage.storage.from_.assert_not_called()
