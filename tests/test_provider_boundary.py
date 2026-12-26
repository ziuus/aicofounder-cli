"""Actual SDK transport + Textual interface regressions without paid inference."""
import asyncio
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

HAS_TUI = all(importlib.util.find_spec(name) is not None
              for name in ("textual", "rich", "groq", "ddgs", "httpx"))
RESPONSE = "Synthetic fixture result; no actual model was contacted."


@unittest.skipUnless(HAS_TUI, "install the optional TUI dependencies")
class ProviderBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        import agent_manager
        import venture_tui
        import ddgs
        self.provider = agent_manager
        self.tui = venture_tui
        self.requests = []
        self.searches = []
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        guard = patch.object(socket.socket, "connect", side_effect=AssertionError("no network in provider fixture"))
        guard.start()
        self.addCleanup(guard.stop)
        searches = self.searches
        class SearchStub:
            def __init__(self, *args, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def text(self, *args, **kwargs):
                searches.append(args)
                return [{"title": "Synthetic", "body": "Fictional source", "href": "https://example.invalid/source"}]
        search = patch.object(ddgs, "DDGS", SearchStub)
        search.start()
        self.addCleanup(search.stop)

    def fake_client(self, mode):
        import groq
        import httpx
        def handler(request):
            body = json.loads(request.content)
            self.requests.append((request.url.path, body["model"], body["max_completion_tokens"]))
            if mode == "timeout":
                raise httpx.ReadTimeout("synthetic timeout", request=request)
            if mode in ("http401", "http429"):
                return httpx.Response(int(mode[4:]), json={"error": {
                    "message": "sensitive synthetic detail must not leak",
                    "type": "fixture_error",
                }})
            if mode == "malformed":
                return httpx.Response(200, json={"id": "fixture", "choices": []})
            content = RESPONSE if mode == "ok" else None
            return httpx.Response(200, json={
                "id": "fixture", "object": "chat.completion", "created": 1,
                "model": body["model"], "choices": [{
                    "index": 0, "finish_reason": "stop",
                    "message": {"role": "assistant", "content": content},
                }],
            })
        client = groq.Groq(api_key="synthetic-not-a-real-key",
                           base_url="https://fixture.invalid",
                           http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                           timeout=0.1, max_retries=0)
        self.addCleanup(client.close)
        return client

    def manager(self, mode):
        manager = self.provider.VentureAgentManager(default_engine="groq")
        if mode != "missing":
            manager.engines["groq"].client = self.fake_client(mode)
        return manager

    async def test_missing_credentials_no_search_or_model(self):
        import main
        import venture_minimal
        from rich.console import Console
        manager = self.manager("missing")
        self.assertEqual(manager.get_available_engines(), [])
        self.assertIn("not configured", manager.provider_status())
        with self.assertRaises(self.provider.ProviderError):
            _ = manager.current_engine
        with self.assertRaises(self.provider.ProviderError):
            manager.engines["lightweight"].perform_research("No external research")
        self.assertEqual(self.searches, [])
        self.assertEqual(self.requests, [])
        with patch.dict(os.environ, {"GROQ_API_KEY": "synthetic-unselected"}), patch.object(self.provider, "Groq") as unused:
            offline = self.provider.VentureAgentManager()
            self.assertIn("Offline", offline.provider_status())
            self.assertEqual(offline.get_available_engines(), [])
            unused.assert_not_called()
        # main() is synchronous and owns its event loop.
        def run_minimal():
            output = io.StringIO()
            with patch.object(venture_minimal, "console", Console(file=output, force_terminal=False)), \
                    patch.object(venture_minimal.Prompt, "ask", side_effect=["Fixture", "Synthetic idea", "Synthetic audience"]), \
                    patch.object(sys, "argv", ["main.py", "--minimal"]):
                result = main.main()
            return result, output.getvalue()
        result, output = await asyncio.to_thread(run_minimal)
        self.assertEqual(result, 1)
        self.assertNotIn("Analysis complete", output)
        self.assertEqual(self.searches, [])
        self.assertEqual(self.requests, [])

    async def test_sdk_response_and_failure_contract(self):
        for mode in ("ok", "malformed", "timeout", "http401", "http429", "null"):
            with self.subTest(mode=mode):
                manager = self.manager(mode)
                engine = manager.current_engine
                if mode == "ok":
                    self.assertEqual(engine.find_ideas("fictional skill", "fictional interest"), RESPONSE)
                    self.assertIn("response received", manager.provider_status())
                else:
                    with self.assertRaises(self.provider.ProviderError) as failure:
                        engine.find_ideas("fictional skill", "fictional interest")
                    self.assertNotIn("sensitive synthetic detail", str(failure.exception))
                    self.assertIn("not verified", manager.provider_status())
        self.assertEqual(len(self.requests), 6)
        self.assertTrue(all(path == "/openai/v1/chat/completions" and model == "openai/gpt-oss-120b" and tokens == 2048
                            for path, model, tokens in self.requests))

    async def exercise_ui(self, phase, button, field, log_id, mode, size):
        from state_manager import StateManager
        from textual.widgets import RichLog
        with tempfile.TemporaryDirectory() as folder:
            state = StateManager(str(Path(folder) / "projects.db"))
            original = {"name": "Fixture mission", "idea": "Synthetic booking helper",
                        "audience": "Synthetic customers", field: "Previous good result"}
            state.save_project("Fixture mission", original)
            manager = self.manager(mode)
            with patch.object(self.tui, "StateManager", return_value=state), \
                    patch.object(self.tui, "VentureAgentManager", return_value=manager):
                app = self.tui.VentureTUI()
                async with app.run_test(size=size) as pilot:
                    await pilot.pause()
                    self.assertTrue(await pilot.click("#project-0"))
                    await pilot.pause()
                    target = app.screen.query_one("#" + phase)
                    target.scroll_visible(animate=False)
                    await pilot.pause()
                    self.assertTrue(await pilot.click(target))
                    await pilot.pause()
                    if phase == "p0":
                        app.screen.skills_input.value = "fictional skill"
                        app.screen.interests_input.value = "fictional interest"
                    elif phase == "p1":
                        app.screen.query_input.value = "fictional search"
                    elif phase == "p4":
                        app.screen.path_input.value = folder
                    target = app.screen.query_one("#" + button)
                    target.scroll_visible(animate=False)
                    await pilot.pause()
                    self.assertTrue(await pilot.click(target))
                    await pilot.pause()
                    await app.workers.wait_for_complete()
                    await pilot.pause()
                    value = state.load_project("Fixture mission")[field]
                    output = "\n".join(line.text for line in app.screen.query_one("#" + log_id, RichLog).lines)
                    if mode == "ok":
                        self.assertEqual(value, RESPONSE)
                        self.assertIn(RESPONSE, output)
                    else:
                        self.assertEqual(value, "Previous good result")
                        self.assertIn("Error:", output)
                    # Actual navigation: the legacy phase previously had no exit.
                    target = app.screen.query_one("#phase-back")
                    target.scroll_visible(animate=False)
                    await pilot.pause()
                    self.assertTrue(await pilot.click(target))
                    await pilot.pause()
                    self.assertIsInstance(app.screen, self.tui.MainScreen)
                # Reopen SQLite rather than trusting only in-memory widget state.
                self.assertEqual(StateManager(state.db_path).load_project("Fixture mission")[field],
                                 RESPONSE if mode == "ok" else "Previous good result")

    async def test_all_five_legacy_ai_actions(self):
        actions = (
            ("p0", "find_ideas_button", "generated_ideas", "ideas_log"),
            ("p1", "start_research_button", "research_data", "research_log"),
            ("p3", "run_roast", "validation_report", "roast_log"),
            ("p4", "run_audit", "codebase_audit", "build_log"),
            ("p4", "gen_roadmap", "mvp_roadmap", "build_log"),
        )
        for number, action in enumerate(actions):
            for mode in ("ok", "timeout", "missing"):
                with self.subTest(action=action[1], mode=mode):
                    await self.exercise_ui(*action, mode, (80, 24) if number % 2 else (120, 36))

    async def test_local_endpoint_is_explicit_and_loopback_only(self):
        bad = ("http://localhost:17938/v1", "https://127.0.0.1:17938/v1",
               "http://127.0.0.2:17938/v1", "http://127.0.0.1:17938/v1?x=1",
               "http://127.0.0.1:17938/v1#x", "http://user@127.0.0.1:17938/v1",
               "http://127.0.0.1:0/v1", "http://127.0.0.1:65536/v1",
               "http://127.0.0.1:17938/v1/../private", "http://127.0.0.1:17938\n/v1")
        for url in bad:
            with self.subTest(url=url), patch.dict(os.environ, {
                "AICOFOUNDER_PROVIDER": "local", "AICOFOUNDER_LOCAL_URL": url,
                "AICOFOUNDER_LOCAL_MODEL": "fixture",
            }), patch.object(self.provider.http.client, "HTTPConnection") as http:
                manager = self.provider.VentureAgentManager()
                self.assertEqual(manager.get_available_engines(), [])
                with self.assertRaises(self.provider.ProviderError):
                    _ = manager.current_engine
                http.assert_not_called()

    async def test_local_transport_never_sends_cloud_key_or_browses(self):
        from unittest.mock import Mock
        with patch.dict(os.environ, {
            "AICOFOUNDER_PROVIDER": "local",
            "AICOFOUNDER_LOCAL_URL": "http://127.0.0.1:17938/v1",
            "AICOFOUNDER_LOCAL_MODEL": "fixture-local",
            "GROQ_API_KEY": "synthetic-key-never-transmitted",
        }), patch.object(self.provider, "Groq") as cloud:
            manager = self.provider.VentureAgentManager()
            self.assertEqual(manager.get_available_engines(), ["local"])
            cloud.assert_not_called()
            engine = manager.current_engine
            with self.assertRaises(self.provider.ProviderError):
                engine.perform_research("Never browse")
            self.assertEqual(self.searches, [])
            for status, payload in (
                    (200, {"choices": [{"finish_reason": "stop", "message": {"content": RESPONSE}}]}),
                    (302, {"location": "https://example.invalid"}),
                    (429, {}),
                    (200, {"choices": [{"finish_reason": "length", "message": {"content": RESPONSE}}]}),
                    (200, {"choices": [{"finish_reason": "stop", "message": {"content": None}}]}),
                    (200, {"choices": []})):
                with self.subTest(status=status, payload=payload), patch.object(
                    self.provider.http.client, "HTTPConnection") as http:
                    response = Mock()
                    response.status = status
                    response.read.return_value = json.dumps(payload).encode()
                    connection = http.return_value
                    connection.getresponse.return_value = response
                    if payload.get("choices", [{}])[0:1] == [
                        {"finish_reason": "stop", "message": {"content": RESPONSE}}
                    ]:
                        result = "".join([chunk async for chunk in manager.get_analysis_stream(
                            "Fixture", "Hypothetical app", "Hypothetical audience")])
                        self.assertIn(RESPONSE, result)
                        self.assertIn("response received", manager.provider_status())
                    else:
                        with self.assertRaises(self.provider.ProviderError):
                            engine.find_ideas("fictional skills", "fictional preferences")
                        self.assertNotIn("response received", manager.provider_status())
                    http.assert_called_once_with("127.0.0.1", 17938, timeout=30)
                    connection.request.assert_called_once()
                    _, args, kwargs = connection.request.mock_calls[0]
                    self.assertEqual(args, ("POST", "/v1/chat/completions"))
                    self.assertEqual(kwargs["headers"], {"Content-Type": "application/json"})
                    body = json.loads(kwargs["body"])
                    self.assertEqual(body["max_tokens"], 256)
                    self.assertEqual(body["model"], "fixture-local")
                    self.assertNotIn("synthetic-key", str(kwargs))
                    connection.close.assert_called_once()
            self.assertEqual(self.searches, [])
            self.assertEqual(self.requests, [])
