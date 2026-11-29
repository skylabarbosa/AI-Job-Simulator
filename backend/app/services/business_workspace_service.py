from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.schemas.auth import UserProfile
from app.schemas.business_workspace import (
    AgentActivityItem,
    BusinessAgentActivityResponse,
    BusinessProjectSummary,
    BusinessReportsResponse,
    BusinessWorkspaceSummaryResponse,
    CardStageProgress,
    PipelineFunnelItem,
    ProjectEngagementMetric,
    StageStatus,
    WorkflowStageProgress,
    WorkspaceTotals,
)


logger = logging.getLogger(__name__)


def _safe_table_rows(
    client: Any,
    table_name: str,
    *,
    columns: str = "*",
    project_ids: list[str] | None = None,
    order_by: str | None = None,
) -> list[dict[str, Any]]:
    if project_ids is not None and not project_ids:
        return []
    try:
        query = client.table(table_name).select(columns)
        if project_ids is not None:
            query = query.in_("project_id", project_ids)
        if order_by:
            query = query.order(order_by, desc=True)
        return (query.execute()).data or []
    except Exception:
        logger.debug("Optional workspace query skipped for table %s", table_name, exc_info=True)
        return []


def _infer_domain(project: dict[str, Any], submission: dict[str, Any] | None, versions: list[dict[str, Any]]) -> str:
    if submission:
        draft_payload = submission.get("draft_structured_payload") or {}
        if isinstance(draft_payload, dict) and str(draft_payload.get("industry") or "").strip():
            return str(draft_payload["industry"]).strip()
        for version in versions:
            structured = version.get("structured_payload") or {}
            if isinstance(structured, dict) and str(structured.get("industry") or "").strip():
                return str(structured["industry"]).strip()
        domain_key = str(submission.get("draft_domain_key") or "").strip()
        if domain_key:
            return domain_key.replace("-", " ").title()

    text = " ".join(
        str(project.get(field) or "")
        for field in ("name", "business_problem", "work_requirements")
    ).lower()
    if any(token in text for token in ("toxic", "nlp", "sentiment", "text", "language", "harmful")):
        return "NLP / Text Analytics"
    if any(token in text for token in ("employee", "hr", "attrition", "talent", "workforce", "department")):
        return "HR Analytics"
    if any(token in text for token in ("market", "customer", "retail", "sales", "churn", "ecommerce")):
        return "Data Analytics"
    if any(token in text for token in ("finance", "fraud", "credit", "risk", "bank")):
        return "Financial Analytics"
    return "Data Analytics"


def _compute_project_summary(
    project: dict[str, Any],
    *,
    submission: dict[str, Any] | None,
    versions: list[dict[str, Any]],
    extractions: list[dict[str, Any]],
    analyses: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
    plan_runs: list[dict[str, Any]],
    plans: list[dict[str, Any]],
    blueprints: list[dict[str, Any]],
    approvals: list[dict[str, Any]],
    publications: list[dict[str, Any]],
    chat_conversations: list[dict[str, Any]],
    materialized_project_ids: set[str],
) -> BusinessProjectSummary:
    project_id = str(project["id"])
    project_status = str(project.get("status") or "draft")
    is_published = project_status == "active"

    sorted_versions = sorted(versions, key=lambda row: int(row.get("version") or 0), reverse=True)
    latest_version = sorted_versions[0] if sorted_versions else None
    sorted_blueprints = sorted(
        blueprints,
        key=lambda row: int(row.get("blueprint_version") or 0),
        reverse=True,
    )
    latest_blueprint = sorted_blueprints[0] if sorted_blueprints else None

    approval_ids = {str(row.get("blueprint_id")) for row in approvals}
    publication_by_bp = {str(row.get("blueprint_id")): row for row in publications}
    latest_bp_id = str(latest_blueprint["id"]) if latest_blueprint else None

    latest_blueprint_status: str | None = None
    awaiting_approval = False
    if latest_blueprint:
        gen_status = str(latest_blueprint.get("generation_status") or "")
        val_status = str(latest_blueprint.get("validation_status") or "")
        lifecycle = str(latest_blueprint.get("lifecycle_status") or "")
        if latest_bp_id and latest_bp_id in publication_by_bp:
            latest_blueprint_status = "published"
        elif latest_bp_id and latest_bp_id in approval_ids:
            latest_blueprint_status = "approved"
        elif lifecycle == "stale":
            latest_blueprint_status = "stale"
        elif gen_status == "generated" and val_status == "valid" and lifecycle == "valid":
            latest_blueprint_status = "valid_ready_for_review"
            if project_status == "draft":
                awaiting_approval = True
        elif gen_status == "generated" and val_status == "invalid":
            latest_blueprint_status = "invalid"
        else:
            latest_blueprint_status = gen_status or "pending"

    published_at = None
    if publications:
        sorted_pubs = sorted(publications, key=lambda row: str(row.get("published_at") or ""), reverse=True)
        published_at = sorted_pubs[0].get("published_at")
    elif is_published:
        published_at = project.get("updated_at")

    has_brief_text = bool(
        str(project.get("business_problem") or "").strip()
        and str(project.get("work_requirements") or "").strip()
    )
    has_completed_extraction = any(row.get("extraction_status") == "completed" for row in extractions)
    has_processing_extraction = any(row.get("extraction_status") == "processing" for row in extractions)
    has_completed_analysis = any(row.get("analysis_status") == "completed" for row in analyses)
    has_processing_analysis = any(row.get("analysis_status") == "processing" for row in analyses)
    ready_datasets = [row for row in datasets if row.get("status") == "ready"]
    has_validated_plan = any(row.get("status") == "validated" for row in plans)
    has_valid_blueprint = any(
        row.get("generation_status") == "generated"
        and row.get("validation_status") == "valid"
        and row.get("lifecycle_status") != "stale"
        for row in blueprints
    )

    if is_published:
        workflow_stages = WorkflowStageProgress(
            client_agent="completed",
            extraction="completed",
            analysis="completed",
            dataset="completed",
            planning="completed",
            blueprint="completed",
            publication="completed",
        )
        card_stages = CardStageProgress(
            brief="completed",
            requirements="completed",
            plan="completed",
            blueprint="completed",
        )
        current_workflow_step = "publication"
    else:
        client_agent_state: StageStatus = (
            "completed"
            if latest_version or chat_conversations
            else ("in_progress" if submission or has_brief_text else "pending")
        )
        extraction_state: StageStatus = (
            "completed"
            if has_completed_extraction
            else ("in_progress" if has_processing_extraction or extractions else "pending")
        )
        analysis_state: StageStatus = (
            "completed"
            if has_completed_analysis
            else ("in_progress" if has_processing_analysis or analyses else "pending")
        )
        dataset_state: StageStatus = (
            "completed"
            if ready_datasets
            else ("in_progress" if datasets else "pending")
        )
        planning_state: StageStatus = (
            "completed"
            if has_validated_plan
            else ("in_progress" if plan_runs or plans else "pending")
        )
        blueprint_state: StageStatus = (
            "completed"
            if has_valid_blueprint
            else ("in_progress" if blueprints else "pending")
        )
        publication_state: StageStatus = (
            "completed"
            if publications
            else ("in_progress" if approvals or awaiting_approval else "pending")
        )
        workflow_stages = WorkflowStageProgress(
            client_agent=client_agent_state,
            extraction=extraction_state,
            analysis=analysis_state,
            dataset=dataset_state,
            planning=planning_state,
            blueprint=blueprint_state,
            publication=publication_state,
        )

        brief_card: StageStatus = (
            "completed"
            if latest_version or has_completed_extraction or has_brief_text
            else ("in_progress" if submission else "pending")
        )
        req_card: StageStatus = (
            "completed"
            if has_completed_analysis or has_validated_plan
            else ("in_progress" if has_completed_extraction or has_processing_extraction or analyses or (brief_card == "completed" and not is_published) else "pending")
        )
        plan_card: StageStatus = (
            "completed"
            if has_validated_plan
            else ("in_progress" if plan_runs or plans else "pending")
        )
        blueprint_card: StageStatus = (
            "completed"
            if has_valid_blueprint or bool(publications)
            else ("in_progress" if blueprints else "pending")
        )
        card_stages = CardStageProgress(
            brief=brief_card,
            requirements=req_card,
            plan=plan_card,
            blueprint=blueprint_card,
        )

        step_order: list[tuple[str, StageStatus]] = [
            ("client_agent", client_agent_state),
            ("extraction", extraction_state),
            ("analysis", analysis_state),
            ("dataset", dataset_state),
            ("planning", planning_state),
            ("blueprint", blueprint_state),
            ("publication", publication_state),
        ]
        current_workflow_step = next(
            (name for name, state in step_order if state != "completed"),
            "publication",
        )

    return BusinessProjectSummary(
        id=UUID(project_id),
        name=str(project.get("name") or ""),
        slug=str(project.get("slug") or ""),
        business_problem=project.get("business_problem"),
        work_requirements=project.get("work_requirements"),
        desired_outcome=project.get("desired_outcome"),
        created_by=UUID(str(project["created_by"])) if project.get("created_by") else None,
        status=project_status if project_status in {"draft", "active", "archived"} else "draft",
        materialized=project_id in materialized_project_ids,
        domain=_infer_domain(project, submission, sorted_versions),
        awaiting_approval=awaiting_approval,
        latest_blueprint_status=latest_blueprint_status,
        latest_blueprint_version=int(latest_blueprint["blueprint_version"]) if latest_blueprint else None,
        submission_id=UUID(str(submission["id"])) if submission else None,
        latest_submission_version=int(latest_version["version"]) if latest_version else None,
        dataset_count=len(datasets),
        ready_dataset_count=len(ready_datasets),
        card_stages=card_stages,
        workflow_stages=workflow_stages,
        current_workflow_step=current_workflow_step,
        published_at=published_at,
        created_at=project["created_at"],
        updated_at=project["updated_at"],
    )


def _fetch_owned_projects(client: Any, *, actor_id: str, role: str) -> list[dict[str, Any]]:
    query = client.table("projects").select("*")
    if role != "admin":
        query = query.eq("created_by", actor_id)
    return (query.order("created_at", desc=True).execute()).data or []


def _group_by_project(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        pid = row.get("project_id")
        if pid:
            grouped.setdefault(str(pid), []).append(row)
    return grouped


def get_workspace_summary(
    client: Any,
    *,
    actor_id: str,
    role: str,
) -> BusinessWorkspaceSummaryResponse:
    projects = _fetch_owned_projects(client, actor_id=actor_id, role=role)
    project_ids = [str(project["id"]) for project in projects]

    submissions = _safe_table_rows(
        client,
        "client_submissions",
        columns="id, project_id, status, draft_structured_payload, draft_domain_key, updated_at",
        project_ids=project_ids,
    )
    submission_by_project = {str(row["project_id"]): row for row in submissions}
    submission_ids = [str(row["id"]) for row in submissions]

    versions_by_submission: dict[str, list[dict[str, Any]]] = {}
    if submission_ids:
        try:
            version_rows = (
                client.table("client_submission_versions")
                .select("id, submission_id, version, structured_payload, domain_key, submitted_at")
                .in_("submission_id", submission_ids)
                .order("version", desc=True)
                .execute()
            ).data or []
            for row in version_rows:
                versions_by_submission.setdefault(str(row["submission_id"]), []).append(row)
        except Exception:
            logger.debug("Optional client_submission_versions lookup failed", exc_info=True)

    extractions = _group_by_project(
        _safe_table_rows(
            client,
            "requirement_extraction_runs",
            columns="id, project_id, extraction_status, created_at",
            project_ids=project_ids,
        )
    )
    analyses = _group_by_project(
        _safe_table_rows(
            client,
            "requirement_analysis_runs",
            columns="id, project_id, analysis_status, created_at",
            project_ids=project_ids,
        )
    )
    datasets = _group_by_project(
        _safe_table_rows(
            client,
            "datasets",
            columns="id, project_id, status, created_at",
            project_ids=project_ids,
        )
    )
    plan_runs = _group_by_project(
        _safe_table_rows(
            client,
            "project_plan_generation_runs",
            columns="id, project_id, status, created_at",
            project_ids=project_ids,
        )
    )
    plans = _group_by_project(
        _safe_table_rows(
            client,
            "project_plans",
            columns="id, project_id, status, plan_version, created_at",
            project_ids=project_ids,
        )
    )
    blueprints = _group_by_project(
        _safe_table_rows(
            client,
            "project_blueprint_versions",
            columns="id, project_id, blueprint_version, lifecycle_status, generation_status, validation_status, created_at",
            project_ids=project_ids,
        )
    )
    approvals = _group_by_project(
        _safe_table_rows(
            client,
            "blueprint_approvals",
            columns="id, project_id, blueprint_id, approved_at",
            project_ids=project_ids,
        )
    )
    publications = _group_by_project(
        _safe_table_rows(
            client,
            "blueprint_publications",
            columns="id, project_id, blueprint_id, published_at",
            project_ids=project_ids,
        )
    )
    chats = _group_by_project(
        _safe_table_rows(
            client,
            "client_chat_conversations",
            columns="id, project_id, updated_at",
            project_ids=project_ids,
        )
    )
    active_modules = _safe_table_rows(
        client,
        "modules",
        columns="project_id, status",
        project_ids=project_ids,
    )
    active_tasks = _safe_table_rows(
        client,
        "tasks",
        columns="project_id, status",
        project_ids=project_ids,
    )
    module_projects = {str(row["project_id"]) for row in active_modules if row.get("status") == "active"}
    task_projects = {str(row["project_id"]) for row in active_tasks if row.get("status") == "active"}
    materialized_project_ids = module_projects & task_projects

    summaries = []
    for project in projects:
        pid = str(project["id"])
        sub = submission_by_project.get(pid)
        sub_versions = versions_by_submission.get(str(sub["id"]), []) if sub else []
        summaries.append(
            _compute_project_summary(
                project,
                submission=sub,
                versions=sub_versions,
                extractions=extractions.get(pid, []),
                analyses=analyses.get(pid, []),
                datasets=datasets.get(pid, []),
                plan_runs=plan_runs.get(pid, []),
                plans=plans.get(pid, []),
                blueprints=blueprints.get(pid, []),
                approvals=approvals.get(pid, []),
                publications=publications.get(pid, []),
                chat_conversations=chats.get(pid, []),
                materialized_project_ids=materialized_project_ids,
            )
        )

    totals = WorkspaceTotals(
        total=len(summaries),
        published=sum(1 for item in summaries if item.status == "active"),
        drafts=sum(1 for item in summaries if item.status == "draft"),
        awaiting_approval=sum(1 for item in summaries if item.awaiting_approval),
        archived=sum(1 for item in summaries if item.status == "archived"),
    )
    return BusinessWorkspaceSummaryResponse(totals=totals, projects=summaries)


def get_agent_activity(
    client: Any,
    *,
    actor_id: str,
    role: str,
    limit: int = 50,
) -> BusinessAgentActivityResponse:
    projects = _fetch_owned_projects(client, actor_id=actor_id, role=role)
    project_ids = [str(project["id"]) for project in projects]
    project_names = {str(project["id"]): str(project.get("name") or "Untitled Project") for project in projects}
    items: list[AgentActivityItem] = []

    for row in _safe_table_rows(
        client,
        "client_chat_conversations",
        columns="id, project_id, updated_at, created_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        items.append(
            AgentActivityItem(
                id=f"chat-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="client_agent",
                agent_label="Client Agent",
                title="Client Agent conversation active",
                status="active",
                detail="Evidence-grounded requirements discussion with Client Agent",
                timestamp=row.get("updated_at") or row["created_at"],
                link=f"/business/client-agent?projectId={pid}",
            )
        )

    for row in _safe_table_rows(
        client,
        "requirement_extraction_runs",
        columns="id, project_id, extraction_status, provider, model, created_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        status_val = str(row.get("extraction_status") or "processing")
        provider_info = " · ".join(
            part for part in (row.get("provider"), row.get("model")) if part
        )
        items.append(
            AgentActivityItem(
                id=f"extraction-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="requirement_extraction",
                agent_label="Requirements Extraction Agent",
                title=f"Requirement extraction {status_val}",
                status=status_val,
                detail=provider_info or "Structured requirements extracted from submission",
                timestamp=row["created_at"],
                link=f"/business/projects/{pid}#extraction",
            )
        )

    for row in _safe_table_rows(
        client,
        "requirement_analysis_runs",
        columns="id, project_id, analysis_status, analysis_mode, created_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        status_val = str(row.get("analysis_status") or "processing")
        mode = str(row.get("analysis_mode") or "initial")
        items.append(
            AgentActivityItem(
                id=f"analysis-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="requirement_analysis",
                agent_label="Requirement Analysis Agent",
                title=f"Requirement {mode} analysis {status_val}",
                status=status_val,
                detail="Evaluated requirement completeness, conflicts, and clarifications",
                timestamp=row["created_at"],
                link=f"/business/projects/{pid}#analysis",
            )
        )

    for row in _safe_table_rows(
        client,
        "project_plan_generation_runs",
        columns="id, project_id, status, prompt_version, created_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        status_val = str(row.get("status") or "processing")
        items.append(
            AgentActivityItem(
                id=f"plan-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="project_planning",
                agent_label="Project Planning Agent",
                title=f"Project plan generation {status_val}",
                status=status_val,
                detail=f"Prompt {row.get('prompt_version') or 'v1'} · Requirement-linked module & task plan",
                timestamp=row["created_at"],
                link=f"/business/projects/{pid}#planning",
            )
        )

    for row in _safe_table_rows(
        client,
        "project_blueprint_versions",
        columns="id, project_id, blueprint_version, generation_status, validation_status, created_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        ver = row.get("blueprint_version")
        gen = str(row.get("generation_status") or "pending")
        val = str(row.get("validation_status") or "pending")
        items.append(
            AgentActivityItem(
                id=f"blueprint-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="blueprint_generation",
                agent_label="Blueprint Generation Agent",
                title=f"Blueprint v{ver} ({gen} / {val})",
                status=val if gen == "generated" else gen,
                detail="Generated traceable project blueprint for learner workspace",
                timestamp=row["created_at"],
                link=f"/business/projects/{pid}#blueprint",
            )
        )

    for row in _safe_table_rows(
        client,
        "blueprint_approvals",
        columns="id, project_id, blueprint_id, approved_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        items.append(
            AgentActivityItem(
                id=f"approval-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="blueprint_review",
                agent_label="Blueprint Governance",
                title="Blueprint approved",
                status="approved",
                detail="Exact blueprint content hash approved for publication",
                timestamp=row["approved_at"],
                link=f"/business/projects/{pid}#blueprint",
            )
        )

    for row in _safe_table_rows(
        client,
        "blueprint_publications",
        columns="id, project_id, blueprint_id, published_at",
        project_ids=project_ids,
    ):
        pid = str(row["project_id"])
        items.append(
            AgentActivityItem(
                id=f"publication-{row['id']}",
                project_id=UUID(pid),
                project_name=project_names.get(pid, "Project"),
                agent_type="blueprint_review",
                agent_label="Blueprint Governance",
                title="Project blueprint published",
                status="published",
                detail="Published to learner workspace",
                timestamp=row["published_at"],
                link=f"/business/projects/{pid}#blueprint",
            )
        )

    items.sort(key=lambda item: item.timestamp, reverse=True)
    return BusinessAgentActivityResponse(items=items[:limit])


def get_business_reports(
    client: Any,
    *,
    actor_id: str,
    role: str,
) -> BusinessReportsResponse:
    summary = get_workspace_summary(client, actor_id=actor_id, role=role)
    project_ids = [str(project.id) for project in summary.projects]

    simulations = _safe_table_rows(
        client,
        "simulations",
        columns="id, project_id, status",
        project_ids=project_ids,
    )
    sim_ids = [str(row["id"]) for row in simulations]
    sim_by_project: dict[str, list[dict[str, Any]]] = {}
    sim_project_lookup: dict[str, str] = {}
    for row in simulations:
        pid = str(row["project_id"])
        sim_by_project.setdefault(pid, []).append(row)
        sim_project_lookup[str(row["id"])] = pid

    submissions_by_project: dict[str, int] = {}
    total_submissions = 0
    if sim_ids:
        try:
            sub_rows = (
                client.table("submissions")
                .select("id, simulation_id, status")
                .in_("simulation_id", sim_ids)
                .execute()
            ).data or []
            for row in sub_rows:
                total_submissions += 1
                pid = sim_project_lookup.get(str(row.get("simulation_id")))
                if pid:
                    submissions_by_project[pid] = submissions_by_project.get(pid, 0) + 1
        except Exception:
            logger.debug("Optional submissions lookup failed", exc_info=True)

    stage_definitions = [
        ("client_agent", "Client Agent & Brief"),
        ("extraction", "Requirements Extraction"),
        ("analysis", "Requirement Analysis"),
        ("dataset", "Dataset Intelligence"),
        ("planning", "Project Planning"),
        ("blueprint", "Blueprint Generation"),
        ("publication", "Publication"),
    ]
    funnel: list[PipelineFunnelItem] = []
    for key, label in stage_definitions:
        completed_count = sum(
            1 for project in summary.projects
            if getattr(project.workflow_stages, key) == "completed"
        )
        in_progress_count = sum(
            1 for project in summary.projects
            if getattr(project.workflow_stages, key) == "in_progress"
        )
        funnel.append(
            PipelineFunnelItem(
                stage=key,
                label=label,
                completed_count=completed_count,
                in_progress_count=in_progress_count,
            )
        )

    domain_breakdown: dict[str, int] = {}
    project_metrics: list[ProjectEngagementMetric] = []
    total_datasets = 0
    for project in summary.projects:
        domain_breakdown[project.domain] = domain_breakdown.get(project.domain, 0) + 1
        total_datasets += project.dataset_count
        pid = str(project.id)
        proj_sims = sim_by_project.get(pid, [])
        project_metrics.append(
            ProjectEngagementMetric(
                project_id=project.id,
                project_name=project.name,
                status=project.status,
                domain=project.domain,
                learner_simulations=len(proj_sims),
                completed_simulations=sum(1 for sim in proj_sims if sim.get("status") == "completed"),
                submissions_count=submissions_by_project.get(pid, 0),
                dataset_count=project.dataset_count,
                blueprint_version=project.latest_blueprint_version,
            )
        )

    return BusinessReportsResponse(
        totals=summary.totals,
        pipeline_funnel=funnel,
        domain_breakdown=domain_breakdown,
        total_learner_simulations=len(simulations),
        completed_learner_simulations=sum(1 for sim in simulations if sim.get("status") == "completed"),
        total_learner_submissions=total_submissions,
        total_datasets=total_datasets,
        project_metrics=project_metrics,
    )


def update_business_profile(
    client: Any,
    *,
    actor_id: str,
    display_name: str,
) -> UserProfile:
    cleaned = display_name.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Display name cannot be blank",
        )
    response = (
        client.table("users")
        .update({"display_name": cleaned})
        .eq("id", actor_id)
        .select("id, email, display_name, role")
        .execute()
    )
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User profile not found",
        )
    return UserProfile.model_validate(response.data[0])
