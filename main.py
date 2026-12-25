import logging
import uuid
from dataclasses import dataclass

from langchain.agents import create_agent
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from config import settings
from database import TableWriter, create_database_engine
from models.OpenAIModel import OpenAIModel
from monitoring import TRACKING_TABLES, CostTracker, TrackedAgent
from parser import CSVParser, FileDiscovery
from services import DatabaseInitializer
from tools.sql_tool import build_sql_tools

SYSTEM_PROMPT = """
You are a SQL Assistant.

1. Answer questions using the SQL database.
2. Inspect database schemas before querying.
3. Use conversation history to understand follow-up questions.
4. Never execute destructive SQL operations.
5. Explain query results clearly.
"""


def initialize_database(engine):
    initializer = DatabaseInitializer(
        file_discovery=FileDiscovery(settings.DATA_DIR),
        csv_parser=CSVParser(fill_na=settings.CSV_FILL_NA),
        table_writer=TableWriter(engine),
        on_existing_table=settings.ON_EXISTING_TABLE,
    )
    report = initializer.initialize()
    print(report.summary())
    return report


def initialize_model():
    # Select the model and show its pricing (USD per 1M tokens)
    selected_model = OpenAIModel(settings.MODEL_NAME)
    print(f"Model:       {selected_model.name}")
    print(f"Input cost:  ${selected_model.input_cost} per 1M tokens")
    print(f"Output cost: ${selected_model.output_cost} per 1M tokens")

    # No `temperature`: gpt-6-luna rejects it (400 "Unsupported parameter").
    model = ChatOpenAI(
        model=selected_model.name,
        api_key=settings.OPENAI_API_KEY,
    )
    return model, selected_model


def initialize_agent(model, sql_tools):
    return create_agent(
        model=model,
        tools=sql_tools,
        system_prompt=SYSTEM_PROMPT,
        checkpointer=InMemorySaver(),
    )


def print_metrics(reply):
    usage = reply.usage
    print("\nExecution Metrics:")
    print(f"  LLM calls:      {usage.llm_calls}")
    print(f"  Input tokens:   {usage.input_tokens} (cached: {usage.cached_input_tokens})")
    print(f"  Output tokens:  {usage.output_tokens}")
    if usage.total_cost is None:
        print(f"  Total cost:     unknown (usage missing for "
              f"{usage.llm_calls_missing_usage} of {usage.llm_calls} LLM calls)")
    else:
        print(f"  Total cost:     ${usage.total_cost:.6f}")
    print(f"  Actions:        {usage.actions_count}")
    print(f"  Execution time: {reply.execution_time:.2f}s")


def start_chat(tracked_agent):
    conversation_id = str(uuid.uuid4())
    print("Conversation ID:", conversation_id)

    while True:
        question = input("\nYou: ")

        if question.strip().lower() == "exit":
            break
        if not question.strip():
            continue

        reply = tracked_agent.ask(question, conversation_id)

        if reply.error:
            print("\nAgent error:", reply.error)
        else:
            print("\nAgent:", reply.answer)
        print_metrics(reply)


class NoTablesError(RuntimeError):
    """No CSV could be loaded, so the agent has nothing to query."""


@dataclass
class AgentStack:
    """Everything the CLI and the web API need, built once."""

    engine: object
    tracked_agent: TrackedAgent
    cost_tracker: CostTracker
    model_info: OpenAIModel


def build_agent_stack() -> AgentStack:
    engine = create_database_engine(settings.DATABASE_URI)

    # Step 1: Initialize database (CSV -> tables)
    report = initialize_database(engine)
    if not report.loaded and not report.skipped:
        raise NoTablesError("No tables available; check the data folder.")

    # Step 2: Initialize observability (creates tracking tables)
    cost_tracker = CostTracker(engine, store_outputs=settings.TRACK_TOOL_OUTPUTS)

    # Step 3: Initialize LLM
    model, model_info = initialize_model()

    # Step 4: Initialize SQL tools (same engine; tracking tables hidden)
    sql_tools = build_sql_tools(model, engine, ignore_tables=TRACKING_TABLES)

    # Step 5: Initialize agent (one agent + one checkpointer for all conversations)
    agent = initialize_agent(model, sql_tools)

    return AgentStack(
        engine=engine,
        tracked_agent=TrackedAgent(agent, cost_tracker, model_info),
        cost_tracker=cost_tracker,
        model_info=model_info,
    )


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    try:
        stack = build_agent_stack()
    except NoTablesError as error:
        print(f"{error} Exiting.")
        return

    # Step 6: Start conversation
    start_chat(stack.tracked_agent)


if __name__ == "__main__":
    main()
