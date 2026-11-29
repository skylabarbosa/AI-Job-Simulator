from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.db.client import get_supabase_client
from app.services.project_manager_service import (
    answer_project_manager_question_for_context,
    build_conversation_assistant_metadata,
    get_project_manager_context,
)
from app.services.runtime_access import require_active_published_project


MAX_HISTORY_MESSAGES = 12


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Project Manager conversation not found",
    )


def _maybe_single(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    data = response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _require_project_membership(client: Any, *, project_id: UUID) -> None:
    project = require_active_published_project(client, project_id)
    if not project.get("published_release_id"):
        raise _not_found()


def _get_owned_conversation(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
) -> dict[str, Any]:
    conversation = _maybe_single(
        client.table("project_manager_conversations")
        .select("id, project_id, learner_id, title, created_at, updated_at")
        .eq("id", str(conversation_id))
        .eq("project_id", str(project_id))
        .eq("learner_id", learner_id)
        .maybe_single()
        .execute()
    )
    if not conversation:
        raise _not_found()
    return conversation


def list_conversations(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
) -> list[dict[str, Any]]:
    _require_project_membership(client, project_id=project_id)
    return (
        client.table("project_manager_conversations")
        .select("id, project_id, learner_id, title, created_at, updated_at")
        .eq("project_id", str(project_id))
        .eq("learner_id", learner_id)
        .order("updated_at", desc=True)
        .execute()
        .data
        or []
    )


def create_conversation(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
) -> dict[str, Any]:
    _require_project_membership(client, project_id=project_id)
    response = client.table("project_manager_conversations").insert({
        "project_id": str(project_id),
        "learner_id": learner_id,
    }).execute()
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create the Project Manager conversation",
        )
    return response.data[0]


def get_conversation(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
) -> dict[str, Any]:
    _require_project_membership(client, project_id=project_id)
    conversation = _get_owned_conversation(
        client,
        learner_id=learner_id,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    messages = (
        client.table("project_manager_messages")
        .select(
            "id, conversation_id, sender_id, sender_role, content, metadata, created_at"
        )
        .eq("conversation_id", str(conversation_id))
        .order("created_at")
        .execute()
        .data
        or []
    )
    return {"conversation": conversation, "messages": messages}


def send_message(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
    content: str,
) -> dict[str, Any]:
    _require_project_membership(client, project_id=project_id)
    _get_owned_conversation(
        client,
        learner_id=learner_id,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    response = client.table("project_manager_messages").insert({
        "conversation_id": str(conversation_id),
        "learner_id": learner_id,
        "sender_id": learner_id,
        "sender_role": "learner",
        "content": content,
    }).execute()
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the Project Manager message",
        )
    return response.data[0]


def send_project_manager_exchange(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
    content: str,
) -> dict[str, Any]:
    _require_project_membership(client, project_id=project_id)
    _get_owned_conversation(
        client,
        learner_id=learner_id,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    saved_messages = (
        client.table("project_manager_messages")
        .select("id, sender_role, content")
        .eq("conversation_id", str(conversation_id))
        .order("created_at", desc=True)
        .order("id", desc=True)
        .limit(MAX_HISTORY_MESSAGES)
        .execute()
        .data
        or []
    )
    history = [
        {
            "role": "assistant" if message["sender_role"] == "assistant" else "user",
            "content": str(message["content"]),
        }
        for message in reversed(saved_messages)
    ]
    project_context = get_project_manager_context(
        client,
        learner_id=learner_id,
        project_id=project_id,
    )
    answer = answer_project_manager_question_for_context(
        context=project_context,
        question=content,
        history=history,
    )
    metadata = build_conversation_assistant_metadata(
        context=project_context,
        answer=answer,
    )
    try:
        response = get_supabase_client().rpc(
            "save_project_manager_exchange",
            {
                "p_conversation_id": str(conversation_id),
                "p_project_id": str(project_id),
                "p_release_id": str(project_context.release_id),
                "p_learner_id": learner_id,
                "p_user_content": content,
                "p_assistant_content": answer.answer,
                "p_assistant_metadata": metadata,
            },
        ).execute()
    except APIError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The Project Manager exchange could not be saved safely. Please retry.",
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Secure Project Manager conversation persistence is not configured",
        ) from error
    assistant_message = response.data
    if isinstance(assistant_message, list):
        assistant_message = assistant_message[0] if assistant_message else None
    if not isinstance(assistant_message, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the Project Manager response",
        )
    return assistant_message
