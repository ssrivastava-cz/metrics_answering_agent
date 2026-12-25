import threading
import unittest
import uuid

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from backend.api.main import create_app
from backend.application.agent_manager import AgentManager
from database import create_database_engine
from models.OpenAIModel import OpenAIModel
from monitoring import CostTracker, TrackedAgent


def usage(i, o):
    return {"input_tokens": i, "output_tokens": o, "total_tokens": i + o}


class ScriptedAgent:
    """
    Stands in for the LangGraph agent: keeps per-thread history like
    InMemorySaver and appends a scripted tool call + answer per question.
    """

    def __init__(self):
        self.threads = {}
        self.fail_next = False
        self.missing_usage_next = False
        self.gate = None  # threading.Event to hold an invocation open

    def get_state(self, config):
        messages = list(self.threads.get(config["configurable"]["thread_id"], []))
        return type("State", (), {"values": {"messages": messages}})()

    def invoke(self, payload, config):
        thread = self.threads.setdefault(config["configurable"]["thread_id"], [])
        question = payload["messages"][0]["content"]
        thread.append(HumanMessage(question))
        if self.gate:
            self.gate.wait(5)

        call_id = f"call-{len(thread)}"
        thread.append(AIMessage(
            content="", usage_metadata=usage(100, 10),
            tool_calls=[{"name": "sql_db_query", "id": call_id, "args": {"query": "SELECT 1"}}],
        ))
        thread.append(ToolMessage("[(1, 'Jane Doe')]", tool_call_id=call_id))

        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("LLM unavailable")

        final_usage = None if self.missing_usage_next else usage(200, 20)
        self.missing_usage_next = False
        thread.append(AIMessage(content=f"Answer to: {question}", usage_metadata=final_usage))
        return {"messages": list(thread)}


class ApiTestCase(unittest.TestCase):

    def setUp(self):
        self.engine = create_database_engine("sqlite:///:memory:")
        self.agent = ScriptedAgent()
        tracker = CostTracker(self.engine)
        tracked = TrackedAgent(self.agent, tracker, OpenAIModel("gpt-6-luna"))
        self.manager = AgentManager(tracked, tracker, "gpt-6-luna")

        self.client = TestClient(create_app(lambda: self.manager))
        self.client.__enter__()  # run lifespan

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.engine.dispose()

    def chat(self, question, conversation_id=None):
        body = {"question": question}
        if conversation_id:
            body["conversation_id"] = conversation_id
        return self.client.post("/api/chat", json=body)


class HealthAndConversationTests(ApiTestCase):

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "ok", "agent_ready": True, "model": "gpt-6-luna", "detail": None,
        })

    def test_create_conversation_returns_unique_ids(self):
        first = self.client.post("/api/conversations")
        second = self.client.post("/api/conversations")
        self.assertEqual(first.status_code, 201)
        ids = {first.json()["conversation_id"], second.json()["conversation_id"]}
        self.assertEqual(len(ids), 2)
        for value in ids:
            uuid.UUID(value)

    def test_cors_allows_vite_dev_server(self):
        response = self.client.options("/api/chat", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        })
        self.assertEqual(response.headers.get("access-control-allow-origin"), "http://localhost:5173")


class ChatTests(ApiTestCase):

    def test_chat_returns_answer_and_per_question_metrics(self):
        conversation_id = self.client.post("/api/conversations").json()["conversation_id"]

        first = self.chat("How many rows?", conversation_id).json()
        second = self.chat("And yesterday?", conversation_id).json()

        self.assertEqual(first["conversation_id"], conversation_id)
        self.assertEqual(second["conversation_id"], conversation_id)
        self.assertEqual(second["answer"], "Answer to: And yesterday?")
        # Per question, not cumulative: both turns cost the same.
        for body in (first, second):
            metrics = body["metrics"]
            self.assertEqual(body["status"], "success")
            self.assertEqual((metrics["input_tokens"], metrics["output_tokens"]), (300, 30))
            self.assertEqual(metrics["total_tokens"], 330)
            self.assertEqual(metrics["tool_calls"], 1)
            self.assertTrue(metrics["usage_complete"])
            self.assertAlmostEqual(metrics["total_cost"], (300 * 0.10 + 30 * 0.50) / 1e6)
        self.assertNotEqual(first["metrics"]["run_id"], second["metrics"]["run_id"])

    def test_tool_output_content_is_never_returned(self):
        body = self.chat("Who?").json()
        [action] = body["metrics"]["agent_actions"]

        self.assertEqual(action["action_name"], "sql_db_query")
        self.assertEqual(action["action_input"], '{"query": "SELECT 1"}')
        self.assertEqual(action["output_chars"], len("[(1, 'Jane Doe')]"))
        self.assertNotIn("Jane Doe", str(body))
        self.assertNotIn("action_output", action)

    def test_missing_conversation_id_starts_new_conversation(self):
        body = self.chat("Hi").json()
        uuid.UUID(body["conversation_id"])

    def test_missing_usage_returns_null_cost(self):
        self.agent.missing_usage_next = True
        metrics = self.chat("q").json()["metrics"]
        self.assertFalse(metrics["usage_complete"])
        self.assertIsNone(metrics["total_cost"])

    def test_agent_failure_returns_error_status_with_metrics(self):
        self.agent.fail_next = True
        response = self.chat("q")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["status"], "error")
        self.assertIsNone(body["answer"])
        self.assertEqual(body["error"], "RuntimeError: LLM unavailable")
        self.assertEqual(body["metrics"]["input_tokens"], 100)

    def test_validation_errors(self):
        self.assertEqual(self.chat("   ").status_code, 422)
        self.assertEqual(self.chat("").status_code, 422)
        self.assertEqual(self.chat("q", "not-a-uuid").status_code, 422)
        self.assertEqual(self.chat("x" * 4001).status_code, 422)

    def test_concurrent_question_on_same_conversation_is_rejected(self):
        conversation_id = str(uuid.uuid4())
        self.agent.gate = threading.Event()
        results = {}
        worker = threading.Thread(target=lambda: results.update(first=self.chat("slow", conversation_id)))
        worker.start()
        try:
            # Wait until the first request is inside the agent.
            for _ in range(200):
                if self.agent.threads.get(conversation_id):
                    break
                threading.Event().wait(0.01)
            second = self.chat("duplicate", conversation_id)
            other_conversation = self.chat("parallel", str(uuid.uuid4()))
        finally:
            self.agent.gate.set()
            worker.join(5)

        self.assertEqual(second.status_code, 409)
        self.assertEqual(results["first"].status_code, 200)
        # A different conversation is not blocked (gate was open by then or it waited <5s).
        self.assertEqual(other_conversation.status_code, 200)

    def test_unhandled_error_returns_500_without_internals(self):
        def explode(*_):
            raise ValueError("secret internals")
        self.manager.ask = explode
        client = TestClient(create_app(lambda: self.manager), raise_server_exceptions=False)
        with client:
            response = client.post("/api/chat", json={"question": "q"})
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"detail": "Internal server error."})


class HistoryAndRunsTests(ApiTestCase):

    def test_history_pairs_answers_with_metrics(self):
        conversation_id = str(uuid.uuid4())
        self.chat("Q1", conversation_id)
        self.agent.fail_next = True
        self.chat("Q2", conversation_id)
        self.chat("Q3", conversation_id)

        body = self.client.get(f"/api/conversations/{conversation_id}/history").json()

        self.assertTrue(body["memory_available"])
        messages = body["messages"]
        self.assertEqual([m["role"] for m in messages], ["user", "assistant"] * 3)
        self.assertEqual([m["content"] for m in messages[::2]], ["Q1", "Q2", "Q3"])
        self.assertEqual(messages[1]["content"], "Answer to: Q1")
        self.assertIsNone(messages[3]["content"])
        self.assertEqual(messages[3]["metrics"]["status"], "error")
        self.assertEqual(messages[5]["metrics"]["question"], "Q3")

    def test_history_after_restart_reports_lost_memory(self):
        conversation_id = str(uuid.uuid4())
        self.chat("Q1", conversation_id)
        self.agent.threads.clear()  # what a backend restart does to InMemorySaver

        body = self.client.get(f"/api/conversations/{conversation_id}/history").json()

        self.assertFalse(body["memory_available"])
        self.assertEqual(body["messages"][0], {"role": "user", "content": "Q1", "metrics": None})
        self.assertIsNone(body["messages"][1]["content"])
        self.assertEqual(body["messages"][1]["metrics"]["input_tokens"], 300)

    def test_unknown_conversation_history_is_empty(self):
        body = self.client.get(f"/api/conversations/{uuid.uuid4()}/history").json()
        self.assertEqual((body["memory_available"], body["messages"]), (False, []))

    def test_runs_and_conversation_list(self):
        a, b = str(uuid.uuid4()), str(uuid.uuid4())
        self.chat("First in A", a)
        self.chat("Second in A", a)
        self.chat("Only in B", b)

        runs = self.client.get(f"/api/conversations/{a}/runs").json()
        self.assertEqual([r["question"] for r in runs], ["First in A", "Second in A"])
        self.assertEqual(runs[0]["agent_actions"][0]["action_name"], "sql_db_query")

        listing = {c["conversation_id"]: c for c in self.client.get("/api/conversations").json()}
        self.assertEqual(listing[a]["title"], "First in A")
        self.assertEqual(listing[a]["runs"], 2)
        self.assertEqual(listing[b]["title"], "Only in B")
        self.assertEqual(self.client.get("/api/conversations").json()[0]["conversation_id"], b)


class StartupFailureTests(unittest.TestCase):

    def test_health_and_chat_report_unavailable_agent(self):
        def broken_factory():
            raise RuntimeError("OPENAI_API_KEY missing")

        with TestClient(create_app(broken_factory)) as client:
            health = client.get("/api/health")
            chat = client.post("/api/chat", json={"question": "q"})

        self.assertEqual(health.status_code, 503)
        self.assertFalse(health.json()["agent_ready"])
        self.assertIn("OPENAI_API_KEY missing", health.json()["detail"])
        self.assertEqual(chat.status_code, 503)


if __name__ == "__main__":
    unittest.main()
