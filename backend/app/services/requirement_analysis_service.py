import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from pydantic import ValidationError

from app.prompts.requirement_analysis import (
    ANALYSIS_SYSTEM_INSTRUCTION,
    PROMPT_VERSION,
    build_requirement_analysis_prompt,
)
from app.schemas.requirement_analysis import (
    AnalysisFinding,
    ClarificationResponseRequest,
    RequirementAnalysisRun,
    _RawAnalysis,
)
from app.schemas.requirement_extraction import RequirementExtractionOutput
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    get_llm_provider,
    parse_json,
)
from app.schemas.requirement_baseline import RequirementBaselineChangeRequest
from app.services.requirement_baseline_service import (
    apply_baseline_change,
    get_current_baseline,
)


logger = logging.getLogger(__name__)
MAX_PROCESSING_SECONDS = 900


def _maybe_single_data(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    data = response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Requirement analysis not found")


def _owned_source(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
) -> tuple[dict[str, Any], dict[str, Any], RequirementExtractionOutput]:
    extraction = _maybe_single_data(
        user_client.table("client_submission_extractions")
        .select("*")
        .eq("id", str(extraction_run_id))
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .maybe_single()
        .execute()
    )
    if not extraction or extraction.get("extraction_status") != "completed":
        raise _not_found()

    version = _maybe_single_data(
        user_client.table("client_submission_versions")
        .select("*")
        .eq("id", str(version_id))
        .eq("submission_id", str(submission_id))
        .maybe_single()
        .execute()
    )
    if not version:
        raise _not_found()
    project = _maybe_single_data(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(version["project_id"]))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise _not_found()

    try:
        extracted = RequirementExtractionOutput.model_validate(extraction.get("output_json"))
    except ValidationError as error:
        logger.warning("Stored requirement extraction failed schema validation")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved requirement extraction is unavailable for analysis",
        ) from error
    return extraction, version, extracted


def _response_rows(
    user_client: Any,
    extraction_run_id: str,
) -> list[dict[str, Any]]:
    response = (
        user_client.table("requirement_analysis_runs")
        .select("id")
        .eq("extraction_run_id", extraction_run_id)
        .execute()
    )
    run_ids = [str(row["id"]) for row in response.data or []]
    responses: list[dict[str, Any]] = []
    for run_id in run_ids:
        run_responses = (
            user_client.table("requirement_clarification_responses")
            .select("*")
            .eq("analysis_run_id", run_id)
            .order("created_at")
            .execute()
        )
        questions = (
            user_client.table("requirement_clarification_questions")
            .select("id, related_requirement_ids")
            .eq("analysis_run_id", run_id)
            .execute()
        ).data or []
        question_requirements = {
            str(item["id"]): item.get("related_requirement_ids", [])
            for item in questions
        }
        for item in run_responses.data or []:
            responses.append({
                **item,
                "related_requirement_ids": question_requirements.get(
                    str(item["question_id"]), []
                ),
            })
    ordered = sorted(responses, key=lambda row: row.get("created_at", ""))
    latest_by_question: dict[str, dict[str, Any]] = {}
    for row in ordered:
        latest_by_question[str(row["question_id"])] = row
    return list(latest_by_question.values())


def _manifest_payload(
    run_id: str,
    evidence_hash: str,
    responses: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "analysis_run_id": run_id,
        "response_ids": [str(response["id"]) for response in responses],
        "responses": [
            {
                "id": str(response["id"]),
                "question_id": str(response["question_id"]),
                "finding_id": str(response["finding_id"]),
                "analysis_run_id": str(response["analysis_run_id"]),
                "answered_by": str(response["answered_by"]),
                "request_id": str(response["request_id"]),
                "response_text": str(response["response_text"]),
                "created_at": response["created_at"],
            }
            for response in responses
        ],
        "evidence_hash": evidence_hash,
    }


def _evidence_sources(
    extraction: RequirementExtractionOutput,
    responses: list[dict[str, Any]],
) -> tuple[dict[str, list[tuple[str, str, str | None]]], set[str], list[dict[str, Any]]]:
    sources: dict[str, list[tuple[str, str, str | None]]] = {}
    requirement_ids = {
        item.requirement_id
        for item in [
            *extraction.functional_requirements,
            *extraction.non_functional_requirements,
        ]
    }

    def add_item(item: Any) -> None:
        sources.setdefault(item.source_reference, []).append(
            (item.evidence_text, item.provenance, getattr(item, "requirement_id", None))
        )

    if extraction.business_problem.main_problem:
        add_item(extraction.business_problem.main_problem)
    if extraction.business_problem.current_situation:
        add_item(extraction.business_problem.current_situation)
    if extraction.business_problem.intended_outcome:
        add_item(extraction.business_problem.intended_outcome)
    for item in extraction.business_problem.challenges:
        add_item(item)
    for group in (
        extraction.business_objectives.primary_objectives,
        extraction.business_objectives.secondary_objectives,
        extraction.business_objectives.expected_outcomes,
        extraction.business_objectives.success_criteria,
    ):
        for item in group:
            add_item(item)
    for group in (
        extraction.functional_requirements,
        extraction.non_functional_requirements,
        extraction.constraints,
        extraction.stakeholders,
        extraction.dependencies,
        extraction.ambiguous_statements,
    ):
        for item in group:
            add_item(item)

    clarification_evidence = []
    for response in responses:
        reference = f"clarification:{response['question_id']}"
        quote = str(response["response_text"])
        related_ids = response.get("related_requirement_ids", [])
        if related_ids:
            for requirement_id in related_ids:
                sources.setdefault(reference, []).append(
                    (quote, "client_clarification", requirement_id)
                )
        else:
            sources.setdefault(reference, []).append((quote, "client_clarification", None))
        clarification_evidence.append({
            "source_reference": reference,
            "quote": quote,
            "provenance": "client_clarification",
            "related_requirement_ids": response.get("related_requirement_ids", []),
        })
    return sources, requirement_ids, clarification_evidence


def _validated_findings(
    raw: _RawAnalysis,
    *,
    sources: dict[str, list[tuple[str, str, str | None]]],
    requirement_ids: set[str],
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    ordered_findings = sorted(
        enumerate(raw.findings),
        key=lambda item: (severity_order[item[1].severity], item[0]),
    )
    for index, proposed in enumerate(item for _original_index, item in ordered_findings):
        unknown_ids = set(proposed.related_requirement_ids) - requirement_ids
        if unknown_ids:
            raise ValueError("The analysis returned an unknown requirement reference")
        if proposed.category in {
            "incomplete_acceptance_criteria",
            "unclear_dependency",
            "conflict",
        } and not proposed.related_requirement_ids:
            raise ValueError("This finding category requires a related requirement")
        for citation in proposed.supporting_evidence:
            matching_sources = sources.get(citation.source_reference, [])
            if not any(
                citation.quote in evidence_text
                and citation.provenance == provenance
                and (
                    citation.requirement_id is None
                    or citation.requirement_id == requirement_id
                )
                for evidence_text, provenance, requirement_id in matching_sources
            ):
                raise ValueError("The analysis cited evidence that was not supplied")
            if citation.requirement_id is not None and citation.requirement_id not in requirement_ids:
                raise ValueError("The analysis cited an unknown requirement")
        if proposed.category == "conflict":
            cited_requirement_ids = {
                item.requirement_id
                for item in proposed.supporting_evidence
                if item.requirement_id is not None
            }
            if (
                len(set(proposed.related_requirement_ids)) < 2
                or len(cited_requirement_ids) < 2
                or len(proposed.supporting_evidence) < 2
            ):
                raise ValueError("A conflict requires evidence from at least two requirements")

        if proposed.clarification_required and proposed.question is None:
            raise ValueError("A finding requiring clarification must include a question")
        if not proposed.clarification_required and proposed.question is not None:
            raise ValueError("A resolved finding must not contain a clarification question")
        question_value = None
        question_text = None
        status_value = "open"
        if proposed.question is not None:
            if proposed.question.question.count("?") != 1:
                raise ValueError("Clarification questions must ask one clear question")
            question_id = uuid4()
            question_text = proposed.question.question
            question_value = {
                "id": str(question_id),
                "question": question_text,
                "why_needed": proposed.question.why_needed,
                "suggested_answer_options": proposed.question.suggested_answer_options,
                "related_requirement_ids": proposed.related_requirement_ids,
                "allows_free_text": True,
                "priority": proposed.severity,
            }
            status_value = "clarification_pending"
        findings.append({
            "id": str(uuid4()),
            "finding_index": index,
            **proposed.model_dump(exclude={"question"}),
            "provenance": "ai_inferred",
            "supporting_evidence": [
                item.model_dump() for item in proposed.supporting_evidence
            ],
            "analysis_status": status_value,
            "suggested_question": question_text,
            "question": question_value,
        })
    return findings


def _get_analysis_run(
    user_client: Any,
    analysis_id: str,
) -> dict[str, Any] | None:
    return _maybe_single_data(
        user_client.table("requirement_analysis_runs")
        .select("*")
        .eq("id", analysis_id)
        .maybe_single()
        .execute()
    )


def _is_processing_run_stale(run: dict[str, Any]) -> bool:
    started_at = run.get("started_at")
    if not isinstance(started_at, str):
        return False
    try:
        started = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return (datetime.now(timezone.utc) - started).total_seconds() > MAX_PROCESSING_SECONDS


def _present_analysis(
    user_client: Any,
    run: dict[str, Any],
) -> dict[str, Any]:
    findings_result = (
        user_client.table("requirement_analysis_findings")
        .select("*")
        .eq("analysis_run_id", str(run["id"]))
        .order("finding_index")
        .execute()
    )
    questions_result = (
        user_client.table("requirement_clarification_questions")
        .select("*")
        .eq("analysis_run_id", str(run["id"]))
        .execute()
    )
    responses_result = (
        user_client.table("requirement_clarification_responses")
        .select("*")
        .eq("analysis_run_id", str(run["id"]))
        .order("created_at")
        .execute()
    )
    questions = {
        str(item["finding_id"]): item for item in questions_result.data or []
    }
    responses: dict[str, list[dict[str, Any]]] = {}
    for item in responses_result.data or []:
        responses.setdefault(str(item["finding_id"]), []).append(item)

    result = dict(run)
    result["findings"] = []
    for row in findings_result.data or []:
        finding = dict(row)
        question = questions.get(str(row["id"]))
        if question:
            finding["question"] = question
        finding["responses"] = responses.get(str(row["id"]), [])
        result["findings"].append(finding)
    manifest = _maybe_single_data(
        user_client.table("requirement_analysis_evidence_manifests")
        .select("*")
        .eq("analysis_run_id", str(run["id"]))
        .maybe_single()
        .execute()
    )
    result["evidence_manifest"] = manifest
    return result


def _persist_evidence_manifest(
    service_client: Any,
    *,
    run_id: str,
    evidence_hash: str,
    responses: list[dict[str, Any]],
) -> dict[str, Any]:
    payload = _manifest_payload(run_id, evidence_hash, responses)
    existing = (
        service_client.table("requirement_analysis_evidence_manifests")
        .select("*")
        .eq("analysis_run_id", run_id)
        .maybe_single()
        .execute()
    )
    if _maybe_single_data(existing):
        return _maybe_single_data(existing) or payload
    created = (
        service_client.table("requirement_analysis_evidence_manifests")
        .insert(payload)
        .execute()
    )
    if created.data:
        return created.data[0]
    raise RuntimeError("The evidence manifest was not returned after insert")


def start_requirement_analysis(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
) -> dict[str, Any]:
    extraction, version, extracted = _owned_source(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
    )
    prior_responses = _response_rows(user_client, str(extraction_run_id))
    sources, requirement_ids, clarification_evidence = _evidence_sources(
        extracted, prior_responses
    )
    evidence_hash = hashlib.sha256(
        json.dumps(
            {
                "extraction_run_id": str(extraction_run_id),
                "responses": [
                    {
                        "id": item["id"],
                        "question_id": item["question_id"],
                        "response_text": item["response_text"],
                    }
                    for item in prior_responses
                ],
            },
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()

    existing_runs = (
        user_client.table("requirement_analysis_runs")
        .select("*")
        .eq("extraction_run_id", str(extraction_run_id))
        .order("created_at", desc=True)
        .execute()
    ).data or []
    for existing in existing_runs:
        if (
            existing.get("analysis_status") == "processing"
            and _is_processing_run_stale(existing)
        ):
            service_client.table("requirement_analysis_runs").update({
                "analysis_status": "failed",
                "error_message": "The previous analysis did not complete and was marked failed.",
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }).eq("id", str(existing["id"])).execute()
            existing["analysis_status"] = "failed"
        if (
            existing.get("evidence_hash") == evidence_hash
            and existing.get("analysis_status") == "completed"
        ):
            _persist_evidence_manifest(
                service_client,
                run_id=str(existing["id"]),
                evidence_hash=evidence_hash,
                responses=prior_responses,
            )
            return _present_analysis(user_client, existing)
        if (
            existing.get("evidence_hash") == evidence_hash
            and existing.get("analysis_status") == "processing"
        ):
            _persist_evidence_manifest(
                service_client,
                run_id=str(existing["id"]),
                evidence_hash=evidence_hash,
                responses=prior_responses,
            )
            return _present_analysis(user_client, existing)

    try:
        linked_baseline = get_current_baseline(
            user_client,
            actor_id=actor_id,
            submission_id=submission_id,
            version_id=version_id,
        )
        linked_baseline_id = linked_baseline["id"]
        linked_baseline_version = linked_baseline["baseline_version"]
    except HTTPException:
        linked_baseline_id = None
        linked_baseline_version = None

    insert = {
        "extraction_run_id": str(extraction_run_id),
        "submission_id": str(submission_id),
        "submission_version_id": str(version_id),
        "project_id": str(version["project_id"]),
        "requested_by": actor_id,
        "analysis_mode": "reanalysis" if clarification_evidence else "initial",
        "evidence_hash": evidence_hash,
        "analysis_status": "processing",
        "prompt_version": PROMPT_VERSION,
        "source_baseline_id": linked_baseline_id,
        "source_baseline_version": linked_baseline_version,
    }
    try:
        created = (
            service_client.table("requirement_analysis_runs")
            .insert(insert)
            .execute()
        )
        if not created.data:
            raise RuntimeError("The analysis run was not returned after insert")
        run = created.data[0]
        _persist_evidence_manifest(
            service_client,
            run_id=str(run["id"]),
            evidence_hash=evidence_hash,
            responses=prior_responses,
        )
    except Exception as error:
        concurrent_runs = (
            user_client.table("requirement_analysis_runs")
            .select("*")
            .eq("extraction_run_id", str(extraction_run_id))
            .eq("evidence_hash", evidence_hash)
            .order("created_at", desc=True)
            .execute()
        ).data or []
        concurrent = next(
            (item for item in concurrent_runs if item.get("analysis_status") in {"processing", "completed"}),
            None,
        )
        if concurrent:
            _persist_evidence_manifest(
                service_client,
                run_id=str(concurrent["id"]),
                evidence_hash=evidence_hash,
                responses=prior_responses,
            )
            return _present_analysis(user_client, concurrent)
        logger.exception("Unable to create a requirement analysis run")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to start requirement analysis",
        ) from error

    try:
        provider = get_llm_provider()
        response = provider.generate(
            build_requirement_analysis_prompt(
                extraction=extracted.model_dump(mode="json"),
                original_submission={
                    "raw_submission": version.get("raw_submission"),
                    "structured_payload": version.get("structured_payload"),
                },
                clarification_evidence=clarification_evidence,
            ),
            temperature=0.0,
            system_instruction=ANALYSIS_SYSTEM_INSTRUCTION,
        )
        raw = _RawAnalysis.model_validate(parse_json(response.content))
        findings = _validated_findings(
            raw,
            sources=sources,
            requirement_ids=requirement_ids,
        )
        service_client.rpc(
            "complete_requirement_analysis",
            {
                "target_analysis_run_id": str(run["id"]),
                "finding_payloads": findings,
                "provider_name": response.provider,
                "model_name": response.model,
            },
        ).execute()
    except (LLMConfigurationError, LLMProviderError, ValidationError, ValueError) as error:
        logger.warning("Requirement analysis failed: %s", type(error).__name__)
        message = (
            "The AI provider returned incomplete or invalid structured output."
            if isinstance(error, (ValidationError, ValueError))
            else str(error)
        )
        service_client.table("requirement_analysis_runs").update({
            "analysis_status": "failed",
            "error_message": message,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", str(run["id"])).execute()
    except Exception as error:
        logger.exception("Unexpected requirement analysis failure")
        service_client.table("requirement_analysis_runs").update({
            "analysis_status": "failed",
            "error_message": "Requirement analysis failed unexpectedly.",
            "completed_at": datetime.now(timezone.utc).isoformat(),
        }).eq("id", str(run["id"])).execute()

    saved_run = _get_analysis_run(user_client, str(run["id"]))
    if not saved_run:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The analysis result could not be retrieved",
        )
    return _present_analysis(user_client, saved_run)


def get_requirement_analysis_history(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
) -> list[dict[str, Any]]:
    _owned_source(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
        extraction_run_id=extraction_run_id,
    )
    runs = (
        user_client.table("requirement_analysis_runs")
        .select("*")
        .eq("extraction_run_id", str(extraction_run_id))
        .order("created_at", desc=True)
        .execute()
    ).data or []
    return [_present_analysis(user_client, run) for run in runs]


def submit_clarification_response(
    user_client: Any,
    *,
    actor_id: str,
    question_id: UUID,
    payload: ClarificationResponseRequest,
) -> dict[str, Any]:
    question = _maybe_single_data(
        user_client.table("requirement_clarification_questions")
        .select("id, analysis_run_id, finding_id, status, related_requirement_ids")
        .eq("id", str(question_id))
        .maybe_single()
        .execute()
    )
    if not question:
        raise _not_found()
    run = _maybe_single_data(
        user_client.table("requirement_analysis_runs")
        .select("id, requested_by, project_id, submission_id, submission_version_id")
        .eq("id", str(question["analysis_run_id"]))
        .maybe_single()
        .execute()
    )
    if not run or str(run.get("requested_by")) != actor_id:
        raise _not_found()

    response = user_client.rpc(
        "submit_requirement_clarification_response",
        {
            "target_question_id": str(question_id),
            "client_request_id": str(payload.request_id),
            "response_text": payload.response_text,
        },
    ).execute()
    result = response.data
    if isinstance(result, list):
        result = result[0] if result else None
    if not result:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The clarification response could not be saved",
        )
    try:
        baseline = get_current_baseline(
            user_client,
            actor_id=actor_id,
            submission_id=UUID(str(run["submission_id"])),
            version_id=UUID(str(run["submission_version_id"])),
        )
        related_ids = [
            str(requirement_id)
            for requirement_id in (question.get("related_requirement_ids") or [])
        ]
        for requirement_id in related_ids:
            if not any(
                str(item["requirement_id"]) == requirement_id
                for item in baseline["items"]
                if item.get("requirement_id")
            ):
                continue
            baseline = apply_baseline_change(
                user_client,
                actor_id=actor_id,
                baseline_id=UUID(str(baseline["id"])),
                payload=RequirementBaselineChangeRequest(
                    request_id=payload.request_id,
                    expected_revision=int(baseline["revision"]),
                    action="clarify",
                    requirement_id=requirement_id,
                    text=payload.response_text,
                ),
            )
    except HTTPException:
        logger.warning(
            "Clarification response saved but baseline update was unavailable"
        )
    except Exception:
        logger.exception(
            "Clarification response saved but baseline integration failed"
        )
    return result
