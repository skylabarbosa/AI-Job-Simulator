from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.schemas.auth import UserProfile
from app.schemas.learner_client_agent import (
    LearnerClientContext,
    LearnerClientConversation,
    LearnerClientConversationCreate,
    LearnerClientConversationResult,
    LearnerClientMessage,
    LearnerClientMessageCreate,
)
from app.services.learner_client_conversation_service import (
    create_conversation,
    get_conversation,
    get_learner_client_context,
    list_conversations,
    send_learner_client_exchange,
)


router = APIRouter(prefix="/learner/projects", tags=["learner client agent"])


def _require_learner(profile: UserProfile) -> None:
    if profile.role != "learner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Learner client agent access is available to learners only",
        )


@router.get(
    "/{project_id}/client-agent/context",
    response_model=LearnerClientContext,
)
def read_learner_client_context(
    project_id: UUID,
    release_id: UUID | None = None,
    task_id: UUID | None = None,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> LearnerClientContext:
    _require_learner(profile)
    return LearnerClientContext.model_validate(
        get_learner_client_context(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            release_id=release_id,
            task_id=task_id,
        )
    )


@router.get(
    "/{project_id}/client-agent/conversations",
    response_model=list[LearnerClientConversation],
)
def read_learner_client_conversations(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[LearnerClientConversation]:
    _require_learner(profile)
    return [
        LearnerClientConversation.model_validate(item)
        for item in list_conversations(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
        )
    ]


@router.post(
    "/{project_id}/client-agent/conversations",
    response_model=LearnerClientConversation,
    status_code=status.HTTP_201_CREATED,
)
def create_learner_client_conversation(
    project_id: UUID,
    payload: LearnerClientConversationCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> LearnerClientConversation:
    _require_learner(profile)
    return LearnerClientConversation.model_validate(
        create_conversation(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            release_id=payload.release_id,
            task_id=payload.task_id,
        )
    )


@router.get(
    "/{project_id}/client-agent/conversations/{conversation_id}",
    response_model=LearnerClientConversationResult,
)
def read_learner_client_conversation(
    project_id: UUID,
    conversation_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> LearnerClientConversationResult:
    _require_learner(profile)
    return LearnerClientConversationResult.model_validate(
        get_conversation(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    )


@router.post(
    "/{project_id}/client-agent/conversations/{conversation_id}/messages",
    response_model=LearnerClientMessage,
    status_code=status.HTTP_201_CREATED,
)
def create_learner_client_message(
    project_id: UUID,
    conversation_id: UUID,
    payload: LearnerClientMessageCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> LearnerClientMessage:
    _require_learner(profile)
    return LearnerClientMessage.model_validate(
        send_learner_client_exchange(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            conversation_id=conversation_id,
            content=payload.content,
            release_id=payload.release_id,
            task_id=payload.task_id,
        )
    )
