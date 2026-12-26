import asyncio
import json
import queue
import threading
import unittest
from unittest.mock import patch

import genie
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
import web
from web import Message, chat as web_chat


class FakeMCP:
    def __init__(self):
        self.cart = []
        self.calls = []
        self.responses = [
            {"id": "D0001", "name": "Masala Dosa", "price": 150,
             "spice_level": 3, "eta_minutes": 20},
        ]

    def tools(self):
        return [{"name": "search_restaurants", "inputSchema": {}, "description": ""}]

    def call(self, name, args):
        self.calls.append((name, dict(args)))
        if name == "search_restaurants":
            return [{"id": "R001", "name": "Test Kitchen", "cuisine": "South Indian",
                     "rating": 4.5, "dishes": self.responses}]
        if name == "add_to_cart":
            self.cart = [{"dish_id": args["dish_id"], "name": "Masala Dosa",
                          "price": 150, "quantity": args["quantity"],
                          "restaurant_id": "R001"}]
            return {"items": self.cart, "total": 150 * args["quantity"], "over_budget": False}
        if name == "view_cart":
            return {"items": self.cart, "total": sum(
                item["price"] * item["quantity"] for item in self.cart), "over_budget": False}
        if name == "preview_order":
            return {"items": list(self.cart), "total": 150 * self.cart[0]["quantity"],
                    "over_budget": False, "confirmation_id": "confirm-1",
                    "expires_in_seconds": 300, "needs_large_order_confirmation": False,
                    "needs_budget_confirmation": True}
        if name == "place_order":
            return {"order_id": 1, "status": "PLACED", "total": 150 * self.cart[0]["quantity"],
                    "items": list(self.cart)}
        raise AssertionError(f"Unexpected tool call: {name}")


class GenieFlowTests(unittest.TestCase):
    def test_explicit_total_parser_does_not_treat_eta_as_budget(self):
        agent = genie.Genie(FakeMCP(), "not-used")
        agent.ask_model = unittest.mock.Mock(return_value={
            "role": "model", "parts": [{"text": "Which one?"}]})
        agent.chat("Find something under Rs 300 that arrives within 30 minutes")
        self.assertEqual(agent.max_total, 300)
        agent.max_total = None
        agent.chat("Find something that arrives within 30 minutes")
        self.assertIsNone(agent.max_total)

    def test_quantity_total_limit_and_double_confirmation_are_enforced(self):
        mcp = FakeMCP()
        agent = genie.Genie(mcp, "not-used")
        agent.ask_model = unittest.mock.Mock(side_effect=[
            {"role": "model", "parts": [{"functionCall": {
                "name": "search_restaurants", "args": {"dish": "masala dosa"}}}]},
            {"role": "model", "parts": [{"functionCall": {
                "name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}}}]},
        ])

        preview = agent.chat("Order masala dosa under Rs 300 for two")
        self.assertIn("2 x Masala Dosa", preview)
        self.assertEqual(agent.pending["total"], 300)
        self.assertEqual(mcp.calls[-1], ("preview_order", {"max_total": 300}))
        self.assertEqual(
            next(args["quantity"] for name, args in mcp.calls if name == "add_to_cart"), 2)

        first_yes = agent.chat("yes")
        self.assertIn("Say yes again", first_yes)
        self.assertFalse(any(name == "place_order" for name, _ in mcp.calls))
        placed = agent.chat("yes")
        self.assertIn("Order #1 is confirmed", placed)
        self.assertIn("live tracker", placed)
        self.assertEqual(mcp.calls[-1][0], "place_order")
        self.assertTrue(mcp.calls[-1][1]["confirm_budget"])

    def test_confirmation_with_trailing_quote_is_accepted(self):
        agent = genie.Genie(FakeMCP(), "not-used")
        agent.pending = {"confirmation_id": "confirm-1"}
        agent.confirm = unittest.mock.Mock(return_value="confirmed")

        self.assertEqual(agent.chat("yes'"), "confirmed")
        agent.confirm.assert_called_once_with("yes'")

    def test_affirmative_without_pending_preview_rebuilds_preview_only(self):
        mcp = FakeMCP()
        mcp.cart = [{"dish_id": "D0001", "name": "Masala Dosa", "price": 150,
                     "quantity": 1, "restaurant_id": "R001"}]
        agent = genie.Genie(mcp, "not-used")

        reply = agent.chat("yes'")

        self.assertIn("I refreshed your order preview", reply)
        self.assertIsNotNone(agent.pending)
        self.assertEqual([name for name, _ in mcp.calls],
                         ["view_cart", "preview_order"])
        self.assertFalse(any(name == "place_order" for name, _ in mcp.calls))

    def test_affirmative_without_preview_and_empty_cart_asks_user_to_choose(self):
        mcp = FakeMCP()
        agent = genie.Genie(mcp, "not-used")

        reply = agent.chat("yes")

        self.assertIn("Which option would you like?", reply)
        self.assertIn("name or number", reply)
        self.assertEqual([name for name, _ in mcp.calls], ["view_cart"])
        self.assertFalse(any(name == "place_order" for name, _ in mcp.calls))

    def test_model_text_chunks_are_collected_for_final_reply(self):
        chunks = [
            {"candidates": [{"content": {"parts": [{"text": "Hello"}]}}]},
            {"candidates": [{"content": {"parts": [{"text": " there"}]}}],
             "usageMetadata": {"promptTokenCount": 4, "candidatesTokenCount": 2}},
        ]
        emitted = []
        usage = []
        agent = genie.Genie(FakeMCP(), "not-used")
        agent.on_reply_delta = emitted.append
        agent.on_usage = usage.append
        with patch.object(genie, "stream_post", return_value=iter(chunks)):
            result = agent.ask_model()
        self.assertEqual(result["parts"], [{"text": "Hello there"}])
        self.assertEqual(emitted, ["Hello", " there"])
        self.assertEqual(usage, [{"promptTokenCount": 4, "candidatesTokenCount": 2}])

    def test_function_call_thought_signature_is_preserved_for_followup(self):
        requests = []
        chunks = [
            {"candidates": [{"content": {"parts": [{
                "functionCall": {"name": "search_restaurants", "args": {"dish": "dosa"}},
                "thoughtSignature": "opaque-signature",
            }]}}]},
            {"candidates": [{"content": {"parts": [{"text": "Here are options."}]}}]},
        ]

        def fake_stream_post(url, body, headers):
            requests.append(body)
            yield chunks[len(requests) - 1]

        agent = genie.Genie(FakeMCP(), "not-used")
        agent.history = [{"role": "user", "parts": [{"text": "Find dosa"}]}]
        with patch.object(genie, "stream_post", side_effect=fake_stream_post):
            first_response = agent.ask_model()
            agent.history.append(first_response)
            agent.ask_model()

        self.assertEqual(first_response["parts"][0]["thoughtSignature"], "opaque-signature")
        self.assertEqual(
            requests[1]["contents"][-1]["parts"][0]["thoughtSignature"],
            "opaque-signature",
        )

    def test_web_chat_streams_replies_and_tool_execution_status(self):
        class FakeAgent:
            def __init__(self):
                self.mcp = type("MCPState", (), {})()
                self.history = []
                self.pending = None
                self.on_reply_delta = None

            def chat(self, _message):
                self.mcp.events.put({
                    "type": "tool_start", "call_id": 1,
                    "name": "search_restaurants", "args": {"dish": "rice"},
                })
                self.on_reply_delta("Here")
                self.mcp.events.put({
                    "type": "tool_end", "call_id": 1, "status": "completed",
                })
                self.on_reply_delta(" are options")
                self.mcp.events.put({"type": "order_placed", "order_id": 7})
                return "Here you go"

        agent = FakeAgent()
        with patch("web.session_for", return_value=(agent, threading.Lock())):
            response = web_chat(
                Message(message="Find a meal"),
                HTTPAuthorizationCredentials(scheme="Bearer", credentials="test"),
            )

        async def collect():
            return [chunk async for chunk in response.body_iterator]

        events = [json.loads(chunk) for chunk in asyncio.run(collect())]
        self.assertEqual([event["type"] for event in events],
                         ["tool_start", "reply_delta", "tool_end", "reply_delta",
                          "order_placed", "reply"])

    def test_traced_mcp_reports_running_and_completed_status(self):
        client = object.__new__(web.TracedMCP)
        client.events = queue.Queue()
        client.trace_count = 0
        with patch.object(genie.MCP, "call", return_value={"result": []}):
            result = client.call("search_restaurants", {"dish": "rice"})
        events = [client.events.get_nowait(), client.events.get_nowait()]
        self.assertEqual(result, {"result": []})
        self.assertEqual(events[0]["type"], "tool_start")
        self.assertEqual(events[0]["args"], {"dish": "rice"})
        self.assertEqual(events[1]["type"], "tool_end")
        self.assertEqual(events[1]["status"], "completed")
        with patch.object(genie.MCP, "call", return_value={"error": "No matching dishes"}):
            client.call("search_restaurants", {"dish": "not found"})
        failed_start = client.events.get_nowait()
        failed_end = client.events.get_nowait()
        self.assertEqual(failed_start["type"], "tool_start")
        self.assertEqual(failed_end["type"], "tool_end")
        self.assertEqual(failed_end["status"], "failed")
        self.assertEqual(failed_end["error"], "No matching dishes")

    def test_missing_gemini_key_returns_actionable_service_unavailable(self):
        with patch.object(genie, "env_key", side_effect=RuntimeError(
                "Genie chat is not configured.")), patch.object(web, "TracedMCP") as mcp:
            with self.assertRaises(HTTPException) as raised:
                web.session_for("missing-gemini-key-test")
        self.assertEqual(raised.exception.status_code, 503)
        self.assertIn("not configured", raised.exception.detail)
        mcp.assert_not_called()


if __name__ == "__main__":
    unittest.main()
