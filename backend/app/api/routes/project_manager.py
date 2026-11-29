from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import (
    AuthenticatedSupabaseContext,
    get_authenticated_supabase_context,
    get_current_profile,
)
from app.schemas.auth import UserProfile
from app.schemas.project_manager import (
    ProjectManagerAnswer,
    ProjectManagerContext,
    ProjectManagerQuestion,
)
from app.schemas.project_manager_conversations import (
    ProjectManagerConversation,
    ProjectManagerConversationResult,
    ProjectManagerMessage,
    ProjectManagerMessageCreate,
)
from app.services.project_manager_service import (
    answer_project_manager_question,
    get_project_manager_context,
)
from app.services.project_manager_conversation_service import (
    create_conversation,
    get_conversation,
    list_conversations,
    send_project_manager_exchange,
)


router = APIRouter(prefix="/learner/projects", tags=["project manager agent"])


def _require_learner(profile: UserProfile) -> None:
    if profile.role != "learner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project Manager Agent access is available to learners only",
        )


@router.get("/{project_id}/manager", response_model=ProjectManagerContext)
def read_project_manager_context(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectManagerContext:
    _require_learner(profile)
    return get_project_manager_context(
        context.client,
        learner_id=context.user.id,
        project_id=project_id,
    )


@router.post(
    "/{project_id}/manager/questions",
    response_model=ProjectManagerAnswer,
    summary="Ask a read-only project-management question",
)
def ask_project_manager_question(
    project_id: UUID,
    payload: ProjectManagerQuestion,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectManagerAnswer:
    _require_learner(profile)
    return answer_project_manager_question(
        context.client,
        learner_id=context.user.id,
        project_id=project_id,
        question=payload.question.strip(),
        history=[
            item.model_dump()
            for item in payload.history
        ],
    )


@router.get(
    "/{project_id}/manager/conversations",
    response_model=list[ProjectManagerConversation],
)
def read_project_manager_conversations(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> list[ProjectManagerConversation]:
    _require_learner(profile)
    return [
        ProjectManagerConversation.model_validate(item)
        for item in list_conversations(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
        )
    ]


@router.post(
    "/{project_id}/manager/conversations",
    response_model=ProjectManagerConversation,
    status_code=status.HTTP_201_CREATED,
)
def create_project_manager_conversation(
    project_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectManagerConversation:
    _require_learner(profile)
    return ProjectManagerConversation.model_validate(
        create_conversation(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
        )
    )


@router.get(
    "/{project_id}/manager/conversations/{conversation_id}",
    response_model=ProjectManagerConversationResult,
)
def read_project_manager_conversation(
    project_id: UUID,
    conversation_id: UUID,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectManagerConversationResult:
    _require_learner(profile)
    return ProjectManagerConversationResult.model_validate(
        get_conversation(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            conversation_id=conversation_id,
        )
    )


@router.post(
    "/{project_id}/manager/conversations/{conversation_id}/messages",
    response_model=ProjectManagerMessage,
    status_code=status.HTTP_201_CREATED,
)
def create_project_manager_message(
    project_id: UUID,
    conversation_id: UUID,
    payload: ProjectManagerMessageCreate,
    context: AuthenticatedSupabaseContext = Depends(get_authenticated_supabase_context),
    profile: UserProfile = Depends(get_current_profile),
) -> ProjectManagerMessage:
    _require_learner(profile)
    return ProjectManagerMessage.model_validate(
        send_project_manager_exchange(
            context.client,
            learner_id=context.user.id,
            project_id=project_id,
            conversation_id=conversation_id,
            content=payload.content,
        )
    )
