from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import AuthenticatedSupabaseContext, get_authenticated_supabase_context, get_current_profile
from app.db.client import get_supabase_client
from app.schemas.auth import UserProfile
from app.schemas.client_chat import (
    ClientChatConversation,
    ClientChatConversationCreate,
    ClientChatConversationResult,
    ClientChatMessage,
    ClientChatMessageCreate,
)
from app.services.client_agent_service import respond_to_client_message
from app.services.client_chat_service import ensure_conversation, get_conversation


router = APIRouter(prefix="/client-chat", tags=["client chat"])


def _require_business_client(profile: UserProfile) -> None:
    if profile.role != "business":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Client chat is available to business accounts only",
        )


@router.post(
    "/conversations",
    response_model=ClientChatConversation,
    status_code=status.HTTP_201_CREATED,
)
def create_client_chat_conversation(
    payload: ClientChatConversationCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientChatConversation:
    _require_business_client(profile)
    return ClientChatConversation.model_validate(
        ensure_conversation(
            context.client,
            actor_id=context.user.id,
            project_id=payload.project_id,
            submission_id=payload.submission_id,
        )
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ClientChatConversationResult,
)
def read_client_chat_conversation(
    conversation_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientChatConversationResult:
    _require_business_client(profile)
    return ClientChatConversationResult.model_validate(
        get_conversation(
            context.client,
            actor_id=context.user.id,
            conversation_id=conversation_id,
        )
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ClientChatMessage,
    status_code=status.HTTP_201_CREATED,
)
def create_client_chat_message(
    conversation_id: UUID,
    payload: ClientChatMessageCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ClientChatMessage:
    _require_business_client(profile)
    return ClientChatMessage.model_validate(
        respond_to_client_message(
            context.client,
            get_supabase_client(),
            actor_id=context.user.id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    )
