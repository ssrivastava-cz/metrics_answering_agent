import json
import unittest

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from sqlalchemy import text

from database import create_database_engine
from models.OpenAIModel import OpenAIModel
from monitoring import TRACKING_TABLES, CostTracker, TrackedAgent
from tools.sql_tool import build_sql_tools


def ai(input_tokens=None, output_tokens=0, tool_calls=(), content="", cached=0):
    usage = None
    if input_tokens is not None:
        usage = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_token_details": {"cache_read": cached},
        }
    return AIMessage(content=content, tool_calls=list(tool_calls), usage_metadata=usage)


def call(name, call_id, **args):
    return {"name": name, "id": call_id, "args": args}


def one_question_messages():
    """Three LLM calls and two tool calls, as in a typical SQL question."""
    return [
        HumanMessage("How many rows?"),
        ai(1000, 100, [call("sql_db_list_tables", "c1")]),
        ToolMessage("patients", tool_call_id="c1"),
        ai(1500, 200, [call("sql_db_query", "c2", query="SELECT COUNT(*) FROM patients")], cached=500),
        ToolMessage("[(3,)]", tool_call_id="c2"),
        ai(2000, 150, content="There are 3 rows."),
    ]


class CostTrackerTests(unittest.TestCase):

    def setUp(self):
        self.engine = create_database_engine("sqlite:///:memory:")
        self.tracker = CostTracker(self.engine)
        self.model = OpenAIModel("gpt-6-luna")  # $0.10 in / $0.50 out per 1M

    def tearDown(self):
        self.engine.dispose()

    def rows(self, sql):
        with self.engine.connect() as conn:
            return [dict(r._mapping) for r in conn.execute(text(sql))]

    def record(self, messages, **kwargs):
        return self.tracker.record_execution(
            conversation_id=kwargs.pop("conversation_id", "conv-1"),
            question="How many rows?",
            model_info=self.model,
            messages=messages,
            execution_time=1.25,
            **kwargs,
        )

    def test_sums_usage_across_all_llm_calls(self):
        usage = self.record(one_question_messages())

        self.assertEqual((usage.llm_calls, usage.input_tokens, usage.output_tokens), (3, 4500, 450))
        self.assertEqual(usage.cached_input_tokens, 500)
        self.assertAlmostEqual(usage.input_cost, 4500 * 0.10 / 1e6)
        self.assertAlmostEqual(usage.output_cost, 450 * 0.50 / 1e6)
        self.assertAlmostEqual(usage.total_cost, self.model.cost(4500, 450))

        [run] = self.rows("SELECT * FROM agent_runs")
        self.assertEqual(run["total_tokens"], 4950)
        self.assertEqual(run["status"], "success")
        self.assertTrue(run["usage_complete"])
        self.assertAlmostEqual(run["total_cost"], usage.total_cost)

    def test_records_each_tool_call_matched_to_its_result(self):
        usage = self.record(one_question_messages())

        actions = self.rows("SELECT * FROM agent_actions ORDER BY action_id")
        self.assertEqual(usage.actions_count, 2)
        self.assertEqual([a["action_name"] for a in actions], ["sql_db_list_tables", "sql_db_query"])
        self.assertEqual(json.loads(actions[1]["action_input"]),
                         {"query": "SELECT COUNT(*) FROM patients"})
        self.assertEqual([a["output_chars"] for a in actions], [8, 6])
        self.assertEqual({a["run_id"] for a in actions}, {usage.run_id})

    def test_outputs_not_stored_by_default_but_can_be_enabled(self):
        self.record(one_question_messages())
        self.assertEqual({a["action_output"] for a in self.rows("SELECT * FROM agent_actions")}, {None})

        tracker = CostTracker(self.engine, store_outputs=True, max_output_chars=4)
        tracker.record_execution("conv-2", "q", self.model, one_question_messages(), 1.0)
        outputs = self.rows("SELECT action_output FROM agent_actions WHERE conversation_id='conv-2'")
        self.assertEqual([o["action_output"] for o in outputs], ["pati", "[(3,"])

    def test_missing_usage_makes_cost_unknown_not_zero(self):
        messages = [HumanMessage("q"), ai(1000, 100), ai(None, content="answer")]

        usage = self.record(messages)

        self.assertEqual(usage.llm_calls_missing_usage, 1)
        self.assertIsNone(usage.total_cost)
        [run] = self.rows("SELECT usage_complete, total_cost FROM agent_runs")
        self.assertEqual(run, {"usage_complete": 0, "total_cost": None})

    def test_tool_error_and_missing_result_statuses(self):
        messages = [
            ai(10, 1, [call("sql_db_query", "a", query="bad"), call("sql_db_schema", "b")]),
            ToolMessage("Error: no such table", tool_call_id="a", status="error"),
        ]
        self.record(messages, status="error", error="boom")

        statuses = [a["action_status"] for a in self.rows("SELECT * FROM agent_actions ORDER BY action_id")]
        self.assertEqual(statuses, ["error", "no_result"])
        self.assertEqual(self.rows("SELECT status, error FROM agent_runs"), [{"status": "error", "error": "boom"}])

    def test_tracking_tables_hidden_from_sql_tools(self):
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE patients (id INTEGER)"))

        llm = FakeListChatModel(responses=["unused"])
        tools = {t.name: t for t in build_sql_tools(llm, self.engine, ignore_tables=TRACKING_TABLES)}

        self.assertEqual(tools["sql_db_list_tables"].invoke(""), "patients")


class FakeAgent:
    """Mimics a checkpointed agent: state accumulates per thread_id."""

    def __init__(self, turns):
        self._turns = iter(turns)
        self.threads = {}

    def get_state(self, config):
        class State:
            values = {"messages": list(self.threads.get(config["configurable"]["thread_id"], []))}
        return State()

    def invoke(self, payload, config):
        history = self.threads.setdefault(config["configurable"]["thread_id"], [])
        history.append(HumanMessage(payload["messages"][0]["content"]))
        new_messages, error = next(self._turns)
        history.extend(new_messages)
        if error:
            raise error
        return {"messages": list(history)}


class TrackedAgentTests(unittest.TestCase):

    def setUp(self):
        self.engine = create_database_engine("sqlite:///:memory:")
        self.tracker = CostTracker(self.engine)
        self.model = OpenAIModel("gpt-6-luna")

    def tearDown(self):
        self.engine.dispose()

    def runs(self):
        with self.engine.connect() as conn:
            return conn.execute(text(
                "SELECT conversation_id, input_tokens, output_tokens, status FROM agent_runs ORDER BY created_at"
            )).fetchall()

    def test_each_question_counts_only_its_own_messages(self):
        agent = FakeAgent([
            ([ai(1000, 100, content="first")], None),
            ([ai(3000, 50, content=[{"type": "text", "text": "second", "id": "m1"}])], None),
        ])
        tracked = TrackedAgent(agent, self.tracker, self.model)

        first = tracked.ask("q1", "conv-A")
        second = tracked.ask("q2", "conv-A")

        self.assertEqual(first.answer, "first")
        self.assertEqual(second.answer, "second")
        # Second turn must not include the first turn's 1000/100 tokens.
        self.assertEqual(self.runs(), [("conv-A", 1000, 100, "success"), ("conv-A", 3000, 50, "success")])

    def test_conversations_are_tracked_separately(self):
        agent = FakeAgent([([ai(10, 1, content="a")], None), ([ai(20, 2, content="b")], None)])
        tracked = TrackedAgent(agent, self.tracker, self.model)

        tracked.ask("q", "conv-A")
        tracked.ask("q", "conv-B")

        self.assertEqual([r[0] for r in self.runs()], ["conv-A", "conv-B"])

    def test_failed_run_is_recorded_with_partial_usage(self):
        agent = FakeAgent([([ai(500, 20, [call("sql_db_query", "x")])], RuntimeError("API down"))])
        tracked = TrackedAgent(agent, self.tracker, self.model)

        reply = tracked.ask("q", "conv-A")

        self.assertIsNone(reply.answer)
        self.assertEqual(reply.error, "RuntimeError: API down")
        self.assertEqual(reply.usage.actions_count, 1)
        self.assertEqual(self.runs(), [("conv-A", 500, 20, "error")])


if __name__ == "__main__":
    unittest.main()
