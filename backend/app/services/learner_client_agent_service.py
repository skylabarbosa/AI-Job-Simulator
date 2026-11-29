from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import ValidationError

from app.prompts.learner_client_agent import (
    LEARNER_CLIENT_SYSTEM_INSTRUCTION,
    build_learner_client_prompt,
)
from app.schemas.learner_client_agent import LearnerClientAnswer
from app.services.llm_provider import (
    LLMConfigurationError,
    LLMProviderError,
    get_llm_provider,
    parse_json,
)


def validate_learner_client_answer(payload: dict[str, Any]) -> LearnerClientAnswer:
    try:
        answer = LearnerClientAnswer.model_validate(payload)
    except ValidationError as error:
        raise LLMProviderError("The AI provider returned an invalid learner client response") from error
    if len(answer.answer.strip()) > 4000:
        raise LLMProviderError("The AI provider response exceeds the message limit")
    if answer.grounding == "not_in_context" and not answer.answer.strip():
        raise LLMProviderError("The AI provider returned an invalid missing-context response")
    return answer


def generate_learner_client_answer(
    *,
    question: str,
    history: list[dict[str, Any]],
    concise_context: dict[str, Any],
    detail_context: dict[str, Any],
) -> tuple[LearnerClientAnswer, str, str]:
    grounding_payload = {
        **concise_context,
        "relevant_detail": detail_context,
    }
    prompt = build_learner_client_prompt(
        question=question,
        history=history,
        grounding_payload=grounding_payload,
    )
    try:
        provider = get_llm_provider()
        llm_response = provider.generate(
            prompt,
            temperature=0.2,
            system_instruction=LEARNER_CLIENT_SYSTEM_INSTRUCTION,
        )
        parsed = parse_json(llm_response.content)
        answer = validate_learner_client_answer(parsed)
        return answer, llm_response.provider, llm_response.model
    except LLMConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The learner client agent provider is not configured",
        ) from error
    except LLMProviderError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The learner client agent provider is unavailable",
        ) from error


def build_learner_client_metadata(
    *,
    answer: LearnerClientAnswer,
    provider: str,
    model: str,
    published: dict[str, Any],
    task_id: UUID | None,
) -> dict[str, Any]:
    return {
        "provider": provider,
        "model": model,
        "persona": "simulated_business_client",
        "grounding": answer.grounding,
        "needs_clarification": answer.needs_clarification,
        "suggested_follow_up_questions": answer.suggested_follow_up_questions,
        "references": answer.references,
        "release_id": str(published["release_id"]),
        "blueprint_id": str(published["id"]),
        "blueprint_version": int(published["blueprint_version"]),
        "content_hash": published.get("content_hash"),
        "task_id": str(task_id) if task_id else None,
    }
