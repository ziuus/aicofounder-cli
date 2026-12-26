"""Session-only provider selection: no network, real accounts or user data."""
import importlib.util
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HAS_TUI = all(importlib.util.find_spec(name) is not None
              for name in ("textual", "rich", "groq", "ddgs", "httpx"))

class ProviderCLITests(unittest.TestCase):
    def test_listing_and_invalid_arg_without_dependencies(self):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": "/tmp", "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run([sys.executable, str(ROOT/"main.py"), "--providers"],
                                capture_output=True, text=True, env=env, timeout=10)
        self.assertEqual(result.returncode, 0)
        for text in ("offline", "local", "groq", "disabled"):
            self.assertIn(text, result.stdout)
        for args in (["--provider"], ["--provider", "rocketagent"], ["--provider", "lightweight"],
                     ["--provider", "groq", "--founder"]):
            result = subprocess.run([sys.executable, str(ROOT/"main.py"), *args],
                                    capture_output=True, text=True, env=env, timeout=10)
            self.assertEqual(result.returncode, 2)

@unittest.skipUnless(HAS_TUI, "install optional TUI dependencies")
class ProviderSelectionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start(); self.addCleanup(env.stop)
        guard = patch.object(socket.socket, "connect", side_effect=AssertionError("no network allowed"))
        guard.start(); self.addCleanup(guard.stop)

    async def test_switch_without_key_and_no_implicit_fallback(self):
        import agent_manager
        with patch.object(agent_manager, "Groq") as unused:
            manager = agent_manager.VentureAgentManager()
            self.assertEqual(manager.selected_engine, "offline")
            manager.set_engine("local")
            self.assertEqual(manager.selected_engine, "local")
            self.assertIn("not configured", manager.provider_status())
            with self.assertRaises(agent_manager.ProviderError): _ = manager.current_engine
            manager.set_engine("groq")
            self.assertIn("not configured", manager.provider_status())
            with self.assertRaises(agent_manager.ProviderError): _ = manager.current_engine
            with self.assertRaises(agent_manager.ProviderError): manager.set_engine("lightweight")
            self.assertEqual(manager.selected_engine, "groq")
            manager.set_engine("offline")
            self.assertIn("Offline", manager.provider_status())
            unused.assert_not_called()

    async def test_actual_ui_changes_provider_then_returns_and_preserves_state(self):
        import venture_tui
        import agent_manager
        from state_manager import StateManager
        from textual.widgets import Button, Static
        from rich.text import Text
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "AICOFOUNDER_LOCAL_URL": "http://127.0.0.1:17938/v1",
            "AICOFOUNDER_LOCAL_MODEL": "fictional-model",
            "GROQ_API_KEY": "synthetic-secret"
        }), patch.object(agent_manager, "Groq") as cloud:
            db = str(Path(folder)/"projects.db")
            state = StateManager(db)
            original = {"name":"Fixture","idea":"fictional startup","validation_report":"Existing result"}
            state.save_project("Fixture",original)
            with patch.object(venture_tui, "StateManager", return_value=state):
                app = venture_tui.VentureTUI()
                async with app.run_test(size=(80,24)) as pilot:
                    await pilot.pause()
                    self.assertTrue(await pilot.click("#project-0")); await pilot.pause()
                    self.assertTrue(await pilot.click("#p_provider")); await pilot.pause()
                    self.assertTrue(app.screen.query_one("#provider-lightweight",Button).disabled)
                    cloud.assert_not_called()
                    async def click_visible(selector):
                        target=app.screen.query_one(selector,Button)
                        target.scroll_visible(animate=False); await pilot.pause()
                        self.assertTrue(await pilot.click(target)); await pilot.pause()
                    await click_visible("#provider-local")
                    self.assertEqual(app.agent_manager.selected_engine,"local")
                    self.assertIn("connection not verified",app.agent_manager.provider_status())
                    cloud.assert_not_called()
                    await click_visible("#provider-groq")
                    self.assertEqual(app.agent_manager.selected_engine,"groq")
                    self.assertIn("connection not verified",app.agent_manager.provider_status())
                    cloud.assert_called_once()
                    cloud.return_value.chat.completions.create.assert_not_called()
                    await click_visible("#provider-offline")
                    self.assertEqual(app.agent_manager.selected_engine,"offline")
                    cloud.return_value.close.assert_called_once()
                    self.assertIsNone(app.agent_manager.engines["groq"].api_key)
                    await click_visible("#provider-back")
                    self.assertIsInstance(app.screen,venture_tui.MainScreen)
                    self.assertIn("Offline",str(app.screen.query_one("#status-indicator",Static).render()))
                self.assertEqual(StateManager(db).load_project("Fixture"),original)
            self.assertEqual(agent_manager.VentureAgentManager().selected_engine,"offline")

    async def test_cli_explicit_override_without_mutating_environment(self):
        import main, venture_tui
        with patch.dict(os.environ,{"AICOFOUNDER_PROVIDER":"local"}), \
                patch.object(sys,"argv",["main.py","--provider","offline"]), \
                patch.object(venture_tui,"main") as launch:
            self.assertEqual(main.main(),0)
            launch.assert_called_once_with(provider="offline")
            self.assertEqual(os.environ["AICOFOUNDER_PROVIDER"],"local")
