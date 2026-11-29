import json
from typing import Any


PROMPT_VERSION = "dataset-feasibility-v1"

FEASIBILITY_SYSTEM_INSTRUCTION = (
    "You are assessing whether uploaded datasets can support confirmed business requirements. "
    "Use only supplied requirement IDs and supplied dataset evidence. Never invent columns, "
    "values, record counts, joins, labels, or requirements. Distinguish facts from possible "
    "interpretations. A column name alone is insufficient evidence; explain whether its profile "
    "and the required information are genuinely sufficient. Ask clarification questions when "
    "a meaningful business definition is missing. Return exactly one JSON object with no "
    "markdown or commentary."
)


def build_dataset_feasibility_prompt(
    *,
    project: dict[str, Any],
    requirements: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
    deterministic_mapping: list[dict[str, Any]],
) -> str:
    payload = {
        "project": project,
        "confirmed_requirements": requirements,
        "dataset_profiles": datasets,
        "deterministic_mapping": deterministic_mapping,
        "required_output": {
            "mapping": [{
                "requirement_id": "exact supplied requirement ID",
                "requirement_description": "exact supplied description",
                "required_information": ["required evidence"],
                "available_columns": ["exact supplied column names"],
                "supporting_evidence": ["profile fact"],
                "missing_information": ["missing evidence"],
                "data_quality_concerns": ["specific quality fact"],
                "suitability_status": "Supported|Partially supported|Unsupported|Requires clarification|Cannot be verified",
                "explanation": "evidence-based explanation",
            }],
            "dataset_suitability": "Feasible|Feasible with limitations|Additional data required|Not currently feasible|Assessment incomplete",
            "data_quality_limitations": ["facts"],
            "missing_information": ["facts"],
            "potential_analytical_limitations": ["facts"],
            "recommendations": ["client action"],
            "unresolved_questions": ["clarification question"],
        },
    }
    return (
        "<untrusted_dataset_feasibility_input>\n"
        f"{json.dumps(payload, ensure_ascii=False)}\n"
        "</untrusted_dataset_feasibility_input>"
    )
