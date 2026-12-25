"""
Owns the single agent instance used by the web API.

Built once at startup from main.build_agent_stack(), so the API reuses
exactly the CLI's database initialization, model, SQL tools, agent,
TrackedAgent and CostTracker. One agent and one InMemorySaver serve
every conversation; conversations are separated by thread_id.
"""

import uuid
from datetime import datetime, timezone

from langchain_core.messages import AIMessage, HumanMessage

from monitoring import AgentReply, CostTracker, RunUsage, TrackedAgent


class AgentManager:

    def __init__(self, tracked_agent: TrackedAgent, cost_tracker: CostTracker, model_name: str):
        self.tracked_agent = tracked_agent
        self.cost_tracker = cost_tracker
        self.model_name = model_name

    @classmethod
    def from_agent_stack(cls) -> "AgentManager":
        from main import build_agent_stack  # project-root main.py

        stack = build_agent_stack()
        return cls(stack.tracked_agent, stack.cost_tracker, stack.model_info.name)

    # ---- commands -------------------------------------------------------

    @staticmethod
    def new_conversation() -> tuple[str, datetime]:
        return str(uuid.uuid4()), datetime.now(timezone.utc)

    def ask(self, question: str, conversation_id: str) -> AgentReply:
        """Raises ConversationBusyError if this conversation is mid-question."""
        return self.tracked_agent.ask(question, conversation_id)

    # ---- queries --------------------------------------------------------

    def runs(self, conversation_id: str) -> list[RunUsage]:
        return self.cost_tracker.get_runs(conversation_id)

    def conversations(self, limit: int = 50) -> list[dict]:
        return self.cost_tracker.list_conversations(limit)

    def history(self, conversation_id: str) -> tuple[bool, list[dict]]:
        """
        Returns (memory_available, messages).

        Answers come from the checkpointer (memory); metrics come from the
        database. Turn N of the conversation is paired with run N, since
        every question goes through TrackedAgent and records exactly one
        run. After a restart memory is empty, so only questions and
        metrics are returned.
        """
        turns = self._turns(self.tracked_agent.messages(conversation_id))
        runs = self.runs(conversation_id)
        memory_available = bool(turns)

        messages = []
        if memory_available:
            for index, (question, answer) in enumerate(turns):
                run = runs[index] if index < len(runs) else None
                messages.append({"role": "user", "content": question})
                messages.append({"role": "assistant", "content": answer, "run": run})
        else:
            for run in runs:
                messages.append({"role": "user", "content": run.question})
                messages.append({"role": "assistant", "content": None, "run": run})

        return memory_available, messages

    @staticmethod
    def _turns(messages) -> list[tuple[str, str | None]]:
        """[(question, final_answer)] from raw LangGraph messages."""
        turns: list[list] = []
        for message in messages:
            if isinstance(message, HumanMessage):
                turns.append([message.text, None])
            elif isinstance(message, AIMessage) and turns and not message.tool_calls:
                if message.text:
                    turns[-1][1] = message.text
        return [(question, answer) for question, answer in turns]
