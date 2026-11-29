from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from postgrest.exceptions import APIError
from postgrest.types import ReturnMethod


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client chat conversation not found")


def _maybe_single(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    data = response.data
    if isinstance(data, list):
        return data[0] if data else None
    return data


def _owned_submission(
    client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    submission_id: UUID,
) -> dict[str, Any]:
    submission = _maybe_single(
        client.table("client_submissions")
        .select("id, project_id, created_by")
        .eq("id", str(submission_id))
        .eq("project_id", str(project_id))
        .eq("created_by", actor_id)
        .maybe_single()
        .execute()
    )
    if not submission:
        raise _not_found()

    project = _maybe_single(
        client.table("projects")
        .select("id, created_by")
        .eq("id", str(project_id))
        .eq("created_by", actor_id)
        .maybe_single()
        .execute()
    )
    if not project:
        raise _not_found()
    return submission


def _get_owned_conversation(client: Any, *, actor_id: str, conversation_id: UUID) -> dict[str, Any]:
    conversation = _maybe_single(
        client.table("client_chat_conversations")
        .select("id, project_id, submission_id, client_id, created_at, updated_at")
        .eq("id", str(conversation_id))
        .eq("client_id", actor_id)
        .maybe_single()
        .execute()
    )
    if not conversation:
        raise _not_found()
    return conversation


def ensure_conversation(
    client: Any,
    *,
    actor_id: str,
    project_id: UUID,
    submission_id: UUID,
) -> dict[str, Any]:
    _owned_submission(
        client,
        actor_id=actor_id,
        project_id=project_id,
        submission_id=submission_id,
    )
    table = client.table("client_chat_conversations")
    existing = _maybe_single(
        table.select("id, project_id, submission_id, client_id, created_at, updated_at")
        .eq("submission_id", str(submission_id))
        .eq("client_id", actor_id)
        .maybe_single()
        .execute()
    )
    if existing:
        return existing

    try:
        response = table.insert({
            "project_id": str(project_id),
            "submission_id": str(submission_id),
            "client_id": actor_id,
        }).execute()
    except APIError as error:
        if error.code != "23505":
            raise
        existing = _maybe_single(
            table.select("id, project_id, submission_id, client_id, created_at, updated_at")
            .eq("submission_id", str(submission_id))
            .eq("client_id", actor_id)
            .maybe_single()
            .execute()
        )
        if existing:
            return existing
        raise

    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create the client chat conversation",
        )
    return response.data[0]


def get_conversation(
    client: Any,
    *,
    actor_id: str,
    conversation_id: UUID,
) -> dict[str, Any]:
    conversation = _get_owned_conversation(
        client,
        actor_id=actor_id,
        conversation_id=conversation_id,
    )
    messages = (
        client.table("client_chat_messages")
        .select(
            "id, conversation_id, sender_id, sender_role, content, "
            "agent_metadata, created_at"
        )
        .eq("conversation_id", str(conversation_id))
        .order("created_at")
        .execute()
        .data
    )
    return {"conversation": conversation, "messages": messages or []}


def send_message(
    client: Any,
    *,
    actor_id: str,
    conversation_id: UUID,
    content: str,
) -> dict[str, Any]:
    _get_owned_conversation(
        client,
        actor_id=actor_id,
        conversation_id=conversation_id,
    )
    response = client.table("client_chat_messages").insert({
        "conversation_id": str(conversation_id),
        "sender_id": actor_id,
        "sender_role": "client",
        "content": content,
    }).execute()
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the client chat message",
        )
    return response.data[0]


def save_assistant_message(
    user_client: Any,
    service_client: Any,
    *,
    actor_id: str,
    conversation_id: UUID,
    content: str,
    agent_metadata: dict[str, Any],
) -> dict[str, Any]:
    message_id = uuid4()
    service_client.table("client_chat_messages").insert({
        "id": str(message_id),
        "conversation_id": str(conversation_id),
        "sender_id": actor_id,
        "sender_role": "assistant",
        "content": content,
        "agent_metadata": agent_metadata,
    }, returning=ReturnMethod.minimal).execute()
    response = (
        user_client.table("client_chat_messages")
        .select(
            "id, conversation_id, sender_id, sender_role, content, "
            "agent_metadata, created_at"
        )
        .eq("id", str(message_id))
        .eq("conversation_id", str(conversation_id))
        .maybe_single()
        .execute()
    )
    saved = _maybe_single(response)
    if not saved:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to save the AI client agent response",
        )
    return saved
