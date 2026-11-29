import hashlib
import re
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status


def _maybe_single(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", None)
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def stable_requirement_id(project_id: str, category: str, description: str) -> str:
    seed = f"{project_id}|{_normalize(category)}|{_normalize(description)}"
    return f"REQ-{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:20].upper()}"


def _owned_submission(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
) -> dict[str, Any]:
    submission = _maybe_single(
        user_client.table("client_submissions")
        .select("id, project_id, created_by")
        .eq("id", str(submission_id))
        .maybe_single()
        .execute()
    )
    version = _maybe_single(
        user_client.table("client_submission_versions")
        .select("id, submission_id, project_id")
        .eq("id", str(version_id))
        .eq("submission_id", str(submission_id))
        .maybe_single()
        .execute()
    )
    if (
        not submission
        or not version
        or str(submission.get("created_by")) != actor_id
        or str(submission.get("project_id")) != str(version.get("project_id"))
    ):
        raise HTTPException(status_code=404, detail="Client submission not found")
    project = _maybe_single(
        user_client.table("projects")
        .select("id, created_by")
        .eq("id", str(submission["project_id"]))
        .maybe_single()
        .execute()
    )
    if not project or str(project.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Client submission not found")
    return version


def sync_baseline_from_extraction(
    service_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
) -> str:
    extraction = (
        service_client.table("client_submission_extractions")
        .select("id, project_id, submission_id, submission_version_id, extraction_status, output_json")
        .eq("id", str(extraction_run_id))
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .maybe_single()
        .execute()
    )
    run = _maybe_single(extraction)
    if not run or run.get("extraction_status") != "completed":
        raise HTTPException(status_code=409, detail="The extraction must be completed before baseline sync")

    output = run.get("output_json") or {}
    project_id = str(run["project_id"])
    proposed: list[dict[str, Any]] = []
    for group_name in ("functional_requirements", "non_functional_requirements"):
        for item in output.get(group_name, []) or []:
            description = str(item.get("description") or "").strip()
            category = str(item.get("category") or group_name)
            if not description:
                continue
            proposed.append({
                "requirement_id": stable_requirement_id(project_id, category, description),
                "category": category,
                "description": description,
                "priority": item.get("priority"),
                "source_type": item.get("source_type") or "field",
                "source_reference": item.get("source_reference") or "field:requirements",
                "evidence_text": item.get("evidence_text"),
                "provenance": item.get("provenance") or "ai_inferred",
            })

    response = service_client.rpc(
        "sync_requirement_baseline",
        {
            "target_submission_id": str(submission_id),
            "target_version_id": str(version_id),
            "target_extraction_run_id": str(extraction_run_id),
            "proposed_requirements": proposed,
        },
    ).execute()
    baseline_id = response.data
    if isinstance(baseline_id, list):
        baseline_id = baseline_id[0]
    baseline_id = str(baseline_id)
    baseline = _maybe_single(
        service_client.table("requirement_baselines")
        .select("id, baseline_version")
        .eq("id", baseline_id)
        .maybe_single()
        .execute()
    )
    if baseline:
        service_client.table("client_submission_extractions").update({
            "source_baseline_id": baseline_id,
            "source_baseline_version": int(baseline["baseline_version"]),
        }).eq("id", str(extraction_run_id)).execute()
    return baseline_id


def get_current_baseline(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
) -> dict[str, Any]:
    _owned_submission(user_client, actor_id=actor_id, submission_id=submission_id, version_id=version_id)
    baseline = _maybe_single(
        user_client.table("requirement_baselines")
        .select("*")
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .eq("is_current", True)
        .maybe_single()
        .execute()
    )
    if not baseline:
        raise HTTPException(status_code=404, detail="Requirement baseline not found")
    baseline_id = str(baseline["id"])
    items = (
        user_client.table("requirement_baseline_items")
        .select("*")
        .eq("baseline_id", baseline_id)
        .order("created_at")
        .execute()
    ).data or []
    history = (
        user_client.table("requirement_baseline_change_history")
        .select("*")
        .eq("baseline_id", baseline_id)
        .order("created_at")
        .execute()
    ).data or []
    confirmations = (
        user_client.table("requirement_baseline_confirmations")
        .select("*")
        .eq("baseline_id", baseline_id)
        .order("confirmed_at")
        .execute()
    ).data or []
    return {**baseline, "items": items, "history": history, "confirmations": confirmations}


def get_confirmed_baseline(
    user_client: Any,
    *,
    actor_id: str,
    submission_id: UUID,
    version_id: UUID,
) -> dict[str, Any]:
    _owned_submission(
        user_client,
        actor_id=actor_id,
        submission_id=submission_id,
        version_id=version_id,
    )
    baseline = _maybe_single(
        user_client.table("requirement_baselines")
        .select("*")
        .eq("submission_id", str(submission_id))
        .eq("submission_version_id", str(version_id))
        .eq("status", "confirmed")
        .eq("is_current", True)
        .order("baseline_version", desc=True)
        .limit(1)
        .maybe_single()
        .execute()
    )
    if not baseline:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A confirmed requirement baseline is required before planning",
        )
    items = (
        user_client.table("requirement_baseline_items")
        .select("*")
        .eq("baseline_id", str(baseline["id"]))
        .eq("state", "client_confirmed")
        .order("created_at")
        .execute()
    ).data or []
    if not items:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The current confirmed baseline contains no confirmed requirements",
        )
    return {**baseline, "items": items}


def apply_baseline_change(
    user_client: Any,
    *,
    actor_id: str,
    baseline_id: UUID,
    payload: Any,
) -> dict[str, Any]:
    baseline = _maybe_single(
        user_client.table("requirement_baselines")
        .select("id, submission_id, submission_version_id, created_by")
        .eq("id", str(baseline_id))
        .maybe_single()
        .execute()
    )
    if not baseline or str(baseline["created_by"]) != actor_id:
        raise HTTPException(status_code=404, detail="Requirement baseline not found")
    _owned_submission(
        user_client,
        actor_id=actor_id,
        submission_id=UUID(str(baseline["submission_id"])),
        version_id=UUID(str(baseline["submission_version_id"])),
    )
    change_payload = payload.model_dump(mode="json", exclude={"request_id", "expected_revision"})
    response = user_client.rpc(
        "apply_requirement_baseline_change",
        {
            "target_baseline_id": str(baseline_id),
            "expected_revision": payload.expected_revision,
            "client_request_id": str(payload.request_id),
            "change_payload": change_payload,
        },
    ).execute()
    new_id = response.data
    if isinstance(new_id, list):
        new_id = new_id[0]
    return get_baseline_by_id(user_client, actor_id=actor_id, baseline_id=UUID(str(new_id)))


def confirm_baseline(
    user_client: Any,
    *,
    actor_id: str,
    baseline_id: UUID,
    payload: Any,
) -> dict[str, Any]:
    baseline = _maybe_single(
        user_client.table("requirement_baselines")
        .select("id, submission_id, submission_version_id, created_by")
        .eq("id", str(baseline_id))
        .maybe_single()
        .execute()
    )
    if not baseline or str(baseline["created_by"]) != actor_id:
        raise HTTPException(status_code=404, detail="Requirement baseline not found")
    response = user_client.rpc(
        "confirm_requirement_baseline",
        {
            "target_baseline_id": str(baseline_id),
            "expected_revision": payload.expected_revision,
            "client_request_id": str(payload.request_id),
            "requirement_ids": payload.requirement_ids,
        },
    ).execute()
    confirmed_id = response.data
    if isinstance(confirmed_id, list):
        confirmed_id = confirmed_id[0]
    return get_baseline_by_id(user_client, actor_id=actor_id, baseline_id=UUID(str(confirmed_id)))


def get_baseline_by_id(
    user_client: Any,
    *,
    actor_id: str,
    baseline_id: UUID,
) -> dict[str, Any]:
    baseline = _maybe_single(
        user_client.table("requirement_baselines")
        .select("*")
        .eq("id", str(baseline_id))
        .maybe_single()
        .execute()
    )
    if not baseline or str(baseline.get("created_by")) != actor_id:
        raise HTTPException(status_code=404, detail="Requirement baseline not found")
    baseline_id_text = str(baseline["id"])
    items = (
        user_client.table("requirement_baseline_items")
        .select("*")
        .eq("baseline_id", baseline_id_text)
        .order("created_at")
        .execute()
    ).data or []
    history = (
        user_client.table("requirement_baseline_change_history")
        .select("*")
        .eq("baseline_id", baseline_id_text)
        .order("created_at")
        .execute()
    ).data or []
    confirmations = (
        user_client.table("requirement_baseline_confirmations")
        .select("*")
        .eq("baseline_id", baseline_id_text)
        .order("confirmed_at")
        .execute()
    ).data or []
    return {**baseline, "items": items, "history": history, "confirmations": confirmations}
