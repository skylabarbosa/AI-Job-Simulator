from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
)

from app.prompts.client_agent import (
    CLIENT_AGENT_SYSTEM_INSTRUCTION,
    build_client_agent_prompt,
)
from app.schemas.requirement_analysis import ClarificationResponseRequest
from app.services.client_chat_service import (
    get_conversation,
    save_assistant_message,
    send_message,
)
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    get_llm_provider,
    parse_json,
)
from app.services.requirement_analysis_service import (
    start_requirement_analysis,
    submit_clarification_response,
)
from app.services.requirement_extraction_service import start_extraction
from app.services.project_plan_generation_service import generate_project_plan
from app.services.project_blueprint_service import (
    generate_project_blueprint,
    list_project_blueprints,
)
from app.services.blueprint_review_service import create_revision_request
from app.schemas.project_blueprints import (
    BlueprintRevisionChanges,
    BlueprintRevisionRequestCreate,
    ProjectBlueprintGenerateRequest,
)
from app.schemas.project_planning import ProjectPlanGenerationRequest


MAX_AGENT_CONTEXT_CHARS = 24_000


class _ConfirmedInformation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: UUID
    statement: str = Field(
        min_length=1,
        max_length=1_000,
        validation_alias=AliasChoices("statement", "item"),
    )
    evidence_quote: str = Field(
        min_length=1,
        max_length=2_000,
        validation_alias=AliasChoices("evidence_quote", "evidence"),
    )


class _ClientAgentTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reply: str = Field(min_length=1, max_length=3_000)
    confirmed_information: list[_ConfirmedInformation] = Field(max_length=20)
    ai_suggestions: list[str] = Field(max_length=10)
    assumptions: list[str] = Field(max_length=10)
    answered_clarification_question_id: UUID | None
    answer_evidence: str | None = Field(max_length=2_000)
    clarification_question_id: UUID | None
    workflow_action: str = Field(default="continue", max_length=40)
    revision_sections: list[str] = Field(default_factory=list, max_length=11)
    revision_details: str | None = Field(default=None, max_length=5_000)

    @field_validator("reply")
    @classmethod
    def require_non_whitespace_reply(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("The AI client agent reply cannot be blank")
        return trimmed


def _bounded_history(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    total_chars = 0
    for message in reversed(messages):
        content = str(message.get("content") or "")
        if total_chars + len(content) > MAX_AGENT_CONTEXT_CHARS:
            break
        selected.append(message)
        total_chars += len(content)
    return list(reversed(selected))


def _latest_submission_version(
    user_client: Any,
    *,
    submission_id: str,
) -> dict[str, Any]:
    versions = (
        user_client.table("client_submission_versions")
        .select("id, version")
        .eq("submission_id", submission_id)
        .order("version", desc=True)
        .limit(1)
        .execute()
    ).data or []
    if not versions:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The client submission has no version to analyze",
        )
    return versions[0]


def _analysis_questions(analysis: dict[str, Any]) -> dict[str, dict[str, Any]]:
    questions: dict[str, dict[str, Any]] = {}
    for finding in analysis.get("findings", []):
        question = finding.get("question")
        if question and question.get("status") == "awaiting_answer":
            questions[str(question["id"])] = question
    return questions


def _prior_assistant_questions(
    user_client: Any,
    messages: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    questions: dict[str, dict[str, Any]] = {}
    seen_question_ids: set[str] = set()
    for message in messages:
        if message.get("sender_role") != "assistant":
            continue
        metadata = message.get("agent_metadata") or {}
        question_id = metadata.get("clarification_question_id")
        question_text = metadata.get("clarification_question")
        question_id = str(question_id) if question_id else ""
        if not question_id or not question_text or question_id in seen_question_ids:
            continue
        seen_question_ids.add(question_id)
        question_response = (
            user_client.table("requirement_clarification_questions")
            .select("id, status")
            .eq("id", question_id)
            .maybe_single()
            .execute()
        )
        question = question_response.data if question_response else None
        if question and question.get("status") == "awaiting_answer":
            questions[question_id] = {
                "id": question_id,
                "question": str(question_text),
            }
    return questions


def _validate_turn_evidence(
    turn: _ClientAgentTurn,
    *,
    current_message: dict[str, Any],
    client_messages: list[dict[str, Any]],
    questions: dict[str, dict[str, Any]],
) -> None:
    messages_by_id = {str(item["id"]): item for item in client_messages}
    for fact in turn.confirmed_information:
        source = messages_by_id.get(str(fact.message_id))
        if not source or fact.evidence_quote not in str(source.get("content") or ""):
            raise LLMProviderError(
                "The AI provider returned client information without matching conversation evidence"
            )

    if (
        (turn.answered_clarification_question_id is None)
        != (turn.answer_evidence is None)
    ):
        raise LLMProviderError(
            "The AI provider returned an incomplete clarification response"
        )
    if turn.answered_clarification_question_id is not None:
        if str(turn.answered_clarification_question_id) not in questions:
            raise LLMProviderError(
                "The AI provider referenced an unknown clarification question"
            )
        if turn.answer_evidence not in str(current_message.get("content") or ""):
            raise LLMProviderError(
                "The AI provider returned a clarification answer without matching client evidence"
            )
    if (
        turn.clarification_question_id is not None
        and str(turn.clarification_question_id) not in questions
    ):
        raise LLMProviderError(
            "The AI provider selected an unavailable clarification question"
        )


def _requirements_are_complete(analysis: dict[str, Any]) -> bool:
    findings = analysis.get("findings") or []
    for finding in findings:
        question = finding.get("question")
        if question and question.get("status") == "awaiting_answer":
            return False
        if (
            finding.get("severity") == "critical"
            and str(finding.get("category") or "") in {
                "missing_information",
                "unresolved_critical_requirement",
            }
        ):
            return False
    return True


def _run_planning_blueprint_workflow(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    conversation: dict[str, Any],
    submission_id: UUID,
    version_id: UUID,
    extraction_run_id: UUID,
    analysis_run_id: UUID,
) -> dict[str, Any]:
    workflow: dict[str, Any] = {
        "status": "not_started",
        "plan_id": None,
        "plan_status": None,
        "blueprint_id": None,
        "blueprint_version": None,
        "content_hash": None,
        "traceability": {
            "submission_id": str(submission_id),
            "submission_version_id": str(version_id),
            "extraction_run_id": str(extraction_run_id),
            "analysis_run_id": str(analysis_run_id),
        },
    }
    try:
        plan_request = ProjectPlanGenerationRequest(
            idempotency_key=f"phase9c-plan-{uuid4()}",
        )
        plan = generate_project_plan(
            user_client,
            service_client,
            actor_id=actor_id,
            submission_id=submission_id,
            version_id=version_id,
            extraction_run_id=extraction_run_id,
            analysis_run_id=analysis_run_id,
            request=plan_request,
        )
        workflow["status"] = "planned"
        workflow["plan_id"] = str(plan["id"])
        workflow["plan_status"] = plan.get("lifecycle_status")
        if plan.get("lifecycle_status") != "validated":
            workflow["status"] = "plan_validation_failed"
            workflow["validation_findings"] = plan.get("findings", [])
            return workflow

        blueprint = generate_project_blueprint(
            user_client,
            service_client,
            actor_id=actor_id,
            project_id=UUID(str(conversation["project_id"])),
            plan_id=UUID(str(plan["id"])),
            request=ProjectBlueprintGenerateRequest(
                idempotency_key=f"phase9c-blueprint-{uuid4()}",
            ),
        )
        workflow["status"] = "blueprint_ready_for_review"
        workflow["blueprint_id"] = str(blueprint["id"])
        workflow["blueprint_version"] = blueprint.get("blueprint_version")
        workflow["content_hash"] = blueprint.get("content_hash")
        workflow["blueprint_validation_status"] = blueprint.get("validation_status")
        if blueprint.get("validation_status") != "valid":
            workflow["status"] = "blueprint_validation_failed"
    except HTTPException as error:
        workflow["status"] = "blocked"
        workflow["error"] = str(error.detail)
    except Exception as error:
        workflow["status"] = "blocked"
        workflow["error"] = str(error)
    return workflow


def respond_to_client_message(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    conversation_id: UUID,
    content: str,
) -> dict[str, Any]:
    conversation_state = get_conversation(
        user_client,
        actor_id=actor_id,
        conversation_id=conversation_id,
    )
    conversation = conversation_state["conversation"]
    client_message = send_message(
        user_client,
        actor_id=actor_id,
        conversation_id=conversation_id,
        content=content,
    )
    history = [*conversation_state["messages"], client_message]
    bounded_history = _bounded_history(history)
    client_messages = [
        message for message in bounded_history
        if message.get("sender_role") == "client"
    ]
    additional_sources = [
        {
            "source_type": "field",
            "source_reference": f"client_chat_message:{message['id']}",
            "text": str(message["content"]),
        }
        for message in client_messages
    ]
    version = _latest_submission_version(
        user_client,
        submission_id=str(conversation["submission_id"]),
    )
    extraction = start_extraction(
        user_client,
        service_client,
        actor_id=actor_id,
        submission_id=UUID(str(conversation["submission_id"])),
        version_id=UUID(str(version["id"])),
        force_new=True,
        additional_sources=additional_sources,
    )
    if extraction.get("extraction_status") != "completed" or not extraction.get("output"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=extraction.get("error_message") or "Requirement extraction did not complete",
        )
    analysis = start_requirement_analysis(
        user_client,
        service_client,
        actor_id=actor_id,
        submission_id=UUID(str(conversation["submission_id"])),
        version_id=UUID(str(version["id"])),
        extraction_run_id=UUID(str(extraction["id"])),
    )
    if analysis.get("analysis_status") != "completed":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=analysis.get("error_message") or "Requirement analysis did not complete",
        )

    questions = _analysis_questions(analysis)
    questions.update(_prior_assistant_questions(user_client, bounded_history))
    findings = [
        {
            "category": finding.get("category"),
            "description": finding.get("description"),
            "severity": finding.get("severity"),
            "question": finding.get("question"),
        }
        for finding in analysis.get("findings", [])
    ]
    try:
        provider = get_llm_provider()
        response = provider.generate(
            build_client_agent_prompt(
                conversation=bounded_history,
                extraction=extraction["output"],
                findings=findings,
                clarification_questions=list(questions.values()),
            ),
            temperature=0.2,
            system_instruction=CLIENT_AGENT_SYSTEM_INSTRUCTION,
        )
        turn = _ClientAgentTurn.model_validate(parse_json(response.content))
    except ValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The AI client agent returned incomplete or invalid structured output",
        ) from error
    except (LLMConfigurationError, LLMProviderError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error

    try:
        _validate_turn_evidence(
            turn,
            current_message=client_message,
            client_messages=client_messages,
            questions=questions,
        )
    except LLMProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    if turn.answered_clarification_question_id is not None:
        question = user_client.table("requirement_clarification_questions").select(
            "id, status"
        ).eq(
            "id", str(turn.answered_clarification_question_id)
        ).maybe_single().execute()
        question_row = question.data if question else None
        if not question_row or question_row.get("status") != "awaiting_answer":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The clarification question has already been answered",
            )
        submit_clarification_response(
            user_client,
            actor_id=actor_id,
            question_id=turn.answered_clarification_question_id,
            payload=ClarificationResponseRequest(
                request_id=uuid4(),
                response_text=turn.answer_evidence or "",
            ),
        )

    clarification_question = None
    if turn.clarification_question_id is not None:
        clarification_question = questions[str(turn.clarification_question_id)]
    reply = turn.reply.strip()
    if clarification_question:
        question_text = str(clarification_question["question"]).strip()
        if question_text not in reply:
            reply = f"{reply}\n\n{question_text}"

    workflow = {
        "status": "requirements_incomplete",
        "plan_id": None,
        "plan_status": None,
        "blueprint_id": None,
        "blueprint_version": None,
        "content_hash": None,
        "revision_request_id": None,
    }
    if turn.workflow_action == "request_revision":
        try:
            versions = list_project_blueprints(
                user_client,
                actor_id=actor_id,
                project_id=UUID(str(conversation["project_id"])),
            )
            if not versions:
                workflow["status"] = "revision_blocked"
                workflow["error"] = "No immutable blueprint exists to revise"
            else:
                blueprint = versions[0]
                sections = [
                    item for item in turn.revision_sections
                    if item in {
                        "project_overview", "objectives", "scope", "requirements",
                        "modules", "tasks", "dependencies", "deliverables",
                        "acceptance_criteria", "assumptions", "constraints",
                    }
                ]
                if not sections:
                    sections = ["tasks"]
                proposed_requirement_change = bool(
                    {"scope", "requirements", "objectives"} & set(sections)
                )
                request = BlueprintRevisionRequestCreate(
                    requested_changes=BlueprintRevisionChanges(
                        sections=sections,
                        task_ids=[],
                        details=turn.revision_details or content.strip(),
                    ),
                    comments=None,
                    proposed_requirement_change=proposed_requirement_change,
                    idempotency_key=f"phase9c-revision-{uuid4()}",
                )
                revision = create_revision_request(
                    user_client,
                    actor_id=actor_id,
                    project_id=UUID(str(conversation["project_id"])),
                    blueprint_id=UUID(str(blueprint["id"])),
                    request=request,
                )
                workflow["status"] = "revision_requested"
                workflow["revision_request_id"] = str(revision["id"])
                workflow["blueprint_id"] = str(blueprint["id"])
                workflow["blueprint_version"] = blueprint.get("blueprint_version")
        except HTTPException as error:
            workflow["status"] = "revision_blocked"
            workflow["error"] = str(error.detail)
        except Exception as error:
            workflow["status"] = "revision_blocked"
            workflow["error"] = str(error)
    elif _requirements_are_complete(analysis):
        workflow = _run_planning_blueprint_workflow(
            user_client,
            service_client,
            actor_id=actor_id,
            conversation=conversation,
            submission_id=UUID(str(conversation["submission_id"])),
            version_id=UUID(str(version["id"])),
            extraction_run_id=UUID(str(extraction["id"])),
            analysis_run_id=UUID(str(analysis["id"])),
        )

    metadata = {
        "confirmed_information": [
            {
                "statement": fact.statement,
                "evidence_text": fact.evidence_quote,
                "source_reference": f"client_chat_message:{fact.message_id}",
                "provenance": "client_stated",
            }
            for fact in turn.confirmed_information
        ],
        "ai_suggestions": [
            {"text": item, "provenance": "ai_inferred"}
            for item in turn.ai_suggestions
        ],
        "assumptions": [
            {"text": item, "provenance": "ai_inferred"}
            for item in turn.assumptions
        ],
        "extraction_run_id": extraction["id"],
        "analysis_run_id": analysis["id"],
        "answered_clarification_question_id": (
            str(turn.answered_clarification_question_id)
            if turn.answered_clarification_question_id else None
        ),
        "clarification_question_id": (
            str(turn.clarification_question_id)
            if turn.clarification_question_id else None
        ),
        "clarification_question": (
            clarification_question["question"] if clarification_question else None
        ),
        "workflow": workflow,
    }
    return save_assistant_message(
        user_client,
        service_client,
        actor_id=actor_id,
        conversation_id=conversation_id,
        content=reply,
        agent_metadata=metadata,
    )
