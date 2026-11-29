import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from postgrest.exceptions import APIError

from app.api.routes.projects import delete_project
from app.core.auth import AuthenticatedUser
from app.schemas.auth import UserProfile


class FakeQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = {}
        self.is_delete = False

    def delete(self):
        self.is_delete = True
        return self

    def eq(self, field, value):
        self.filters[field] = str(value)
        return self

    def select(self, *_args):
        return self

    def execute(self):
        if self.is_delete:
            self.client.operations.append(("delete", self.table_name, self.filters.copy()))
            if self.client.delete_error:
                raise self.client.delete_error
            matches = [
                record
                for record in self.client.records[self.table_name]
                if all(str(record.get(field)) == value for field, value in self.filters.items())
            ]
            self.client.records[self.table_name] = [
                record for record in self.client.records[self.table_name] if record not in matches
            ]
            return SimpleNamespace(data=[{"id": record["id"]} for record in matches])
        return SimpleNamespace(data=[])


class FakeClient:
    def __init__(self, project):
        self.records = {"projects": [project]}
        self.operations = []
        self.delete_error = None

    def table(self, table_name):
        return FakeQuery(self, table_name)


def project_record(project_id, owner_id, project_status="draft"):
    timestamp = datetime.now(timezone.utc).isoformat()
    return {
        "id": str(project_id),
        "created_by": owner_id,
        "status": project_status,
        "created_at": timestamp,
        "updated_at": timestamp,
    }


class ProjectDeletionTests(unittest.TestCase):
    def setUp(self):
        self.project_id = uuid4()
        self.user = AuthenticatedUser(id=str(uuid4()), email="business@example.com")
        self.business = UserProfile(id=self.user.id, email=self.user.email, role="business")
        self.project = project_record(self.project_id, self.user.id)
        self.client = FakeClient(self.project)

    @patch("app.api.routes.projects._get_project")
    @patch("app.api.routes.projects.get_supabase_client")
    def test_owner_can_delete_draft_with_status_and_owner_guards(self, get_client, get_project):
        get_project.return_value = self.project
        get_client.return_value = self.client

        response = delete_project(self.project_id, self.user, self.business)

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.records["projects"], [])
        self.assertEqual(
            self.client.operations,
            [(
                "delete",
                "projects",
                {
                    "id": str(self.project_id),
                    "status": "draft",
                    "created_by": self.user.id,
                },
            )],
        )

    @patch("app.api.routes.projects._get_project")
    @patch("app.api.routes.projects.get_supabase_client")
    def test_business_user_cannot_delete_another_owners_project(self, get_client, get_project):
        get_project.return_value = project_record(self.project_id, str(uuid4()))

        with self.assertRaises(HTTPException) as error:
            delete_project(self.project_id, self.user, self.business)

        self.assertEqual(error.exception.status_code, 404)
        get_client.assert_not_called()

    @patch("app.api.routes.projects._get_project")
    @patch("app.api.routes.projects.get_supabase_client")
    def test_non_draft_project_cannot_be_deleted(self, get_client, get_project):
        get_project.return_value = project_record(self.project_id, self.user.id, "active")

        with self.assertRaises(HTTPException) as error:
            delete_project(self.project_id, self.user, self.business)

        self.assertEqual(error.exception.status_code, 409)
        get_client.assert_not_called()

    @patch("app.api.routes.projects._get_project")
    @patch("app.api.routes.projects.get_supabase_client")
    def test_saved_history_conflict_preserves_project_and_returns_archive_guidance(
        self, get_client, get_project
    ):
        self.client.delete_error = APIError({
            "code": "23503",
            "message": "update or delete violates foreign key constraint",
            "details": None,
            "hint": None,
        })
        get_project.return_value = self.project
        get_client.return_value = self.client

        with self.assertRaises(HTTPException) as error:
            delete_project(self.project_id, self.user, self.business)

        self.assertEqual(error.exception.status_code, 409)
        self.assertIn("archive", error.exception.detail)
        self.assertEqual(self.client.records["projects"], [self.project])

    @patch("app.api.routes.projects._get_project")
    @patch("app.api.routes.projects.get_supabase_client")
    def test_delete_is_rejected_if_status_changes_before_database_delete(
        self, get_client, get_project
    ):
        get_project.return_value = self.project
        self.client.records["projects"][0]["status"] = "active"
        get_client.return_value = self.client

        with self.assertRaises(HTTPException) as error:
            delete_project(self.project_id, self.user, self.business)

        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(self.client.records["projects"][0]["status"], "active")


if __name__ == "__main__":
    unittest.main()
