"""Invoke the agent and record what that single invocation did."""

import threading
import time
from dataclasses import dataclass
from typing import Optional

from monitoring.cost_tracker import CostTracker, RunUsage


class ConversationBusyError(RuntimeError):
    """A question is already being processed for this conversation."""


@dataclass
class AgentReply:
    answer: Optional[str]
    usage: RunUsage
    execution_time: float
    error: Optional[str] = None


class TrackedAgent:
    """
    Wraps a LangGraph agent that uses a checkpointer.

    With a checkpointer, the agent's result holds the *entire*
    conversation, so summing it would re-charge earlier questions on
    every turn. This wrapper records only the messages that were added
    during the current invocation, including partial progress when the
    invocation fails.

    Thread safety: different conversations run in parallel. Two
    questions on the *same* conversation cannot, because both would
    snapshot the same history; the second one raises
    ConversationBusyError instead of corrupting the metrics.
    """

    def __init__(self, agent, cost_tracker: CostTracker, model_info):
        self.agent = agent
        self.cost_tracker = cost_tracker
        self.model_info = model_info
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def ask(self, question: str, conversation_id: str) -> AgentReply:
        lock = self._lock_for(conversation_id)
        if not lock.acquire(blocking=False):
            raise ConversationBusyError(
                f"Conversation {conversation_id} is already processing a question."
            )
        try:
            return self._ask(question, conversation_id)
        finally:
            lock.release()

    def messages(self, conversation_id: str) -> list:
        """Messages held by the checkpointer (empty if unknown/lost)."""
        return self._messages(self._config(conversation_id))

    # ---- internals ------------------------------------------------------

    def _ask(self, question: str, conversation_id: str) -> AgentReply:
        config = self._config(conversation_id)
        history_length = len(self._messages(config))

        start = time.perf_counter()
        error = None
        try:
            self.agent.invoke(
                {"messages": [{"role": "user", "content": question}]},
                config=config,
            )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
        execution_time = time.perf_counter() - start

        new_messages = self._messages(config)[history_length:]

        usage = self.cost_tracker.record_execution(
            conversation_id=conversation_id,
            question=question,
            model_info=self.model_info,
            messages=new_messages,
            execution_time=execution_time,
            status="error" if error else "success",
            error=error,
        )

        # .text flattens content blocks (the Responses API returns a list).
        answer = None if error or not new_messages else new_messages[-1].text
        return AgentReply(answer, usage, execution_time, error)

    def _lock_for(self, conversation_id: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(conversation_id, threading.Lock())

    @staticmethod
    def _config(conversation_id: str) -> dict:
        return {"configurable": {"thread_id": conversation_id}}

    def _messages(self, config) -> list:
        return self.agent.get_state(config).values.get("messages", [])
