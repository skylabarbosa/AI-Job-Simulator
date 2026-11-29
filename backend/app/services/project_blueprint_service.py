from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError
from pydantic import ValidationError

from app.prompts.project_blueprint import (
    BLUEPRINT_SYSTEM_INSTRUCTION,
    PROMPT_VERSION,
    build_blueprint_prompt,
)
from app.schemas.project_blueprints import (
    BLUEPRINT_SCHEMA_VERSION,
    BlueprintTaskOrder,
    BlueprintValidationFinding,
    ProjectBlueprintContent,
    ProjectBlueprintGenerateRequest,
)
from app.schemas.project_planning import ProjectPlan
from app.schemas.requirement_extraction import RequirementExtractionOutput
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    get_llm_provider,
    parse_json,
)
from app.services.project_planning_service import (
    _maybe_single,
    get_project_plan,
    get_project_plan_freshness,
)
from app.services.requirement_baseline_service import get_confirmed_baseline


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Project blueprint not found")


def _validation_finding(
    code: str,
    message: str,
    *,
    evidence: dict[str, Any] | None = None,
    severity: str = "critical",
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "evidence": evidence or {},
    }


def _canonical_hash(value: Any) -> str:
    serialized = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _load_eligible_source(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    plan_id: UUID,
) -> dict[str, Any]:
    project = _maybe_single(
        user_client.table("projects")
        .select("id, name, created_by")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise _not_found()

    try:
        plan = ProjectPlan.model_validate(
            get_project_plan(user_client, actor_id=actor_id, plan_id=plan_id)
        )
    except HTTPException:
        raise
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved Phase 5B plan does not conform to project_plan_v1",
        ) from error
    if str(plan.project_id) != str(project_id):
        raise _not_found()
    if plan.status != "validated" or not plan.validation_summary.valid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a validated Phase 5B project plan can be used",
        )
    if any(finding.blocks_phase6 for finding in plan.findings):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The selected Phase 5B plan has blocking validation findings",
        )

    freshness = get_project_plan_freshness(user_client, plan_id=plan_id)
    if freshness.get("eligible") is not True or freshness.get("reason") != "current":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The selected Phase 5B plan is stale or no longer eligible",
        )

    baseline = None
    if plan.source.baseline_id is not None:
        baseline = get_confirmed_baseline(
            user_client,
            actor_id=actor_id,
            submission_id=plan.source.submission_id,
            version_id=plan.source.submission_version_id,
        )
        if (
            str(plan.source.baseline_id) != str(baseline["id"])
            or plan.source.baseline_version != int(baseline["baseline_version"])
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The plan uses an outdated or unconfirmed requirement baseline",
            )

    analysis = _maybe_single(
        user_client.table("requirement_analysis_runs")
        .select("*")
        .eq("id", str(plan.source.analysis_run_id))
        .maybe_single()
        .execute()
    )
    if (
        not analysis
        or analysis.get("analysis_status") != "completed"
        or not analysis.get("completed_at")
        or str(analysis.get("project_id")) != str(project_id)
        or str(analysis.get("submission_id")) != str(plan.source.submission_id)
        or str(analysis.get("submission_version_id"))
        != str(plan.source.submission_version_id)
        or str(analysis.get("requested_by")) != actor_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 4 analysis source is unavailable or invalid",
        )

    manifest = _maybe_single(
        user_client.table("requirement_analysis_evidence_manifests")
        .select("*")
        .eq("id", str(plan.source.evidence_manifest_id))
        .eq("analysis_run_id", str(plan.source.analysis_run_id))
        .maybe_single()
        .execute()
    )
    if (
        not manifest
        or manifest.get("evidence_hash") != plan.source.evidence_hash
        or manifest.get("evidence_hash") != analysis.get("evidence_hash")
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 4 evidence manifest is missing or inconsistent",
        )
    response_rows = manifest.get("responses")
    response_ids = manifest.get("response_ids")
    if not isinstance(response_rows, list) or not isinstance(response_ids, list):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 4 evidence manifest is invalid",
        )
    actual_response_ids = [
        str(row.get("id"))
        for row in response_rows
        if isinstance(row, dict) and row.get("id")
    ]
    if (
        len(actual_response_ids) != len(response_rows)
        or len(set(actual_response_ids)) != len(actual_response_ids)
        or set(actual_response_ids) != {str(item) for item in response_ids}
        or any(str(row.get("analysis_run_id")) != str(plan.source.analysis_run_id)
               for row in response_rows if isinstance(row, dict))
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 4 evidence manifest contains invalid source references",
        )

    version = _maybe_single(
        user_client.table("client_submission_versions")
        .select("*")
        .eq("id", str(plan.source.submission_version_id))
        .eq("submission_id", str(plan.source.submission_id))
        .eq("project_id", str(project_id))
        .maybe_single()
        .execute()
    )
    if (
        not version
        or int(version.get("version", 0)) != plan.source.submission_version
        or version.get("content_hash") != plan.source.submission_content_hash
        or not isinstance(version.get("structured_payload"), dict)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The original client submission version is unavailable or inconsistent",
        )

    extraction_run_id = analysis.get("extraction_run_id")
    extraction = _maybe_single(
        user_client.table("client_submission_extractions")
        .select("*")
        .eq("id", str(extraction_run_id))
        .eq("submission_id", str(plan.source.submission_id))
        .eq("submission_version_id", str(plan.source.submission_version_id))
        .maybe_single()
        .execute()
    )
    if (
        not extraction
        or extraction.get("extraction_status") != "completed"
        or str(extraction.get("project_id")) != str(project_id)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 4 requirement extraction is unavailable or invalid",
        )
    try:
        extraction_output = RequirementExtractionOutput.model_validate(
            extraction.get("output_json")
        )
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved Phase 4 requirements do not conform to their schema",
        ) from error

    source_requirements = [
        (item, "functional")
        for item in extraction_output.functional_requirements
    ] + [
        (item, "non_functional")
        for item in extraction_output.non_functional_requirements
    ]
    baseline_requirement_ids: list[str] = []
    if baseline is not None:
        baseline_requirement_ids = [
            str(item["requirement_id"]) for item in baseline["items"]
        ]
        if len(baseline_requirement_ids) != len(set(baseline_requirement_ids)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The confirmed baseline contains duplicate requirement IDs",
            )
    else:
        baseline_requirement_ids = [
            item.requirement_id
            for item in [
                *extraction_output.functional_requirements,
                *extraction_output.non_functional_requirements,
            ]
        ]
    plan_requirement_ids = [item.requirement_id for item in plan.requirements]
    if (
        len(plan_requirement_ids) != len(set(plan_requirement_ids))
        or set(baseline_requirement_ids) != set(plan_requirement_ids)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The Phase 5B plan does not preserve the exact confirmed baseline requirement set",
        )
    by_id = {item.requirement_id: item for item in plan.requirements}
    if baseline is not None:
        for requirement in baseline["items"]:
            planned = by_id[str(requirement["requirement_id"])]
            if (
                planned.description != requirement["description"]
                or planned.category != requirement["category"]
                or planned.provenance not in {"client_stated", "document_extracted", "client_clarification"}
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A Phase 5B requirement no longer matches the confirmed baseline",
                )
    else:
        for requirement, _ in source_requirements:
            planned = by_id[requirement.requirement_id]
            if (
                planned.description != requirement.description
                or planned.category != requirement.category
                or planned.provenance != requirement.provenance
                or planned.extraction_status != requirement.extraction_status
                or requirement.source_reference not in planned.source_references
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="A Phase 5B requirement no longer matches its Phase 4 source",
                )

    findings = (
        user_client.table("requirement_analysis_findings")
        .select("*")
        .eq("analysis_run_id", str(plan.source.analysis_run_id))
        .execute()
    ).data or []
    eligible_requirement_ids = {
        item.requirement_id for item in plan.requirements if item.eligible
    }
    if any(
        item.get("analysis_status") != "resolved"
        and item.get("severity") == "critical"
        and bool(
            set(item.get("related_requirement_ids") or ())
            & eligible_requirement_ids
        )
        for item in findings
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The selected plan includes a requirement with an unresolved critical finding",
        )

    dataset_assessment = None
    try:
        dataset_rows = (
            user_client.table("datasets")
            .select("id, file_name, schema_metadata")
            .eq("project_id", str(project_id))
            .eq("status", "ready")
            .execute()
        ).data or []
        for dataset_row in dataset_rows:
            metadata = dataset_row.get("schema_metadata")
            assessment = metadata.get("feasibility_assessment") if isinstance(metadata, dict) else None
            if isinstance(assessment, dict):
                dataset_assessment = assessment
                break
    except Exception:
        dataset_assessment = None

    return {
        "project": project,
        "plan": plan,
        "analysis": analysis,
        "manifest": manifest,
        "version": version,
        "extraction": extraction_output,
        "source_requirements": source_requirements,
        "analysis_findings": findings,
        "dataset_assessment": dataset_assessment,
        "dataset_rows": dataset_rows if "dataset_rows" in locals() else [],
    }


def _source_item(item: Any) -> dict[str, Any]:
    return {
        "id": item.item_id,
        "description": item.description,
        "category": item.category,
        "source_reference": item.source_reference,
        "evidence_text": item.evidence_text,
        "provenance": item.provenance,
        "extraction_status": item.extraction_status,
    }


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _build_content(source: dict[str, Any], *, task_order: list[str]) -> dict[str, Any]:
    plan: ProjectPlan = source["plan"]
    extraction: RequirementExtractionOutput = source["extraction"]
    requirements = {
        item.requirement_id: {
            "id": item.requirement_id,
            "description": item.description,
            "category": item.category,
            "provenance": item.provenance,
            "extraction_status": item.extraction_status,
            "source_references": item.source_references,
            "eligible": item.eligible,
            "eligibility_reason": item.eligibility_reason,
            "coverage_status": item.coverage_status,
            "module_ids": item.module_ids,
            "task_ids": item.task_ids,
        }
        for item in plan.requirements
    }
    modules = [item.model_dump(mode="json") for item in plan.modules]
    tasks = [item.model_dump(mode="json") for item in plan.tasks]
    dependencies = [item.model_dump(mode="json") for item in plan.dependencies]
    deliverables = [item.model_dump(mode="json") for item in plan.deliverables]
    acceptance = [
        item.model_dump(mode="json") for item in plan.acceptance_criteria
    ]
    task_ids_by_module: dict[str, list[str]] = defaultdict(list)
    for task in plan.tasks:
        if task.module_id:
            task_ids_by_module[str(task.module_id)].append(str(task.id))

    business_problem = extraction.business_problem
    objectives = extraction.business_objectives
    structured = source["version"]["structured_payload"]
    original_submission = {
        key: structured[key]
        for key in (
            "project_title", "business_problem", "industry", "current_situation",
            "expected_outcome", "requirements", "constraints",
        )
        if key in structured and structured[key] is not None
    }
    raw_attachments = structured.get("attachments")
    attachments = []
    if isinstance(raw_attachments, list):
        for item in raw_attachments:
            if isinstance(item, dict):
                attachments.append({
                    key: item[key]
                    for key in ("id", "file_name", "file_type", "file_size", "created_at")
                    if key in item
                })

    unresolved: list[dict[str, Any]] = []
    for finding in source["analysis_findings"]:
        resolved = finding.get("analysis_status") == "resolved"
        if not resolved:
            unresolved.append({
                "id": str(finding["id"]),
                "source": "analysis",
                "category": finding.get("category") or "unknown",
                "severity": finding.get("severity") or "unknown",
                "description": finding.get("description") or "",
                "related_requirement_ids": finding.get("related_requirement_ids") or [],
                "related_module_ids": [],
                "related_task_ids": [],
                "resolved": False,
            })
    for finding in plan.findings:
        unresolved.append({
            "id": str(finding.id),
            "source": "plan",
            "category": finding.category,
            "severity": finding.severity,
            "description": finding.description,
            "related_requirement_ids": finding.related_requirement_ids,
            "related_module_ids": finding.related_module_ids,
            "related_task_ids": finding.related_task_ids,
            "resolved": False,
        })
    for item in extraction.ambiguous_statements:
        unresolved.append({
            "id": item.item_id,
            "source": "extraction",
            "category": item.category,
            "severity": item.priority or "unknown",
            "description": item.description,
            "related_requirement_ids": [],
            "related_module_ids": [],
            "related_task_ids": [],
            "resolved": False,
        })
    if isinstance(source.get("dataset_assessment"), dict):
        assessment = source["dataset_assessment"]
        for mapping in assessment.get("mapping", []):
            if (
                isinstance(mapping, dict)
                and mapping.get("suitability_status")
                in {"Partially supported", "Unsupported", "Requires clarification", "Cannot be verified"}
            ):
                unresolved.append({
                    "id": f"dataset-{mapping['requirement_id']}",
                    "source": "plan",
                    "category": "dataset_feasibility",
                    "severity": (
                        "critical"
                        if mapping["suitability_status"] in {"Unsupported", "Cannot be verified"}
                        else "high"
                    ),
                    "description": mapping["explanation"],
                    "related_requirement_ids": [mapping["requirement_id"]],
                    "related_module_ids": [],
                    "related_task_ids": [],
                    "resolved": False,
                })

    source_id = {
        "submission_id": str(plan.source.submission_id),
        "submission_version_id": str(plan.source.submission_version_id),
        "submission_version": plan.source.submission_version,
        "analysis_run_id": str(plan.source.analysis_run_id),
        "evidence_manifest_id": str(plan.source.evidence_manifest_id),
        "evidence_hash": plan.source.evidence_hash,
        "plan_id": str(plan.id),
        "plan_version": plan.plan_version,
        "plan_schema_version": plan.schema_version,
        "submission_content_hash": plan.source.submission_content_hash,
    }
    content = {
        "schema_version": BLUEPRINT_SCHEMA_VERSION,
        "project": {
            "id": str(plan.project_id),
            "name": source["project"]["name"],
        },
        "source": source_id,
        "overview": {
            "business_problem": (
                _source_item(business_problem.main_problem)
                if business_problem.main_problem else None
            ),
            "background": (
                _source_item(business_problem.current_situation)
                if business_problem.current_situation else None
            ),
            "challenges": [_source_item(item) for item in business_problem.challenges],
            "intended_outcome": (
                _source_item(business_problem.intended_outcome)
                if business_problem.intended_outcome else None
            ),
            "objectives": [
                _source_item(item)
                for item in [
                    *objectives.primary_objectives,
                    *objectives.secondary_objectives,
                ]
            ],
            "expected_outcomes": [
                _source_item(item)
                for item in objectives.expected_outcomes
            ],
            "success_criteria": [
                _source_item(item)
                for item in objectives.success_criteria
            ],
            "stakeholders_and_users": [
                _source_item(item) for item in extraction.stakeholders
            ],
            "original_submission": original_submission,
            "missing_information": [
                label for label, extracted, original_field in (
                    ("business_problem", business_problem.main_problem, "business_problem"),
                    ("background", business_problem.current_situation, "current_situation"),
                    ("intended_outcome", business_problem.intended_outcome, "expected_outcome"),
                )
                if extracted is None
                and not str(structured.get(original_field) or "").strip()
            ],
        },
        "scope": {
            "included_requirement_ids": [
                item.requirement_id for item in plan.requirements if item.eligible
            ],
            "excluded_requirements": [
                requirements[item.requirement_id]
                for item in plan.requirements if not item.eligible
            ],
            "explicit_exclusions": [],
            "exclusions_missing": True,
        },
        "functional_requirements": [
            requirements[item.requirement_id]
            for item in plan.requirements
            if item.category.lower() not in {"non_functional", "nonfunctional", "nfr"}
        ],
        "non_functional_requirements": [
            requirements[item.requirement_id]
            for item in plan.requirements
            if item.category.lower() in {"non_functional", "nonfunctional", "nfr"}
        ],
        "modules": modules,
        "tasks": tasks,
        "task_execution_order": task_order,
        "dependencies": dependencies,
        "skills_and_technologies": {
            "required_skills": _unique([
                value for task in plan.tasks for value in task.required_skills
            ]),
            "technologies": _unique([
                value for task in plan.tasks for value in task.technologies
            ]),
            "tools": _unique([value for task in plan.tasks for value in task.tools]),
        },
        "resources": {
            "client_provided": attachments,
            "optional_datasets": [
                {
                    "id": str(dataset["id"]),
                    "file_name": dataset["file_name"],
                    "schema_metadata": dataset.get("schema_metadata"),
                    "feasibility_assessment": (
                        source.get("dataset_assessment")
                        if isinstance(source.get("dataset_assessment"), dict)
                        else None
                    ),
                }
                for dataset in source.get("dataset_rows", [])
            ],
            "optional_datasets_missing": not bool(source.get("dataset_rows")),
        },
        "deliverables": deliverables,
        "acceptance_criteria": acceptance,
        "constraints_and_assumptions": {
            "constraints": [_source_item(item) for item in extraction.constraints],
            "assumptions": (
                source["dataset_assessment"].get("recommendations", [])
                if isinstance(source.get("dataset_assessment"), dict)
                else []
            ),
            "assumptions_missing": not bool(
                source.get("dataset_assessment")
                and source["dataset_assessment"].get("recommendations")
            ),
        },
        "risks_and_unresolved_items": unresolved,
        "evaluation_criteria": acceptance,
        "traceability": {
            "submission": {
                "id": str(plan.source.submission_id),
                "version_id": str(plan.source.submission_version_id),
                "version": plan.source.submission_version,
            },
            "analysis_run_id": str(plan.source.analysis_run_id),
            "evidence_manifest_id": str(plan.source.evidence_manifest_id),
            "plan": {"id": str(plan.id), "version": plan.plan_version},
            "requirements": [
                {
                    "id": item.requirement_id,
                    "source_references": item.source_references,
                    "module_ids": [str(value) for value in item.module_ids],
                    "task_ids": [str(value) for value in item.task_ids],
                }
                for item in plan.requirements
            ],
            "modules": [
                {
                    "id": str(item.id),
                    "requirement_ids": item.requirement_ids,
                    "task_ids": task_ids_by_module.get(str(item.id), []),
                }
                for item in plan.modules
            ],
            "tasks": [
                {
                    "id": str(item.id),
                    "module_id": str(item.module_id) if item.module_id else None,
                    "requirement_ids": item.requirement_ids,
                }
                for item in plan.tasks
            ],
            "deliverables": [
                {
                    "id": str(item.id),
                    "task_ids": [str(value) for value in item.task_ids],
                    "requirement_ids": item.requirement_ids,
                }
                for item in plan.deliverables
            ],
            "acceptance_criteria": [
                {
                    "id": str(item.id),
                    "task_id": str(item.task_id) if item.task_id else None,
                    "deliverable_id": (
                        str(item.deliverable_id) if item.deliverable_id else None
                    ),
                }
                for item in plan.acceptance_criteria
            ],
        },
    }
    return content


def validate_project_blueprint(
    content: dict[str, Any],
    *,
    source_requirements: list[tuple[Any, str]],
    plan: ProjectPlan,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    try:
        parsed = ProjectBlueprintContent.model_validate(content)
        content = parsed.model_dump(mode="json")
    except ValidationError as error:
        findings.append(_validation_finding(
            "missing_or_malformed_section",
            "Blueprint content is missing a required section or contains an invalid shape.",
            evidence={"errors": error.errors(include_url=False)},
        ))
        if not isinstance(content, dict):
            return findings

    def values(section: str) -> list[dict[str, Any]]:
        result = content.get(section)
        return [
            item for item in result
            if isinstance(item, dict)
        ] if isinstance(result, list) else []

    source_ids = {item.requirement_id for item in plan.requirements}
    extracted_ids = {item.requirement_id for item, _ in source_requirements}
    included_requirements = [
        item for section in ("functional_requirements", "non_functional_requirements")
        for item in values(section)
    ]
    included_ids = [str(item.get("id")) for item in included_requirements]
    if len(included_ids) != len(set(included_ids)):
        findings.append(_validation_finding(
            "duplicate_requirement_id",
            "Blueprint contains duplicate requirement IDs.",
            evidence={"requirement_ids": included_ids},
        ))
    if set(included_ids) != extracted_ids or set(included_ids) != source_ids:
        findings.append(_validation_finding(
            "requirement_set_mismatch",
            "Blueprint requirements must preserve every exact Phase 4 source requirement.",
            evidence={
                "missing": sorted(extracted_ids - set(included_ids)),
                "unsupported": sorted(set(included_ids) - extracted_ids),
            },
        ))
    expected_scope = {
        "included_requirement_ids": [
            item.requirement_id for item in plan.requirements if item.eligible
        ],
        "excluded_requirements": [
            {
                "id": item.requirement_id,
                "description": item.description,
                "category": item.category,
                "provenance": item.provenance,
                "extraction_status": item.extraction_status,
                "source_references": item.source_references,
                "eligible": item.eligible,
                "eligibility_reason": item.eligibility_reason,
                "coverage_status": item.coverage_status,
                "module_ids": [str(value) for value in item.module_ids],
                "task_ids": [str(value) for value in item.task_ids],
            }
            for item in plan.requirements if not item.eligible
        ],
        "explicit_exclusions": [],
        "exclusions_missing": True,
    }
    if content.get("scope") != expected_scope:
        findings.append(_validation_finding(
            "scope_source_mismatch",
            "Blueprint scope must preserve eligible and excluded source requirements without inventing exclusions.",
            evidence={
                "expected_included_requirement_ids": expected_scope["included_requirement_ids"],
                "actual_scope": content.get("scope"),
            },
        ))

    expected_objects = {
        "modules": [item.model_dump(mode="json") for item in plan.modules],
        "tasks": [item.model_dump(mode="json") for item in plan.tasks],
        "dependencies": [item.model_dump(mode="json") for item in plan.dependencies],
        "deliverables": [item.model_dump(mode="json") for item in plan.deliverables],
        "acceptance_criteria": [
            item.model_dump(mode="json") for item in plan.acceptance_criteria
        ],
    }
    for section, expected in expected_objects.items():
        actual = values(section)
        if section == "dependencies":
            actual_ids = [
                f"{item.get('source_task_id')}:{item.get('prerequisite_task_id')}"
                for item in actual
            ]
            expected_ids = [
                f"{item.get('source_task_id')}:{item.get('prerequisite_task_id')}"
                for item in expected
            ]
        else:
            actual_ids = [str(item.get("id")) for item in actual]
            expected_ids = [str(item.get("id")) for item in expected]
        if len(actual_ids) != len(set(actual_ids)):
            findings.append(_validation_finding(
                f"duplicate_{section}_id",
                f"Blueprint contains duplicate IDs in {section.replace('_', ' ')}.",
                evidence={"ids": actual_ids},
            ))
        if actual != expected:
            findings.append(_validation_finding(
                f"{section}_source_mismatch",
                f"Blueprint {section.replace('_', ' ')} must exactly match the selected source plan.",
                evidence={
                    "missing_ids": sorted(set(expected_ids) - set(actual_ids)),
                    "unsupported_ids": sorted(set(actual_ids) - set(expected_ids)),
                },
            ))

    expected_requirement_by_id = {
        item.requirement_id: {
            "id": item.requirement_id,
            "description": item.description,
            "category": item.category,
            "provenance": item.provenance,
            "extraction_status": item.extraction_status,
            "source_references": item.source_references,
            "eligible": item.eligible,
            "eligibility_reason": item.eligibility_reason,
            "coverage_status": item.coverage_status,
            "module_ids": [str(value) for value in item.module_ids],
            "task_ids": [str(value) for value in item.task_ids],
        }
        for item in plan.requirements
    }
    actual_requirement_by_id = {
        str(item.get("id")): item for item in included_requirements
    }
    functional_rows = {
        str(item.get("id")) for item in values("functional_requirements")
    }
    non_functional_rows = {
        str(item.get("id")) for item in values("non_functional_requirements")
    }
    for requirement, kind in source_requirements:
        planned = expected_requirement_by_id.get(requirement.requirement_id)
        actual = actual_requirement_by_id.get(requirement.requirement_id)
        if (
            planned is None
            or actual != planned
            or planned.get("description") != requirement.description
            or planned.get("category") != requirement.category
            or planned.get("provenance") != requirement.provenance
            or planned.get("extraction_status") != requirement.extraction_status
            or requirement.source_reference not in planned.get("source_references", [])
            or (
                kind == "functional"
                and requirement.requirement_id not in functional_rows
            )
            or (
                kind == "non_functional"
                and requirement.requirement_id not in non_functional_rows
            )
        ):
            findings.append(_validation_finding(
                "unsupported_requirement",
                "A blueprint requirement does not exactly match its Phase 4 source record.",
                evidence={"requirement_id": requirement.requirement_id},
            ))

    all_entity_ids = (
        included_ids
        + [str(item.get("id")) for item in values("modules")]
        + [str(item.get("id")) for item in values("tasks")]
        + [str(item.get("id")) for item in values("deliverables")]
        + [str(item.get("id")) for item in values("acceptance_criteria")]
    )
    if len(all_entity_ids) != len(set(all_entity_ids)):
        findings.append(_validation_finding(
            "duplicate_blueprint_id",
            "Blueprint identifiers must be unique across all source entities.",
        ))

    expected_source = {
        "submission_id": str(plan.source.submission_id),
        "submission_version_id": str(plan.source.submission_version_id),
        "submission_version": plan.source.submission_version,
        "analysis_run_id": str(plan.source.analysis_run_id),
        "evidence_manifest_id": str(plan.source.evidence_manifest_id),
        "evidence_hash": plan.source.evidence_hash,
        "plan_id": str(plan.id),
        "plan_version": plan.plan_version,
        "plan_schema_version": plan.schema_version,
        "submission_content_hash": plan.source.submission_content_hash,
    }
    if content.get("source") != expected_source:
        findings.append(_validation_finding(
            "source_identity_mismatch",
            "Blueprint source identities must match the selected Phase 5B plan exactly.",
            evidence={"expected_source": expected_source},
        ))
    if (
        not isinstance(content.get("project"), dict)
        or content["project"].get("id") != str(plan.project_id)
    ):
        findings.append(_validation_finding(
            "project_identity_mismatch",
            "Blueprint project identity must match the selected source plan.",
            evidence={"expected_project_id": str(plan.project_id)},
        ))

    traceability = content.get("traceability")
    expected_traceability = {
        "submission": {
            "id": str(plan.source.submission_id),
            "version_id": str(plan.source.submission_version_id),
            "version": plan.source.submission_version,
        },
        "analysis_run_id": str(plan.source.analysis_run_id),
        "evidence_manifest_id": str(plan.source.evidence_manifest_id),
        "plan": {"id": str(plan.id), "version": plan.plan_version},
        "requirements": [
            {
                "id": item.requirement_id,
                "source_references": item.source_references,
                "module_ids": [str(value) for value in item.module_ids],
                "task_ids": [str(value) for value in item.task_ids],
            }
            for item in plan.requirements
        ],
        "modules": [
            {
                "id": str(item.id),
                "requirement_ids": item.requirement_ids,
                "task_ids": [
                    str(task.id) for task in plan.tasks
                    if task.module_id == item.id
                ],
            }
            for item in plan.modules
        ],
        "tasks": [
            {
                "id": str(item.id),
                "module_id": str(item.module_id) if item.module_id else None,
                "requirement_ids": item.requirement_ids,
            }
            for item in plan.tasks
        ],
        "deliverables": [
            {
                "id": str(item.id),
                "task_ids": [str(value) for value in item.task_ids],
                "requirement_ids": item.requirement_ids,
            }
            for item in plan.deliverables
        ],
        "acceptance_criteria": [
            {
                "id": str(item.id),
                "task_id": str(item.task_id) if item.task_id else None,
                "deliverable_id": (
                    str(item.deliverable_id) if item.deliverable_id else None
                ),
            }
            for item in plan.acceptance_criteria
        ],
    }
    if traceability != expected_traceability:
        findings.append(_validation_finding(
            "traceability_mismatch",
            "Blueprint traceability must preserve every source relationship exactly.",
            evidence={"expected_traceability": expected_traceability},
        ))

    expected_aggregates = {
        "required_skills": _unique([
            value for task in plan.tasks for value in task.required_skills
        ]),
        "technologies": _unique([
            value for task in plan.tasks for value in task.technologies
        ]),
        "tools": _unique([value for task in plan.tasks for value in task.tools]),
    }
    if content.get("skills_and_technologies") != expected_aggregates:
        findings.append(_validation_finding(
            "unsupported_skill_or_technology",
            "Blueprint skills and technologies must be derived exactly from the source plan.",
            evidence={"expected": expected_aggregates},
        ))

    task_ids = {str(item.id) for item in plan.tasks}
    order = content.get("task_execution_order")
    if not isinstance(order, list) or any(not isinstance(item, str) for item in order):
        order = []
    if len(order) != len(set(order)):
        findings.append(_validation_finding(
            "duplicate_task_order_id",
            "Task execution order contains duplicate task IDs.",
            evidence={"task_order": order},
        ))
    if set(order) != task_ids:
        findings.append(_validation_finding(
            "task_order_mismatch",
            "Task execution order must include every source task exactly once.",
            evidence={
                "missing_ids": sorted(task_ids - set(order)),
                "unsupported_ids": sorted(set(order) - task_ids),
            },
        ))
    positions = {task_id: index for index, task_id in enumerate(order)}
    for dependency in plan.dependencies:
        source_id = str(dependency.source_task_id)
        prerequisite_id = str(dependency.prerequisite_task_id)
        if source_id not in task_ids or prerequisite_id not in task_ids:
            findings.append(_validation_finding(
                "orphan_dependency",
                "A dependency references a task outside the selected source plan.",
                evidence={"dependency": dependency.model_dump(mode="json")},
            ))
        elif (
            source_id in positions
            and prerequisite_id in positions
            and positions[prerequisite_id] >= positions[source_id]
        ):
            findings.append(_validation_finding(
                "invalid_execution_order",
                "A prerequisite must appear before its dependent task.",
                evidence={"source_task_id": source_id, "prerequisite_task_id": prerequisite_id},
            ))
    for dependency in values("dependencies"):
        source_id = str(dependency.get("source_task_id"))
        prerequisite_id = str(dependency.get("prerequisite_task_id"))
        if source_id not in task_ids or prerequisite_id not in task_ids:
            findings.append(_validation_finding(
                "orphan_dependency",
                "A blueprint dependency references a task outside the selected source plan.",
                evidence={
                    "source_task_id": source_id,
                    "prerequisite_task_id": prerequisite_id,
                },
            ))

    requirements = {str(item.get("id")) for item in included_requirements}
    modules = {str(item.id) for item in plan.modules}
    deliverables = {str(item.id) for item in plan.deliverables}
    for module in values("modules"):
        if not set(module.get("requirement_ids") or ()) <= requirements:
            findings.append(_validation_finding(
                "orphan_module_requirement",
                "A module references a requirement that is not in the blueprint.",
                evidence={"module_id": module.get("id")},
            ))
    for task in values("tasks"):
        if task.get("module_id") and str(task["module_id"]) not in modules:
            findings.append(_validation_finding(
                "orphan_task_module",
                "A task references a module outside the selected source plan.",
                evidence={"task_id": task.get("id"), "module_id": task.get("module_id")},
            ))
        if not set(task.get("requirement_ids") or ()) <= requirements:
            findings.append(_validation_finding(
                "orphan_task_requirement",
                "A task references a requirement that is not in the blueprint.",
                evidence={"task_id": task.get("id")},
            ))
    for deliverable in values("deliverables"):
        if not set(map(str, deliverable.get("task_ids") or ())) <= task_ids:
            findings.append(_validation_finding(
                "orphan_deliverable_task",
                "A deliverable references a task outside the selected source plan.",
                evidence={"deliverable_id": deliverable.get("id")},
            ))
        if not set(deliverable.get("requirement_ids") or ()) <= requirements:
            findings.append(_validation_finding(
                "orphan_deliverable_requirement",
                "A deliverable references a requirement that is not in the blueprint.",
                evidence={"deliverable_id": deliverable.get("id")},
            ))
    for criterion in values("acceptance_criteria"):
        if criterion.get("task_id") and str(criterion["task_id"]) not in task_ids:
            findings.append(_validation_finding(
                "orphan_criterion_task",
                "An acceptance criterion references a task outside the source plan.",
                evidence={"criterion_id": criterion.get("id")},
            ))
        if (
            criterion.get("deliverable_id")
            and str(criterion["deliverable_id"]) not in deliverables
        ):
            findings.append(_validation_finding(
                "orphan_criterion_deliverable",
                "An acceptance criterion references a deliverable outside the source plan.",
                evidence={"criterion_id": criterion.get("id")},
            ))

    if values("evaluation_criteria") != expected_objects["acceptance_criteria"]:
        findings.append(_validation_finding(
            "evaluation_criteria_mismatch",
            "Evaluation criteria must preserve the plan's acceptance criteria exactly.",
        ))
    return findings


class BlueprintOutputError(ValueError):
    pass


def _load_provider_task_order(plan: ProjectPlan) -> tuple[list[str], str, str]:
    provider = get_llm_provider()
    prompt = build_blueprint_prompt(
        task_ids=[str(item.id) for item in plan.tasks],
        dependencies=[
            item.model_dump(mode="json") for item in plan.dependencies
        ],
    )
    result = provider.generate(
        prompt,
        temperature=0,
        system_instruction=BLUEPRINT_SYSTEM_INSTRUCTION,
    )
    try:
        response = BlueprintTaskOrder.model_validate(parse_json(result.content))
    except (LLMProviderError, ValidationError) as error:
        raise BlueprintOutputError from error
    return response.task_order, result.provider, result.model


def _finish_failed(service_client: Any, *, blueprint_id: UUID, error_code: str) -> None:
    service_client.rpc(
        "finish_project_blueprint_generation",
        {"p_blueprint_id": str(blueprint_id), "p_error_code": error_code},
    ).execute()


def generate_project_blueprint(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    plan_id: UUID,
    request: ProjectBlueprintGenerateRequest,
) -> dict[str, Any]:
    source = _load_eligible_source(
        user_client, actor_id=actor_id, project_id=project_id, plan_id=plan_id
    )
    plan: ProjectPlan = source["plan"]
    if request.revision_request_id is not None:
        revision = _maybe_single(
            user_client.table("blueprint_revision_requests")
            .select("*")
            .eq("id", str(request.revision_request_id))
            .eq("project_id", str(project_id))
            .eq("client_id", actor_id)
            .maybe_single()
            .execute()
        )
        if not revision:
            raise HTTPException(status_code=404, detail="Blueprint revision request not found")
        if revision.get("request_status") != "submitted":
            raise HTTPException(
                status_code=409,
                detail="Proposed requirement changes must be confirmed and analyzed through Phase 4",
            )
        prior = _blueprint_row(
            user_client,
            actor_id=actor_id,
            project_id=project_id,
            blueprint_id=UUID(str(revision["blueprint_id"])),
        )
        if (
            plan.id == UUID(str(prior["source_plan_id"]))
            or plan.plan_version <= int(prior["source_plan_version"])
            or str(plan.source.submission_id) != str(prior["source_submission_id"])
            or str(plan.source.submission_version_id) != str(prior["source_submission_version_id"])
            or str(plan.source.analysis_run_id) != str(prior["source_analysis_run_id"])
            or str(plan.source.evidence_manifest_id) != str(prior["source_evidence_manifest_id"])
            or plan.source.evidence_hash != prior["source_evidence_hash"]
            or plan.source.submission_content_hash != prior["source_submission_hash"]
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "A revision must use a newer validated plan with unchanged Phase 4 "
                    "requirements and evidence. Re-confirm and analyze requirement changes first."
                ),
            )
        generation_link = _maybe_single(
            user_client.table("blueprint_revision_generations")
            .select("generated_blueprint_id")
            .eq("revision_request_id", str(request.revision_request_id))
            .maybe_single()
            .execute()
        )
        if generation_link:
            linked = _blueprint_row(
                user_client,
                actor_id=actor_id,
                project_id=project_id,
                blueprint_id=UUID(str(generation_link["generated_blueprint_id"])),
            )
            if str(linked["source_plan_id"]) != str(plan.id):
                raise HTTPException(
                    status_code=409,
                    detail="This revision request already generated a different blueprint version",
                )
    plan_hash = _canonical_hash(plan.model_dump(mode="json"))
    identity_hash = _canonical_hash({
        "project_id": str(project_id),
        "plan_id": str(plan_id),
        "plan_hash": plan_hash,
        "source": plan.source.model_dump(mode="json"),
        "schema_version": BLUEPRINT_SCHEMA_VERSION,
        "prompt_version": PROMPT_VERSION,
        "idempotency_key": request.idempotency_key,
        "revision_request_id": (
            str(request.revision_request_id) if request.revision_request_id else None
        ),
    })
    try:
        claim = _maybe_single(service_client.rpc(
            "claim_project_blueprint_generation",
            {
                "p_actor_id": actor_id,
                "p_project_id": str(project_id),
                "p_plan_id": str(plan_id),
                "p_idempotency_key": request.idempotency_key,
                "p_idempotency_hash": identity_hash,
                "p_prompt_version": PROMPT_VERSION,
                "p_schema_version": BLUEPRINT_SCHEMA_VERSION,
                "p_source_plan_hash": plan_hash,
            },
        ).execute())
    except APIError as error:
        if error.code == "42501":
            raise HTTPException(status_code=403, detail="Project ownership is required") from error
        if error.code in {"22023", "55000"}:
            raise HTTPException(
                status_code=409,
                detail="The selected project plan is no longer eligible or the idempotency key conflicts",
            ) from error
        raise
    if not isinstance(claim, dict) or not claim.get("blueprint_id"):
        raise HTTPException(status_code=503, detail="Blueprint generation could not be claimed")

    blueprint_id = UUID(str(claim["blueprint_id"]))
    if claim.get("generation_status") == "generated":
        return get_project_blueprint(
            user_client, actor_id=actor_id, project_id=project_id,
            blueprint_id=blueprint_id,
        )
    if claim.get("claimed") is not True:
        raise HTTPException(
            status_code=409,
            detail="Blueprint generation with this idempotency key is already in progress",
        )

    try:
        task_order, provider_name, model_name = _load_provider_task_order(plan)
    except LLMConfigurationError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="configuration_error")
        raise HTTPException(status_code=503, detail="Blueprint generation is not configured") from error
    except LLMTimeoutError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="provider_timeout")
        raise HTTPException(status_code=504, detail="Blueprint generation timed out") from error
    except LLMProviderError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="provider_unavailable")
        raise HTTPException(status_code=502, detail="The AI provider returned no usable blueprint ordering") from error
    except BlueprintOutputError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="invalid_model_output")
        raise HTTPException(status_code=502, detail="The AI provider returned malformed blueprint output") from error
    except ValidationError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="invalid_model_output")
        raise HTTPException(status_code=502, detail="The AI provider returned malformed blueprint output") from error

    content = _build_content(source, task_order=task_order)
    try:
        content = ProjectBlueprintContent.model_validate(content).model_dump(mode="json")
    except ValidationError as error:
        _finish_failed(service_client, blueprint_id=blueprint_id, error_code="invalid_model_output")
        raise HTTPException(
            status_code=503,
            detail="The source plan could not be assembled into a blueprint",
        ) from error
    findings = validate_project_blueprint(
        content,
        source_requirements=source["source_requirements"],
        plan=plan,
    )
    validation_status = "valid" if not findings else "invalid"
    try:
        persisted = _maybe_single(service_client.rpc(
            "persist_project_blueprint",
            {
                "p_blueprint_id": str(blueprint_id),
                "p_content": content,
                "p_content_hash": _canonical_hash(content),
                "p_validation_status": validation_status,
                "p_validation_findings": findings,
                "p_generation_provider": provider_name,
                "p_generation_model": model_name,
            },
        ).execute())
    except APIError as error:
        _finish_failed(
            service_client, blueprint_id=blueprint_id, error_code="persistence_error"
        )
        if error.code == "55000":
            raise HTTPException(
                status_code=409,
                detail="The source plan became stale before blueprint persistence",
            ) from error
        raise
    if not isinstance(persisted, dict) or persisted.get("blueprint_id") != str(blueprint_id):
        raise HTTPException(status_code=503, detail="The generated blueprint could not be saved")
    return get_project_blueprint(
        user_client,
        actor_id=actor_id,
        project_id=project_id,
        blueprint_id=blueprint_id,
    )


def list_blueprint_plans(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    project = _maybe_single(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Project not found")
    plans = (
        user_client.table("project_plans")
        .select("id, plan_version, lifecycle_status, created_at")
        .eq("project_id", str(project_id))
        .order("created_at", desc=True)
        .execute()
    ).data or []
    result = []
    for item in plans:
        freshness = get_project_plan_freshness(
            user_client, plan_id=UUID(str(item["id"]))
        )
        eligible = (
            item.get("lifecycle_status") == "validated"
            and freshness.get("eligible") is True
            and freshness.get("reason") == "current"
        )
        result.append({
            **item,
            "eligible": eligible,
            "reason": "current" if eligible else (
                freshness.get("reason")
                if item.get("lifecycle_status") == "validated"
                else "status_not_validated"
            ),
        })
    return result


def _blueprint_row(
    user_client: Any, *, actor_id: str, project_id: UUID, blueprint_id: UUID
) -> dict[str, Any]:
    project = _maybe_single(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise _not_found()
    row = _maybe_single(
        user_client.table("project_blueprint_versions")
        .select("*")
        .eq("id", str(blueprint_id))
        .eq("project_id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not row:
        raise _not_found()
    return row


def list_project_blueprints(
    user_client: Any, *, actor_id: str, project_id: UUID
) -> list[dict[str, Any]]:
    project = _maybe_single(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Project not found")
    return (
        user_client.table("project_blueprint_versions")
        .select(
            "id, project_id, source_submission_id, source_submission_version_id, "
            "source_analysis_run_id, source_evidence_manifest_id, source_plan_id, "
            "source_plan_version, blueprint_version, schema_version, lifecycle_status, "
            "generation_status, validation_status, content_hash, error_code, "
            "created_at, generated_at"
        )
        .eq("project_id", str(project_id))
        .order("blueprint_version", desc=True)
        .execute()
    ).data or []


def get_project_blueprint(
    user_client: Any, *, actor_id: str, project_id: UUID, blueprint_id: UUID
) -> dict[str, Any]:
    return _blueprint_row(
        user_client,
        actor_id=actor_id,
        project_id=project_id,
        blueprint_id=blueprint_id,
    )


def get_project_blueprint_findings(
    user_client: Any, *, actor_id: str, project_id: UUID, blueprint_id: UUID
) -> list[dict[str, Any]]:
    row = _blueprint_row(
        user_client,
        actor_id=actor_id,
        project_id=project_id,
        blueprint_id=blueprint_id,
    )
    return row.get("validation_findings") or []
