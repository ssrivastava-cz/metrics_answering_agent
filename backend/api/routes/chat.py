from fastapi import APIRouter, Depends, HTTPException, status

from backend.api.dependencies import get_manager
from backend.api.schemas.chat import ChatRequest, ChatResponse, RunMetrics
from backend.application.agent_manager import AgentManager
from monitoring import ConversationBusyError

router = APIRouter(prefix="/api", tags=["chat"])


# Sync handler on purpose: agent.invoke is blocking, so FastAPI runs it in
# its thread pool and other conversations are served in parallel.
@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, manager: AgentManager = Depends(get_manager)):
    conversation_id = (
        str(request.conversation_id) if request.conversation_id
        else manager.new_conversation()[0]
    )

    try:
        reply = manager.ask(request.question, conversation_id)
    except ConversationBusyError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(error)) from None

    # An agent/LLM failure is still a recorded run with metrics, so it is
    # returned as status="error" rather than an HTTP error.
    return ChatResponse(
        conversation_id=conversation_id,
        status="error" if reply.error else "success",
        answer=reply.answer,
        error=reply.error,
        metrics=RunMetrics.from_usage(reply.usage),
    )
