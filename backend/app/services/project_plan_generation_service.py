from __future__ import annotations

import hashlib
import json
import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError
from pydantic import ValidationError

from app.prompts.project_planning import (
    PLANNING_SYSTEM_INSTRUCTION,
    PROMPT_VERSION,
    build_project_planning_prompt,
)
from app.schemas.project_planning import (
    PLANNER_SCHEMA_VERSION,
    ProjectPlanCreateRequest,
    ProjectPlanGenerationRequest,
    ProjectPlanGenerationRun,
)
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    get_llm_provider,
    parse_json,
)
from app.services.project_planning_service import (
    _maybe_single,
    _confirmed_baseline_requirements,
    _owned_context,
    _requirement_eligibility,
    _source_requirements,
    _unresolved_critical_requirement_ids,
    create_project_plan,
    get_project_plan,
)


def _generation_identity_hash(
    *,
    request: ProjectPlanGenerationRequest,
    analysis_run_id: UUID,
    extraction_run_id: UUID,
    evidence_manifest_id: UUID,
    evidence_hash: str,
    submission_id: UUID,
    version_id: UUID,
    submission_hash: str,
    submission_version: int,
    baseline_id: UUID | None = None,
    baseline_version: int | None = None,
) -> str:
    identity = {
        "idempotency_key": request.idempotency_key,
        "analysis_run_id": str(analysis_run_id),
        "extraction_run_id": str(extraction_run_id),
        "evidence_manifest_id": str(evidence_manifest_id),
        "evidence_hash": evidence_hash,
        "submission_id": str(submission_id),
        "submission_version_id": str(version_id),
        "submission_hash": submission_hash,
        "submission_version": submission_version,
        "baseline_id": str(baseline_id) if baseline_id else None,
        "baseline_version": baseline_version,
        "prompt_version": PROMPT_VERSION,
        "planner_schema_version": PLANNER_SCHEMA_VERSION,
    }
    return hashlib.sha256(
        json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def _request_schema() -> dict[str, Any]:
    schema = ProjectPlanCreateRequest.model_json_schema(mode="validation")
    schema.get("properties", {}).pop("idempotency_key", None)
    if "required" in schema:
        schema["required"] = [
            item for item in schema["required"] if item != "idempotency_key"
        ]
    return schema


def _parse_generated_plan(
    content: str,
    *,
    idempotency_key: str,
) -> ProjectPlanCreateRequest:
    parsed = parse_json(content)
    parsed.pop("idempotency_key", None)
    parsed.pop("plan_version", None)
    parsed["idempotency_key"] = idempotency_key
    parsed["plan_version"] = 1
    tasks = parsed.get("tasks", [])
    if isinstance(tasks, list):
        for task in tasks:
            if isinstance(task, dict) and task.get("initial_status") == "not_started":
                task["initial_status"] = "planned"
    payload = ProjectPlanCreateRequest.model_validate(parsed)
    for task in payload.tasks:
        task.initial_status = "planned"
    return payload


def _generate_structured_plan(
    *,
    prompt: str,
    idempotency_key: str,
) -> ProjectPlanCreateRequest:
    provider = get_llm_provider()

    def generate(prompt_text: str) -> str:
        last_error: LLMProviderError | None = None
        for attempt in range(2):
            try:
                return provider.generate(
                    prompt_text,
                    temperature=0.2,
                    system_instruction=PLANNING_SYSTEM_INSTRUCTION,
                ).content
            except LLMProviderError as error:
                last_error = error
                if attempt == 0:
                    time.sleep(0.25)
        assert last_error is not None
        raise last_error

    content = generate(prompt)
    try:
        return _parse_generated_plan(content, idempotency_key=idempotency_key)
    except (LLMProviderError, ValidationError) as first_error:
        correction_prompt = (
            f"{prompt}\n\n<correction_request>\n"
            "The previous response was not valid for the required structured schema. "
            "Return a corrected complete JSON plan only. Do not invent requirement IDs. "
            f"Schema validation issue: {type(first_error).__name__}\n"
            f"Previous response: {content}\n"
            "</correction_request>"
        )
        corrected_content = generate(correction_prompt)
        try:
            return _parse_generated_plan(
                corrected_content,
                idempotency_key=idempotency_key,
            )
        except (LLMProviderError, ValidationError) as error:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="The AI planner returned invalid structured output",
            ) from error


def _mark_generation_failed(
    service_client: Any,
    *,
    run_id: UUID,
    error_code: str,
) -> None:
    service_client.rpc(
        "finish_project_plan_generation",
        {
            "p_run_id": str(run_id),
            "p_status": "failed",
            "p_plan_id": None,
            "p_error_code": error_code,
        },
    ).execute()


def generate_project_plan(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
    request: ProjectPlanGenerationRequest,
) -> dict[str, Any]:
    extraction, _, manifest, version, project = _owned_context(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
        analysis_run_id=analysis_run_id,
    )
    latest = (
        user_client.table("requirement_analysis_runs")
        .select("id")
        .eq("project_id", str(project["id"]))
        .eq("analysis_status", "completed")
        .order("completed_at", desc=True)
        .order("created_at", desc=True)
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    latest_rows = latest.data or []
    if not latest_rows or str(latest_rows[0]["id"]) != str(analysis_run_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The selected Phase 4 analysis has been superseded",
        )

    findings_result = (
        user_client.table("requirement_analysis_findings")
        .select("*")
        .eq("analysis_run_id", str(analysis_run_id))
        .execute()
    )
    analysis_findings = findings_result.data or []
    unresolved_critical = _unresolved_critical_requirement_ids(analysis_findings)
    baseline, all_requirements = _confirmed_baseline_requirements(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction=extraction,
    )
    eligible_requirements = []
    excluded_requirements = []
    feasibility_by_requirement: dict[str, dict[str, Any]] = {}
    try:
        dataset_rows = (
            user_client.table("datasets")
            .select("schema_metadata")
            .eq("project_id", str(project["id"]))
            .eq("status", "ready")
            .execute()
        ).data or []
        for dataset_row in dataset_rows:
            metadata = dataset_row.get("schema_metadata")
            assessment = metadata.get("feasibility_assessment") if isinstance(metadata, dict) else None
            if not isinstance(assessment, dict):
                continue
            for mapping in assessment.get("mapping", []) if isinstance(assessment.get("mapping"), list) else []:
                if isinstance(mapping, dict) and mapping.get("requirement_id"):
                    feasibility_by_requirement[str(mapping["requirement_id"])] = mapping
    except Exception:
        feasibility_by_requirement = {}
    for item in all_requirements:
        requirement_id = str(item.get("requirement_id") or "")
        if not requirement_id:
            continue
        eligible, reason = _requirement_eligibility(item)
        if requirement_id in unresolved_critical:
            eligible, reason = False, "unresolved_critical_finding"
        dataset_finding = feasibility_by_requirement.get(requirement_id)
        if dataset_finding and dataset_finding.get("suitability_status") in {
            "Unsupported", "Cannot be verified",
        }:
            eligible, reason = False, (
                f"dataset_{str(dataset_finding['suitability_status']).lower().replace(' ', '_')}"
            )
        record = {
            "requirement_id": requirement_id,
            "description": item.get("description", ""),
            "category": item.get("category", ""),
            "provenance": item.get("provenance"),
            "extraction_status": item.get("extraction_status"),
            "source_reference": item.get("source_reference"),
            "evidence_text": item.get("evidence_text") if eligible else None,
            "eligibility_reason": reason,
        }
        (eligible_requirements if eligible else excluded_requirements).append(record)

    source_identity = {
        "analysis_run_id": str(analysis_run_id),
        "extraction_run_id": str(extraction_run_id),
        "evidence_manifest_id": str(manifest["id"]),
        "evidence_hash": str(manifest["evidence_hash"]),
        "submission_id": str(submission_id),
        "submission_version_id": str(version_id),
        "submission_version": int(version["version"]),
        "submission_content_hash": str(version["content_hash"]),
        "baseline_id": str(baseline["id"]) if baseline.get("id") else None,
        "baseline_version": int(baseline["baseline_version"]) if baseline.get("baseline_version") else None,
    }
    structured_submission = version.get("structured_payload")
    if not isinstance(structured_submission, dict):
        structured_submission = {}
    submission_context = {
        key: structured_submission.get(key)
        for key in (
            "project_title", "business_problem", "industry", "current_situation",
            "expected_outcome", "requirements", "constraints",
        )
        if structured_submission.get(key) is not None
    }
    submission_context["domain_key"] = version.get("domain_key")
    prompt = build_project_planning_prompt(
        source=source_identity,
        eligible_requirements=eligible_requirements,
        excluded_requirements=excluded_requirements,
        analysis_findings=analysis_findings,
        evidence_manifest=manifest,
        original_submission=submission_context,
    )
    prompt += (
        "\n\n<required_json_schema>\n"
        f"{json.dumps(_request_schema(), ensure_ascii=False)}\n"
        "</required_json_schema>"
    )

    identity_hash = _generation_identity_hash(
        request=request,
        analysis_run_id=analysis_run_id,
        extraction_run_id=extraction_run_id,
        evidence_manifest_id=UUID(str(manifest["id"])),
        evidence_hash=str(manifest["evidence_hash"]),
        submission_id=submission_id,
        version_id=version_id,
        submission_hash=str(version["content_hash"]),
        submission_version=int(version["version"]),
        baseline_id=UUID(str(baseline["id"])) if baseline.get("id") else None,
        baseline_version=int(baseline["baseline_version"]) if baseline.get("baseline_version") else None,
    )
    try:
        claim_response = service_client.rpc(
            "claim_project_plan_generation",
            {
                "p_actor_id": actor_id,
                "p_analysis_run_id": str(analysis_run_id),
                "p_extraction_run_id": str(extraction_run_id),
                "p_idempotency_key": request.idempotency_key,
                "p_idempotency_hash": identity_hash,
                "p_prompt_version": PROMPT_VERSION,
                "p_planner_schema_version": PLANNER_SCHEMA_VERSION,
            },
        ).execute()
    except APIError as error:
        if error.code == "55000":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The selected Phase 4 analysis is no longer eligible for planning",
            ) from error
        if error.code == "22023":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The idempotency key was used for a different plan",
            ) from error
        raise
    claim = _maybe_single(claim_response)
    if not isinstance(claim, dict) or not claim.get("run_id"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Project plan generation could not be claimed",
        )
    run_id = UUID(str(claim["run_id"]))
    if claim.get("status") == "completed" and claim.get("plan_id"):
        return get_project_plan(
            user_client,
            actor_id=actor_id,
            plan_id=UUID(str(claim["plan_id"])),
        )
    if claim.get("status") != "processing" or claim.get("claimed") is not True:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project plan generation is already in progress",
        )

    try:
        plan_payload = _generate_structured_plan(
            prompt=prompt,
            idempotency_key=request.idempotency_key,
        )
    except LLMConfigurationError as error:
        _mark_generation_failed(service_client, run_id=run_id, error_code="configuration_error")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI project planning is not configured",
        ) from error
    except LLMTimeoutError as error:
        _mark_generation_failed(service_client, run_id=run_id, error_code="provider_timeout")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="AI project planning timed out",
        ) from error
    except LLMProviderError as error:
        _mark_generation_failed(service_client, run_id=run_id, error_code="provider_unavailable")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The AI provider is temporarily unavailable",
        ) from error
    except HTTPException as error:
        _mark_generation_failed(service_client, run_id=run_id, error_code="invalid_model_output")
        raise error

    try:
        plan = create_project_plan(
            user_client,
            service_client,
            actor_id=actor_id,
            submission_id=submission_id,
            version_id=version_id,
            extraction_run_id=extraction_run_id,
            analysis_run_id=analysis_run_id,
            payload=plan_payload,
            prompt_version=PROMPT_VERSION,
            idempotency_hash_override=identity_hash,
        )
    except (HTTPException, APIError):
        _mark_generation_failed(service_client, run_id=run_id, error_code="persistence_error")
        raise

    service_client.rpc(
        "finish_project_plan_generation",
        {
            "p_run_id": str(run_id),
            "p_status": "completed",
            "p_plan_id": str(plan["id"]),
            "p_error_code": None,
        },
    ).execute()
    return plan


def list_project_plan_generation_runs(
    user_client: Any,
    *,
    actor_id: str,
    project_id: UUID,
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

    runs = (
        user_client.table("project_plan_generation_runs")
        .select("*")
        .eq("project_id", str(project_id))
        .order("created_at", desc=True)
        .execute()
    ).data or []
    plans = (
        user_client.table("project_plans")
        .select(
            "id, source_analysis_run_id, submission_id, submission_version_id, "
            "evidence_manifest_id, planner_schema_version, lifecycle_status, "
            "created_at, updated_at"
        )
        .eq("project_id", str(project_id))
        .execute()
    ).data or []
    plan_statuses = {str(item["id"]): item["lifecycle_status"] for item in plans}
    generation_plan_ids = {str(run["plan_id"]) for run in runs if run.get("plan_id")}
    result = []
    for run in runs:
        item = {key: run.get(key) for key in (
            "id", "project_id", "source_analysis_run_id", "submission_id",
            "submission_version_id", "evidence_manifest_id", "prompt_version",
            "planner_schema_version", "status", "plan_id", "error_code",
            "created_at", "updated_at",
        )}
        item["plan_status"] = plan_statuses.get(str(run["plan_id"])) if run.get("plan_id") else None
        result.append(ProjectPlanGenerationRun.model_validate(item).model_dump(mode="json"))
    for plan in plans:
        if str(plan["id"]) in generation_plan_ids:
            continue
        result.append(ProjectPlanGenerationRun.model_validate({
            "id": plan["id"],
            "project_id": str(project_id),
            "source_analysis_run_id": plan["source_analysis_run_id"],
            "submission_id": plan["submission_id"],
            "submission_version_id": plan["submission_version_id"],
            "evidence_manifest_id": plan["evidence_manifest_id"],
            "prompt_version": "phase5a-manual",
            "planner_schema_version": plan["planner_schema_version"],
            "status": "completed",
            "plan_id": plan["id"],
            "plan_status": plan["lifecycle_status"],
            "error_code": None,
            "created_at": plan["created_at"],
            "updated_at": plan["updated_at"],
        }).model_dump(mode="json"))
    result.sort(key=lambda item: item["created_at"], reverse=True)
    return result
