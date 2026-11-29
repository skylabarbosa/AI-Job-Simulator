from types import SimpleNamespace
from uuid import UUID, uuid4

from app.schemas.requirement_baseline import RequirementBaselineChangeRequest
from app.schemas.project_planning import ProjectPlanAcceptanceCriterion
from app.services.requirement_baseline_service import stable_requirement_id


def test_stable_requirement_id_is_deterministic_across_extraction_runs():
    project_id = str(uuid4())
    first = stable_requirement_id(project_id, "functional", "Generate weekly demand forecasts.")
    second = stable_requirement_id(project_id, "functional", "Generate weekly demand forecasts.")
    assert first == second
    assert first.startswith("REQ-")
    assert first != stable_requirement_id(project_id, "functional", "Generate monthly demand forecasts.")


def test_baseline_change_request_is_explicit_and_has_optimistic_revision():
    request_id = uuid4()
    payload = RequirementBaselineChangeRequest(
        request_id=request_id,
        expected_revision=3,
        action="correct",
        requirement_id="REQ-1",
        description="Use weekly forecasts.",
    )
    assert payload.expected_revision == 3
    assert payload.action == "correct"
    assert payload.requirement_id == "REQ-1"
    dumped = payload.model_dump(mode="json", exclude={"request_id", "expected_revision"})
    assert dumped["description"] == "Use weekly forecasts."


def test_acceptance_criteria_can_carry_stable_baseline_requirement_ids():
    criterion = ProjectPlanAcceptanceCriterion(
        temporary_key="AC-1",
        description="A weekly forecast is produced.",
        task_temporary_key="TASK-1",
        requirement_ids=["REQ-1", "REQ-2"],
    )
    assert criterion.requirement_ids == ["REQ-1", "REQ-2"]
