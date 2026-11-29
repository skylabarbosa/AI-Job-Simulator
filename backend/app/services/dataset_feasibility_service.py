import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import ValidationError

from app.prompts.dataset_feasibility import (
    FEASIBILITY_SYSTEM_INSTRUCTION,
    PROMPT_VERSION,
    build_dataset_feasibility_prompt,
)
from app.schemas.datasets import DatasetFeasibilityAssessment, RequirementDatasetMapping
from app.schemas.requirement_extraction import RequirementExtractionOutput
from app.services.llm_provider import (
    LLMProviderError,
    get_llm_provider,
    parse_json,
)


STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "of", "on", "or", "the", "to", "with", "that", "this", "will", "should",
}


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", value.lower())
        if len(token) > 2 and token not in STOP_WORDS
    }


def _compact_datasets(datasets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    compact = []
    for dataset in datasets:
        metadata = dataset.get("schema_metadata") if isinstance(dataset.get("schema_metadata"), dict) else {}
        compact.append({
            "dataset_id": str(dataset["id"]),
            "file_name": dataset["file_name"],
            "row_count": metadata.get("row_count", dataset.get("row_count")),
            "column_count": metadata.get("column_count", dataset.get("column_count")),
            "duplicate_row_count": metadata.get("duplicate_row_count", 0),
            "duplicate_identifiers": metadata.get("duplicate_identifiers", []),
            "insufficient_record_warning": metadata.get("insufficient_record_warning", False),
            "columns": [
                {
                    key: column[key]
                    for key in (
                        "name", "inferred_type", "missing_count", "missing_percentage",
                        "unique_count", "unique_ratio", "potential_identifier",
                        "min", "max", "potential_outlier_count",
                    )
                    if key in column
                }
                for column in metadata.get("columns", [])
                if isinstance(column, dict)
            ],
        })
    return compact


def _deterministic_mapping(
    requirements: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    compact = _compact_datasets(datasets)
    columns = [
        (str(column["name"]), dataset)
        for dataset in compact
        for column in dataset["columns"]
    ]
    mapping = []
    for requirement in requirements:
        requirement_id = str(requirement["requirement_id"])
        description = str(requirement["description"])
        req_tokens = _tokens(description)
        available = []
        supporting = []
        for name, dataset in columns:
            if _tokens(name) & req_tokens:
                available.append(name)
                supporting.append(
                    f"{name} exists in {dataset['file_name']} "
                    f"({next((c['inferred_type'] for c in dataset['columns'] if c['name'] == name), 'unknown')})"
                )
        available = list(dict.fromkeys(available))
        quality = []
        missing = []
        for name in available:
            for dataset in compact:
                column = next((item for item in dataset["columns"] if item["name"] == name), None)
                if not column:
                    continue
                if column.get("missing_percentage", 0) > 0:
                    quality.append(
                        f"{name} has {column['missing_percentage']}% missing values"
                    )
                if column.get("potential_outlier_count", 0) > 0:
                    quality.append(
                        f"{name} has {column['potential_outlier_count']} potential outliers"
                    )
        if available:
            status_name = "Supported" if len(available) >= 2 or not req_tokens else "Partially supported"
        else:
            status_name = "Unsupported"
            missing.append("No supplied dataset column is evidenced for this requirement")
        for dataset in compact:
            if dataset["insufficient_record_warning"]:
                quality.append(
                    f"{dataset['file_name']} contains fewer than 30 records "
                    f"({dataset['row_count']} supplied)"
                )
            if dataset["duplicate_row_count"]:
                quality.append(
                    f"{dataset['file_name']} contains {dataset['duplicate_row_count']} duplicate-row occurrences"
                )
        mapping.append({
            "requirement_id": requirement_id,
            "requirement_description": description,
            "required_information": sorted(req_tokens),
            "available_columns": available,
            "supporting_evidence": supporting,
            "missing_information": missing,
            "data_quality_concerns": list(dict.fromkeys(quality)),
            "suitability_status": status_name,
            "explanation": (
                f"The supplied profile provides evidence for {', '.join(available)}."
                if available
                else "No supplied column provides direct evidence for this requirement."
            ),
        })
    return mapping


def assess_project_datasets(
    *,
    project: dict[str, Any],
    extraction: RequirementExtractionOutput,
    datasets: list[dict[str, Any]],
    analysis_run_id: UUID | None = None,
    extraction_run_id: UUID | None = None,
) -> DatasetFeasibilityAssessment:
    requirements = [
        {
            "requirement_id": item.requirement_id,
            "description": item.description,
            "provenance": item.provenance,
            "extraction_status": item.extraction_status,
        }
        for item in [
            *extraction.functional_requirements,
            *extraction.non_functional_requirements,
        ]
        if item.provenance in {"client_stated", "document_extracted", "client_clarification"}
        and item.extraction_status == "extracted"
    ]
    deterministic = _deterministic_mapping(requirements, datasets)
    mapping = deterministic
    try:
        provider = get_llm_provider()
        prompt = build_dataset_feasibility_prompt(
            project={
                "name": project.get("name"),
                "business_problem": project.get("business_problem"),
                "desired_outcome": project.get("desired_outcome"),
            },
            requirements=requirements,
            datasets=_compact_datasets(datasets),
            deterministic_mapping=deterministic,
        )
        raw = parse_json(provider.generate(
            prompt,
            temperature=0.1,
            system_instruction=FEASIBILITY_SYSTEM_INSTRUCTION,
        ).content)
        raw_mapping = raw.get("mapping")
        if isinstance(raw_mapping, list):
            valid_ids = {item["requirement_id"] for item in requirements}
            filtered = [
                item for item in raw_mapping
                if isinstance(item, dict)
                and item.get("requirement_id") in valid_ids
            ]
            if len(filtered) == len(requirements):
                mapping = [
                    RequirementDatasetMapping.model_validate(item).model_dump(mode="json")
                    for item in filtered
                ]
    except (LLMProviderError, ValidationError, KeyError, TypeError, RuntimeError):
        pass

    try:
        assessment = DatasetFeasibilityAssessment.model_validate({
            "project_id": project["id"],
            "analysis_run_id": str(analysis_run_id) if analysis_run_id else None,
            "extraction_run_id": str(extraction_run_id) if extraction_run_id else None,
            "dataset_suitability": _overall_outcome(mapping, datasets),
            "requirement_coverage": _coverage(mapping),
            "data_quality_limitations": _quality_limitations(datasets),
            "missing_information": list(dict.fromkeys(
                item for result in mapping for item in result["missing_information"]
            )),
            "potential_analytical_limitations": _analytical_limitations(datasets, mapping),
            "recommendations": _recommendations(mapping),
            "unresolved_questions": _unresolved_questions(mapping),
            "mapping": mapping,
            "assessed_at": datetime.now(timezone.utc),
        })
        return assessment
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI dataset assessment returned invalid structured output",
        ) from error


def _coverage(mapping: list[dict[str, Any]]) -> dict[str, int]:
    counts = {status_name: 0 for status_name in (
        "Supported", "Partially supported", "Unsupported",
        "Requires clarification", "Cannot be verified",
    )}
    for item in mapping:
        counts[item["suitability_status"]] = counts.get(item["suitability_status"], 0) + 1
    return counts


def _overall_outcome(
    mapping: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
) -> str:
    if not datasets:
        return "Assessment incomplete"
    statuses = {item["suitability_status"] for item in mapping}
    if "Unsupported" in statuses:
        if not statuses.intersection({"Supported", "Partially supported"}):
            return "Not currently feasible"
        return "Additional data required"
    if "Cannot be verified" in statuses or "Requires clarification" in statuses:
        return "Feasible with limitations"
    if any(
        result.get("data_quality_concerns")
        for result in mapping
    ):
        return "Feasible with limitations"
    if mapping and statuses == {"Supported"}:
        return "Feasible"
    return "Feasible with limitations"


def _quality_limitations(datasets: list[dict[str, Any]]) -> list[str]:
    findings = []
    for dataset in datasets:
        metadata = dataset.get("schema_metadata") or {}
        if metadata.get("duplicate_row_count"):
            findings.append(
                f"{dataset['file_name']} has {metadata['duplicate_row_count']} duplicate-row occurrences"
            )
        for column in metadata.get("columns", []):
            if column.get("missing_percentage", 0) > 0:
                findings.append(
                    f"{dataset['file_name']}: {column['name']} has "
                    f"{column['missing_percentage']}% missing values"
                )
            if column.get("duplicate_count"):
                findings.append(
                    f"{dataset['file_name']}: {column['name']} has duplicate identifiers"
                )
        for duplicate in metadata.get("duplicate_identifiers", []):
            findings.append(
                f"{dataset['file_name']}: {duplicate['column']} has "
                f"{duplicate['duplicate_count']} duplicate identifier values"
            )
    return list(dict.fromkeys(findings))


def _analytical_limitations(
    datasets: list[dict[str, Any]],
    mapping: list[dict[str, Any]],
) -> list[str]:
    limitations = []
    for dataset in datasets:
        metadata = dataset.get("schema_metadata") or {}
        if metadata.get("insufficient_record_warning"):
            limitations.append(
                f"{dataset['file_name']} has only {metadata.get('row_count', 0)} records"
            )
    for result in mapping:
        if result["suitability_status"] in {"Unsupported", "Cannot be verified"}:
            limitations.append(
                f"{result['requirement_id']} cannot be demonstrated from the supplied evidence"
            )
    return list(dict.fromkeys(limitations))


def _recommendations(mapping: list[dict[str, Any]]) -> list[str]:
    recommendations = []
    for result in mapping:
        if result["suitability_status"] == "Unsupported":
            recommendations.append(
                f"Provide evidence or change scope for {result['requirement_id']}: "
                f"{result['requirement_description']}"
            )
        elif result["suitability_status"] == "Requires clarification":
            recommendations.append(
                f"Clarify the definition or required information for {result['requirement_id']}"
            )
        elif result["suitability_status"] == "Partially supported":
            recommendations.append(
                f"Resolve missing information or accept limitations for {result['requirement_id']}"
            )
    return list(dict.fromkeys(recommendations))


def _unresolved_questions(mapping: list[dict[str, Any]]) -> list[str]:
    questions = []
    for result in mapping:
        if result["suitability_status"] in {
            "Partially supported", "Unsupported",
            "Requires clarification", "Cannot be verified",
        }:
            questions.append(
                f"Can you confirm or provide the missing information needed for "
                f"{result['requirement_id']} ({result['requirement_description']})?"
            )
    return list(dict.fromkeys(questions))
