from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from postgrest.exceptions import APIError

from app.services.learner_client_agent_context import (
    build_concise_learner_client_context,
    build_relevant_detail_context,
    resolve_active_project_release,
    resolve_project_task,
)
from app.services.learner_client_agent_service import (
    build_learner_client_metadata,
    generate_learner_client_answer,
)


MAX_HISTORY_MESSAGES = 12


def _maybe_single(response: Any) -> dict[str, Any] | None:
    data = getattr(response, "data", response)
    if isinstance(data, list):
        return data[0] if data else None
    return data if isinstance(data, dict) else None


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Learner client conversation not found",
    )


def get_learner_client_context(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    release_id: UUID | None = None,
    task_id: UUID | None = None,
) -> dict[str, Any]:
    project, published, content = resolve_active_project_release(
        client,
        project_id=project_id,
        release_id=release_id,
    )
    active_release_id = UUID(str(published["release_id"]))
    runtime_task = resolve_project_task(
        client,
        project_id=project_id,
        release_id=active_release_id,
        task_id=task_id,
    )
    return build_concise_learner_client_context(
        project=project,
        published=published,
        content=content,
        release_id=active_release_id,
        runtime_task=runtime_task,
    )["project"]


def list_conversations(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
) -> list[dict[str, Any]]:
    resolve_active_project_release(client, project_id=project_id)
    return (
        client.table("learner_client_conversations")
        .select(
            "id, learner_id, project_id, release_id, blueprint_id, "
            "blueprint_version, task_id, status, title, created_at, updated_at, archived_at"
        )
        .eq("learner_id", learner_id)
        .eq("project_id", str(project_id))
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
    release_id: UUID,
    task_id: UUID | None = None,
) -> dict[str, Any]:
    project, published, content = resolve_active_project_release(
        client,
        project_id=project_id,
        release_id=release_id,
    )
    active_release_id = UUID(str(published["release_id"]))
    runtime_task = resolve_project_task(
        client,
        project_id=project_id,
        release_id=active_release_id,
        task_id=task_id,
    )
    if runtime_task:
        blueprint_task_exists = any(
            str(item.id) == str(runtime_task.get("source_blueprint_task_id"))
            for item in content.tasks
        )
        if not blueprint_task_exists:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The task is not part of the published blueprint",
            )
    response = client.table("learner_client_conversations").insert({
        "learner_id": learner_id,
        "project_id": str(project_id),
        "release_id": str(active_release_id),
        "blueprint_id": str(published["id"]),
        "blueprint_version": int(published["blueprint_version"]),
        "task_id": str(task_id) if task_id else None,
        "status": "active",
    }).execute()
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create the learner client conversation",
        )
    return response.data[0]


def _get_owned_conversation(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
) -> dict[str, Any]:
    conversation = _maybe_single(
        client.table("learner_client_conversations")
        .select(
            "id, learner_id, project_id, release_id, blueprint_id, "
            "blueprint_version, task_id, status, title, created_at, updated_at, archived_at"
        )
        .eq("id", str(conversation_id))
        .eq("learner_id", learner_id)
        .eq("project_id", str(project_id))
        .maybe_single()
        .execute()
    )
    if not conversation:
        raise _not_found()
    return conversation


def get_conversation(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
) -> dict[str, Any]:
    resolve_active_project_release(client, project_id=project_id)
    conversation = _get_owned_conversation(
        client,
        learner_id=learner_id,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    messages = (
        client.table("learner_client_messages")
        .select(
            "id, conversation_id, learner_id, project_id, release_id, task_id, "
            "sender_id, sender_role, content, metadata, created_at"
        )
        .eq("conversation_id", str(conversation_id))
        .eq("learner_id", learner_id)
        .eq("project_id", str(project_id))
        .order("created_at")
        .execute()
        .data
        or []
    )
    return {"conversation": conversation, "messages": messages}


def send_learner_client_exchange(
    client: Any,
    *,
    learner_id: str,
    project_id: UUID,
    conversation_id: UUID,
    content: str,
    release_id: UUID,
    task_id: UUID | None = None,
) -> dict[str, Any]:
    conversation = _get_owned_conversation(
        client,
        learner_id=learner_id,
        project_id=project_id,
        conversation_id=conversation_id,
    )
    if conversation.get("status") != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Historical learner client conversations cannot receive new messages",
        )
    if str(conversation["release_id"]) != str(release_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The supplied release is not bound to this conversation",
        )
    conversation_task_id = str(conversation["task_id"]) if conversation.get("task_id") else None
    supplied_task_id = str(task_id) if task_id else None
    if conversation_task_id != supplied_task_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The supplied task is not bound to this conversation",
        )

    project, published, content_model = resolve_active_project_release(
        client,
        project_id=project_id,
        release_id=release_id,
    )
    if str(conversation["blueprint_id"]) != str(published["id"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The conversation blueprint is no longer the active published blueprint",
        )
    runtime_task = resolve_project_task(
        client,
        project_id=project_id,
        release_id=release_id,
        task_id=task_id,
    )
    concise = build_concise_learner_client_context(
        project=project,
        published=published,
        content=content_model,
        release_id=release_id,
        runtime_task=runtime_task,
    )
    detail = build_relevant_detail_context(
        client=client,
        learner_id=learner_id,
        question=content,
        project_id=project_id,
        release_id=release_id,
        runtime_task=runtime_task,
        content=content_model,
    )

    saved_messages = (
        client.table("learner_client_messages")
        .select("sender_role, content")
        .eq("conversation_id", str(conversation_id))
        .eq("learner_id", learner_id)
        .order("created_at", desc=True)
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

    answer, provider, model = generate_learner_client_answer(
        question=content,
        history=history,
        concise_context=concise,
        detail_context=detail,
    )
    metadata = build_learner_client_metadata(
        answer=answer,
        provider=provider,
        model=model,
        published=published,
        task_id=task_id,
    )
    try:
        response = client.rpc(
            "save_learner_client_exchange",
            {
                "p_conversation_id": str(conversation_id),
                "p_project_id": str(project_id),
                "p_release_id": str(release_id),
                "p_blueprint_id": str(published["id"]),
                "p_learner_id": learner_id,
                "p_task_id": str(task_id) if task_id else None,
                "p_user_content": content,
                "p_assistant_content": answer.answer,
                "p_assistant_metadata": metadata,
            },
        ).execute()
    except APIError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The learner client exchange could not be saved safely",
        ) from error
    assistant_message = response.data
    if isinstance(assistant_message, list):
        assistant_message = assistant_message[0] if assistant_message else None
    if not isinstance(assistant_message, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to save the learner client response",
        )
    return assistant_message
