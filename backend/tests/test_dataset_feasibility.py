from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.routes.datasets import _inspect_csv
from app.services.dataset_feasibility_service import (
    _deterministic_mapping,
    assess_project_datasets,
)


def _dataset(file_name, row_count, columns, metadata=None):
    return {
        "id": str(uuid4()),
        "file_name": file_name,
        "row_count": row_count,
        "column_count": len(columns),
        "schema_metadata": metadata or {
            "row_count": row_count,
            "column_count": len(columns),
            "columns": columns,
            "duplicate_row_count": 0,
            "duplicate_identifiers": [],
            "insufficient_record_warning": row_count < 30,
        },
    }


def test_csv_profile_reports_missing_duplicates_and_identifier_quality():
    content = (
        b"customer_id,purchase_date,amount,region\n"
        b"C1,2026-01-01,10,North\n"
        b"C1,2026-01-01,10,North\n"
        b"C2,,20,\n"
    )
    row_count, column_count, metadata = _inspect_csv(content, "sales.csv")

    assert row_count == 3
    assert column_count == 4
    assert metadata["duplicate_row_count"] == 1
    assert metadata["columns"][0]["potential_identifier"] is True
    assert metadata["columns"][1]["missing_count"] == 1
    assert metadata["columns"][1]["missing_percentage"] == pytest.approx(33.33)
    assert metadata["insufficient_record_warning"] is True

def test_supported_partially_supported_and_unsupported_mappings_are_evidence_based():
    dataset = _dataset(
        "sales.csv",
        100,
        [
            {"name": "customer_id", "inferred_type": "string", "missing_count": 0, "missing_percentage": 0},
            {"name": "purchase_date", "inferred_type": "date", "missing_count": 2, "missing_percentage": 2},
            {"name": "purchase_amount", "inferred_type": "number", "missing_count": 0, "missing_percentage": 0},
        ],
    )
    requirements = [
        {"requirement_id": "REQ-1", "description": "Analyse customer purchase amounts by date"},
        {"requirement_id": "REQ-2", "description": "Predict employee attrition probability"},
    ]

    mapping = _deterministic_mapping(requirements, [dataset])

    by_id = {item["requirement_id"]: item for item in mapping}
    assert by_id["REQ-1"]["suitability_status"] in {"Supported", "Partially supported"}
    assert "customer" not in by_id["REQ-1"]["available_columns"] or "customer_id" in by_id["REQ-1"]["available_columns"]
    assert by_id["REQ-2"]["suitability_status"] == "Unsupported"
    assert by_id["REQ-2"]["available_columns"] == []


def test_insufficient_records_and_duplicate_records_add_limitations(monkeypatch):
    monkeypatch.setattr(
        "app.services.dataset_feasibility_service.get_llm_provider",
        lambda: (_ for _ in ()).throw(RuntimeError("provider unavailable")),
    )
    extraction = SimpleNamespace(
        functional_requirements=[
            SimpleNamespace(
                requirement_id="REQ-1",
                description="Analyse customer purchases",
                provenance="client_stated",
                extraction_status="extracted",
            )
        ],
        non_functional_requirements=[],
    )
    dataset = _dataset(
        "small.csv",
        5,
        [{"name": "customer_id", "inferred_type": "string", "missing_count": 0, "missing_percentage": 0}],
        metadata={
            "row_count": 5,
            "column_count": 1,
            "columns": [{"name": "customer_id", "inferred_type": "string", "missing_count": 0, "missing_percentage": 0}],
            "duplicate_row_count": 2,
            "duplicate_identifiers": [{"column": "customer_id", "duplicate_count": 2}],
            "insufficient_record_warning": True,
        },
    )

    assessment = assess_project_datasets(
        project={"id": uuid4(), "name": "Retention", "business_problem": "Analyse customers", "desired_outcome": "A report"},
        extraction=extraction,
        datasets=[dataset],
    )

    assert assessment.dataset_suitability in {
        "Feasible with limitations",
        "Additional data required",
        "Not currently feasible",
    }
    assert any("duplicate" in item.lower() for item in assessment.data_quality_limitations)
    assert any("5 records" in item for item in assessment.potential_analytical_limitations)


def test_mocked_ai_output_is_validated_and_must_use_exact_requirement_ids(monkeypatch):
    class Provider:
        def generate(self, _prompt, **_kwargs):
            return SimpleNamespace(content='{"mapping":[]}')

    monkeypatch.setattr(
        "app.services.dataset_feasibility_service.get_llm_provider",
        lambda: Provider(),
    )
    extraction = SimpleNamespace(
        functional_requirements=[
            SimpleNamespace(
                requirement_id="REQ-REAL",
                description="Analyse customer purchases",
                provenance="client_stated",
                extraction_status="extracted",
            )
        ],
        non_functional_requirements=[],
    )
    dataset = _dataset(
        "sales.csv",
        100,
        [{"name": "customer_id", "inferred_type": "string", "missing_count": 0, "missing_percentage": 0}],
    )

    assessment = assess_project_datasets(
        project={"id": uuid4(), "name": "Sales", "business_problem": "Analyse sales", "desired_outcome": "Report"},
        extraction=extraction,
        datasets=[dataset],
    )

    assert {item.requirement_id for item in assessment.mapping} == {"REQ-REAL"}
