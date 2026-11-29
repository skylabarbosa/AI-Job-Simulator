import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException

from app.api.routes.business_workspace import (
    patch_business_profile,
    read_agent_activity,
    read_business_reports,
    read_workspace_summary,
)
from app.schemas.auth import UserProfile
from app.schemas.business_workspace import BusinessProfileUpdateRequest


class FakeWorkspaceQuery:
    def __init__(self, client, table_name):
        self.client = client
        self.table_name = table_name
        self.filters = {}
        self.in_filters = {}
        self.update_payload = None

    def select(self, *_args):
        return self

    def update(self, payload):
        self.update_payload = payload
        return self

    def eq(self, field, value):
        self.filters[field] = str(value)
        return self

    def in_(self, field, values):
        self.in_filters[field] = {str(v) for v in values}
        return self

    def order(self, *_args, **_kwargs):
        return self

    def execute(self):
        rows = list(self.client.tables.get(self.table_name, []))
        matched = [
            row
            for row in rows
            if all(str(row.get(k)) == v for k, v in self.filters.items())
            and all(str(row.get(k)) in vals for k, vals in self.in_filters.items())
        ]
        if self.update_payload is not None:
            for row in matched:
                row.update(self.update_payload)
            return SimpleNamespace(data=matched)
        return SimpleNamespace(data=matched)


class FakeWorkspaceClient:
    def __init__(self, tables):
        self.tables = tables

    def table(self, table_name):
        return FakeWorkspaceQuery(self, table_name)


class BusinessWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.owner_id = str(uuid4())
        self.other_id = str(uuid4())
        self.now = datetime.now(timezone.utc).isoformat()
        self.draft_id = str(uuid4())
        self.awaiting_id = str(uuid4())
        self.published_id = str(uuid4())
        self.other_project_id = str(uuid4())
        self.sub_id = str(uuid4())
        self.bp_valid_id = str(uuid4())
        self.bp_pub_id = str(uuid4())
        self.approval_id = str(uuid4())
        self.sim_id = str(uuid4())

        self.business_profile = UserProfile(
            id=self.owner_id,
            email="biz@example.com",
            display_name="Business User",
            role="business",
        )
        self.learner_profile = UserProfile(
            id=str(uuid4()),
            email="learner@example.com",
            display_name="Learner",
            role="learner",
        )

        self.tables = {
            "users": [
                {
                    "id": self.owner_id,
                    "email": "biz@example.com",
                    "display_name": "Business User",
                    "role": "business",
                }
            ],
            "projects": [
                {
                    "id": self.draft_id,
                    "name": "Market Analysis",
                    "slug": "market-analysis",
                    "business_problem": "Analyze market trends",
                    "work_requirements": "Build market dashboard",
                    "desired_outcome": "Actionable report",
                    "created_by": self.owner_id,
                    "status": "draft",
                    "created_at": self.now,
                    "updated_at": self.now,
                },
                {
                    "id": self.awaiting_id,
                    "name": "Churn Prediction",
                    "slug": "churn-prediction",
                    "business_problem": "Predict customer churn",
                    "work_requirements": "Model churn risk",
                    "desired_outcome": "Retention playbooks",
                    "created_by": self.owner_id,
                    "status": "draft",
                    "created_at": self.now,
                    "updated_at": self.now,
                },
                {
                    "id": self.published_id,
                    "name": "Toxic Analysis",
                    "slug": "toxic-analysis",
                    "business_problem": "Identify harmful language patterns",
                    "work_requirements": "Classify text",
                    "desired_outcome": "Moderation pipeline",
                    "created_by": self.owner_id,
                    "status": "active",
                    "created_at": self.now,
                    "updated_at": self.now,
                },
                {
                    "id": self.other_project_id,
                    "name": "Other Owners Project",
                    "slug": "other-project",
                    "business_problem": "Hidden",
                    "created_by": self.other_id,
                    "status": "draft",
                    "created_at": self.now,
                    "updated_at": self.now,
                },
            ],
            "client_submissions": [
                {
                    "id": self.sub_id,
                    "project_id": self.draft_id,
                    "status": "submitted",
                    "draft_structured_payload": {"industry": "Data Analytics"},
                    "draft_domain_key": "data-analytics",
                    "updated_at": self.now,
                }
            ],
            "client_submission_versions": [
                {
                    "id": str(uuid4()),
                    "submission_id": self.sub_id,
                    "version": 1,
                    "structured_payload": {"industry": "Data Analytics"},
                    "domain_key": "data-analytics",
                    "submitted_at": self.now,
                }
            ],
            "requirement_extraction_runs": [
                {
                    "id": str(uuid4()),
                    "project_id": self.draft_id,
                    "extraction_status": "completed",
                    "provider": "gemini",
                    "model": "gemini-2.5-flash",
                    "created_at": self.now,
                }
            ],
            "requirement_analysis_runs": [],
            "datasets": [
                {
                    "id": str(uuid4()),
                    "project_id": self.published_id,
                    "status": "ready",
                    "created_at": self.now,
                }
            ],
            "project_plan_generation_runs": [],
            "project_plans": [
                {
                    "id": str(uuid4()),
                    "project_id": self.awaiting_id,
                    "status": "validated",
                    "plan_version": 1,
                    "created_at": self.now,
                }
            ],
            "project_blueprint_versions": [
                {
                    "id": self.bp_valid_id,
                    "project_id": self.awaiting_id,
                    "blueprint_version": 1,
                    "lifecycle_status": "valid",
                    "generation_status": "generated",
                    "validation_status": "valid",
                    "created_at": self.now,
                },
                {
                    "id": self.bp_pub_id,
                    "project_id": self.published_id,
                    "blueprint_version": 1,
                    "lifecycle_status": "valid",
                    "generation_status": "generated",
                    "validation_status": "valid",
                    "created_at": self.now,
                },
            ],
            "blueprint_approvals": [
                {
                    "id": self.approval_id,
                    "project_id": self.published_id,
                    "blueprint_id": self.bp_pub_id,
                    "approved_at": self.now,
                }
            ],
            "blueprint_publications": [
                {
                    "id": str(uuid4()),
                    "project_id": self.published_id,
                    "blueprint_id": self.bp_pub_id,
                    "published_at": self.now,
                }
            ],
            "client_chat_conversations": [
                {
                    "id": str(uuid4()),
                    "project_id": self.draft_id,
                    "updated_at": self.now,
                    "created_at": self.now,
                }
            ],
            "modules": [{"project_id": self.published_id, "status": "active"}],
            "tasks": [{"project_id": self.published_id, "status": "active"}],
            "simulations": [
                {
                    "id": self.sim_id,
                    "project_id": self.published_id,
                    "status": "completed",
                }
            ],
            "submissions": [
                {
                    "id": str(uuid4()),
                    "simulation_id": self.sim_id,
                    "status": "submitted",
                }
            ],
        }
        self.client = FakeWorkspaceClient(self.tables)

    def test_workspace_summary_counts_and_stages(self):
        from unittest.mock import patch

        with patch("app.api.routes.business_workspace.get_supabase_client", return_value=self.client):
            summary = read_workspace_summary(profile=self.business_profile)

        self.assertEqual(summary.totals.total, 3)
        self.assertEqual(summary.totals.published, 1)
        self.assertEqual(summary.totals.drafts, 2)
        self.assertEqual(summary.totals.awaiting_approval, 1)

        by_name = {item.name: item for item in summary.projects}
        self.assertNotIn("Other Owners Project", by_name)

        market = by_name["Market Analysis"]
        self.assertEqual(market.domain, "Data Analytics")
        self.assertEqual(market.card_stages.brief, "completed")
        self.assertEqual(market.card_stages.requirements, "in_progress")
        self.assertEqual(market.card_stages.plan, "pending")
        self.assertFalse(market.awaiting_approval)

        churn = by_name["Churn Prediction"]
        self.assertTrue(churn.awaiting_approval)
        self.assertEqual(churn.latest_blueprint_status, "valid_ready_for_review")

        toxic = by_name["Toxic Analysis"]
        self.assertEqual(toxic.domain, "NLP / Text Analytics")
        self.assertEqual(toxic.card_stages.blueprint, "completed")
        self.assertEqual(toxic.workflow_stages.publication, "completed")
        self.assertTrue(toxic.materialized)

    def test_agent_activity_and_reports(self):
        from unittest.mock import patch

        with patch("app.api.routes.business_workspace.get_supabase_client", return_value=self.client):
            activity = read_agent_activity(limit=20, profile=self.business_profile)
            reports = read_business_reports(profile=self.business_profile)

        self.assertGreaterEqual(len(activity.items), 5)
        self.assertEqual(reports.total_learner_simulations, 1)
        self.assertEqual(reports.completed_learner_simulations, 1)
        self.assertEqual(reports.total_learner_submissions, 1)
        self.assertEqual(reports.total_datasets, 1)

    def test_learner_cannot_access_business_workspace(self):
        with self.assertRaises(HTTPException) as err:
            read_workspace_summary(profile=self.learner_profile)
        self.assertEqual(err.exception.status_code, 403)

    def test_patch_business_profile_updates_display_name(self):
        context = SimpleNamespace(client=self.client)
        updated = patch_business_profile(
            BusinessProfileUpdateRequest(display_name="  Skyla Corp  "),
            context=context,
            profile=self.business_profile,
        )
        self.assertEqual(updated.display_name, "Skyla Corp")
        self.assertEqual(self.tables["users"][0]["display_name"], "Skyla Corp")


if __name__ == "__main__":
    unittest.main()
