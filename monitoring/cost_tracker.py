"""
Persist token usage, cost and tool actions for each agent run.

One user question = one row in `agent_runs` and zero or more rows in
`agent_actions`. Stored in the application database through the same
SQLAlchemy engine; the tables are created on first use.
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Sequence

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, MetaData, String,
    Table, Text, func, select,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

agent_runs = Table(
    "agent_runs", metadata,
    Column("run_id", String(36), primary_key=True),
    Column("conversation_id", String(64), nullable=False, index=True),
    Column("question", Text, nullable=False),
    Column("model_name", String(100), nullable=False),
    Column("status", String(16), nullable=False),          # success | error
    Column("error", Text),
    Column("llm_calls", Integer, nullable=False),
    Column("llm_calls_missing_usage", Integer, nullable=False),
    Column("usage_complete", Boolean, nullable=False),
    Column("input_tokens", Integer, nullable=False),
    Column("cached_input_tokens", Integer, nullable=False),
    Column("output_tokens", Integer, nullable=False),
    Column("total_tokens", Integer, nullable=False),
    # Costs are NULL when usage is incomplete, so a missing number is
    # never mistaken for a real (lower) cost.
    Column("input_cost", Float),
    Column("output_cost", Float),
    Column("total_cost", Float),
    Column("execution_time", Float, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

agent_actions = Table(
    "agent_actions", metadata,
    Column("action_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", String(36), ForeignKey("agent_runs.run_id"), nullable=False, index=True),
    Column("conversation_id", String(64), nullable=False, index=True),
    Column("tool_call_id", String(100)),
    Column("action_name", String(100), nullable=False),
    Column("action_input", Text),                          # JSON arguments (e.g. the SQL)
    Column("action_status", String(16), nullable=False),   # success | error | no_result
    Column("action_output", Text),                         # only if store_outputs=True
    Column("output_chars", Integer),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

TRACKING_TABLES = [agent_runs.name, agent_actions.name]


@dataclass
class RunUsage:
    run_id: str
    llm_calls: int
    llm_calls_missing_usage: int
    input_tokens: int
    cached_input_tokens: int
    output_tokens: int
    input_cost: Optional[float]
    output_cost: Optional[float]
    total_cost: Optional[float]
    actions_count: int
    conversation_id: str = ""
    question: str = ""
    status: str = "success"
    error: Optional[str] = None
    execution_time: float = 0.0
    created_at: Optional[datetime] = None
    actions: list[dict] = field(default_factory=list)

    @property
    def usage_complete(self) -> bool:
        return self.llm_calls_missing_usage == 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class CostTracker:
    """
    Records one agent run from the messages that run produced.

    `messages` must be only the messages added by this run, not the
    whole conversation history (see TrackedAgent).

    store_outputs: tool results can contain row-level (patient) data,
    so by default only their size is stored. Set True to store the
    text, truncated to max_output_chars.
    """

    def __init__(self, engine: Engine, store_outputs: bool = False, max_output_chars: int = 2000):
        self.engine = engine
        self.store_outputs = store_outputs
        self.max_output_chars = max_output_chars
        metadata.create_all(engine)

    def record_execution(
        self,
        conversation_id: str,
        question: str,
        model_info,
        messages: Sequence[BaseMessage],
        execution_time: float,
        status: str = "success",
        error: Optional[str] = None,
    ) -> RunUsage:
        run_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        usage = self._aggregate_usage(messages)
        costs = self._calculate_costs(model_info, usage)
        actions = self._extract_actions(messages, run_id, conversation_id, now)

        with self.engine.begin() as connection:
            connection.execute(agent_runs.insert(), {
                "run_id": run_id,
                "conversation_id": conversation_id,
                "question": question,
                "model_name": model_info.name,
                "status": status,
                "error": error,
                "llm_calls": usage["llm_calls"],
                "llm_calls_missing_usage": usage["missing"],
                "usage_complete": usage["missing"] == 0,
                "input_tokens": usage["input"],
                "cached_input_tokens": usage["cached"],
                "output_tokens": usage["output"],
                "total_tokens": usage["input"] + usage["output"],
                **costs,
                "execution_time": execution_time,
                "created_at": now,
            })
            if actions:
                connection.execute(agent_actions.insert(), actions)

        return RunUsage(
            run_id=run_id,
            llm_calls=usage["llm_calls"],
            llm_calls_missing_usage=usage["missing"],
            input_tokens=usage["input"],
            cached_input_tokens=usage["cached"],
            output_tokens=usage["output"],
            actions_count=len(actions),
            conversation_id=conversation_id,
            question=question,
            status=status,
            error=error,
            execution_time=execution_time,
            created_at=now,
            actions=[self._public_action(a) for a in actions],
            **costs,
        )

    # ---- queries ----------------------------------------------------------

    def get_runs(self, conversation_id: str) -> list[RunUsage]:
        """All recorded runs of a conversation, oldest first, with actions."""

        with self.engine.connect() as connection:
            runs = connection.execute(
                select(agent_runs)
                .where(agent_runs.c.conversation_id == conversation_id)
                .order_by(agent_runs.c.created_at)
            ).mappings().all()
            actions = connection.execute(
                select(agent_actions)
                .where(agent_actions.c.conversation_id == conversation_id)
                .order_by(agent_actions.c.action_id)
            ).mappings().all()

        actions_by_run: dict[str, list[dict]] = {}
        for action in actions:
            actions_by_run.setdefault(action["run_id"], []).append(self._public_action(action))

        return [
            RunUsage(
                run_id=run["run_id"],
                llm_calls=run["llm_calls"],
                llm_calls_missing_usage=run["llm_calls_missing_usage"],
                input_tokens=run["input_tokens"],
                cached_input_tokens=run["cached_input_tokens"],
                output_tokens=run["output_tokens"],
                input_cost=run["input_cost"],
                output_cost=run["output_cost"],
                total_cost=run["total_cost"],
                actions_count=len(actions_by_run.get(run["run_id"], [])),
                conversation_id=run["conversation_id"],
                question=run["question"],
                status=run["status"],
                error=run["error"],
                execution_time=run["execution_time"],
                created_at=_as_utc(run["created_at"]),
                actions=actions_by_run.get(run["run_id"], []),
            )
            for run in runs
        ]

    def list_conversations(self, limit: int = 50) -> list[dict]:
        """Recent conversations with their first question as a title."""

        first_run = (
            select(
                agent_runs.c.conversation_id,
                func.min(agent_runs.c.created_at).label("started_at"),
                func.max(agent_runs.c.created_at).label("last_activity"),
                func.count().label("runs"),
                func.sum(agent_runs.c.total_cost).label("total_cost"),
            )
            .group_by(agent_runs.c.conversation_id)
            .subquery()
        )
        query = (
            select(first_run, agent_runs.c.question.label("title"))
            .join(
                agent_runs,
                (agent_runs.c.conversation_id == first_run.c.conversation_id)
                & (agent_runs.c.created_at == first_run.c.started_at),
            )
            .order_by(first_run.c.last_activity.desc())
            .limit(limit)
        )

        with self.engine.connect() as connection:
            rows = connection.execute(query).mappings().all()

        return [
            {
                "conversation_id": row["conversation_id"],
                "title": row["title"],
                "runs": row["runs"],
                "total_cost": row["total_cost"],
                "started_at": _as_utc(row["started_at"]),
                "last_activity": _as_utc(row["last_activity"]),
            }
            for row in rows
        ]

    # ---- internals ------------------------------------------------------

    @staticmethod
    def _public_action(action) -> dict:
        return {
            "tool_call_id": action["tool_call_id"],
            "action_name": action["action_name"],
            "action_input": action["action_input"],
            "action_status": action["action_status"],
            "action_output": action["action_output"],
            "output_chars": action["output_chars"],
        }

    @staticmethod
    def _aggregate_usage(messages) -> dict:
        totals = {"llm_calls": 0, "missing": 0, "input": 0, "cached": 0, "output": 0}

        for message in messages:
            if not isinstance(message, AIMessage):
                continue
            totals["llm_calls"] += 1
            usage = message.usage_metadata
            if not usage:
                totals["missing"] += 1
                continue
            totals["input"] += usage.get("input_tokens", 0)
            totals["output"] += usage.get("output_tokens", 0)
            totals["cached"] += (usage.get("input_token_details") or {}).get("cache_read", 0)

        return totals

    @staticmethod
    def _calculate_costs(model_info, usage) -> dict:
        if usage["missing"]:
            return {"input_cost": None, "output_cost": None, "total_cost": None}

        # Prices are USD per 1M tokens. Cached input is billed at the
        # full input price here (an upper bound) until cached pricing
        # is added to OpenAIModel.
        input_cost = usage["input"] * model_info.input_cost / 1_000_000
        output_cost = usage["output"] * model_info.output_cost / 1_000_000
        return {
            "input_cost": input_cost,
            "output_cost": output_cost,
            "total_cost": input_cost + output_cost,
        }

    def _extract_actions(self, messages, run_id, conversation_id, now) -> list[dict]:
        results = {
            m.tool_call_id: m for m in messages if isinstance(m, ToolMessage)
        }
        actions = []

        for message in messages:
            if not isinstance(message, AIMessage):
                continue
            for call in message.tool_calls:
                result = results.get(call.get("id"))
                output = None if result is None else self._as_text(result.content)

                actions.append({
                    "run_id": run_id,
                    "conversation_id": conversation_id,
                    "tool_call_id": call.get("id"),
                    "action_name": call["name"],
                    "action_input": json.dumps(call.get("args", {}), default=str),
                    "action_status": "no_result" if result is None else result.status,
                    "action_output": (
                        output[: self.max_output_chars]
                        if self.store_outputs and output is not None else None
                    ),
                    "output_chars": None if output is None else len(output),
                    "created_at": now,
                })

        return actions

    @staticmethod
    def _as_text(content) -> str:
        return content if isinstance(content, str) else json.dumps(content, default=str)


def _as_utc(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite returns naive datetimes; values are stored in UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value
