from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from backend.api.dependencies import get_manager
from backend.api.schemas.chat import (
    ConversationCreated,
    ConversationHistory,
    ConversationSummary,
    HistoryMessage,
    RunMetrics,
)
from backend.application.agent_manager import AgentManager

router = APIRouter(prefix="/api/conversations", tags=["conversations"])


@router.post("", response_model=ConversationCreated, status_code=status.HTTP_201_CREATED)
def create_conversation(manager: AgentManager = Depends(get_manager)):
    conversation_id, created_at = manager.new_conversation()
    return ConversationCreated(conversation_id=conversation_id, created_at=created_at)


@router.get("", response_model=list[ConversationSummary])
def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    manager: AgentManager = Depends(get_manager),
):
    return [ConversationSummary(**c) for c in manager.conversations(limit)]


@router.get("/{conversation_id}/history", response_model=ConversationHistory)
def conversation_history(conversation_id: UUID, manager: AgentManager = Depends(get_manager)):
    memory_available, messages = manager.history(str(conversation_id))
    return ConversationHistory(
        conversation_id=str(conversation_id),
        memory_available=memory_available,
        messages=[
            HistoryMessage(
                role=m["role"],
                content=m["content"],
                metrics=RunMetrics.from_usage(m["run"]) if m.get("run") else None,
            )
            for m in messages
        ],
    )


@router.get("/{conversation_id}/runs", response_model=list[RunMetrics])
def conversation_runs(conversation_id: UUID, manager: AgentManager = Depends(get_manager)):
    return [RunMetrics.from_usage(run) for run in manager.runs(str(conversation_id))]
