"""Request/response models for the web API."""

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AgentAction(BaseModel):
    """
    One tool call. Tool *output* is deliberately never returned: query
    results and schema samples can contain patient-level data. Only its
    size is exposed.
    """

    tool_call_id: Optional[str]
    action_name: str
    action_input: Optional[str] = Field(description="JSON arguments, e.g. the SQL query")
    action_status: Literal["success", "error", "no_result"]
    output_chars: Optional[int] = Field(description="Size of the tool output; content is withheld")


class RunMetrics(BaseModel):
    run_id: str
    conversation_id: str
    question: str
    status: Literal["success", "error"]
    error: Optional[str]
    llm_calls: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    total_tokens: int
    input_cost: Optional[float] = Field(description="USD; null when usage is incomplete")
    output_cost: Optional[float]
    total_cost: Optional[float]
    usage_complete: bool
    execution_time: float = Field(description="Seconds")
    tool_calls: int
    created_at: Optional[datetime]
    agent_actions: list[AgentAction]

    @classmethod
    def from_usage(cls, usage) -> "RunMetrics":
        return cls(
            run_id=usage.run_id,
            conversation_id=usage.conversation_id,
            question=usage.question,
            status=usage.status,
            error=usage.error,
            llm_calls=usage.llm_calls,
            input_tokens=usage.input_tokens,
            cached_input_tokens=usage.cached_input_tokens,
            output_tokens=usage.output_tokens,
            total_tokens=usage.total_tokens,
            input_cost=usage.input_cost,
            output_cost=usage.output_cost,
            total_cost=usage.total_cost,
            usage_complete=usage.usage_complete,
            execution_time=usage.execution_time,
            tool_calls=usage.actions_count,
            created_at=usage.created_at,
            agent_actions=[AgentAction(**a) for a in usage.actions],
        )


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    conversation_id: Optional[UUID] = Field(
        default=None, description="Omit to start a new conversation"
    )

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()


class ChatResponse(BaseModel):
    conversation_id: str
    status: Literal["success", "error"]
    answer: Optional[str]
    error: Optional[str] = Field(description="Agent/LLM error for this question, if any")
    metrics: RunMetrics


class ConversationCreated(BaseModel):
    conversation_id: str
    created_at: datetime


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    runs: int
    total_cost: Optional[float]
    started_at: Optional[datetime]
    last_activity: Optional[datetime]


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Optional[str] = Field(description="null if the answer is no longer in memory")
    metrics: Optional[RunMetrics] = None


class ConversationHistory(BaseModel):
    conversation_id: str
    memory_available: bool = Field(
        description="False when the agent's in-memory context was lost (e.g. backend "
                    "restart). Questions/metrics come from the database; answers and "
                    "context do not survive a restart."
    )
    messages: list[HistoryMessage]


class HealthResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    agent_ready: bool
    model: Optional[str]
    detail: Optional[str] = None
