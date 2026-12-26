"""Real Textual interaction tests; no provider credentials, network or user DB."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from founder_workflow import append_record
from state_manager import StateManager


HAS_TUI = all(importlib.util.find_spec(package) is not None
              for package in ("textual", "rich", "groq", "dotenv"))


@unittest.skipUnless(HAS_TUI, "install the declared optional TUI dependencies")
class ProjectTUITests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "projects.db"
        self.state = StateManager(str(self.db))
        # Never load even a developer's local .env in a UI test.
        env = patch.dict(os.environ, {"PYTHON_DOTENV_DISABLED": "1"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        dotenv = patch("dotenv.load_dotenv", return_value=False)
        dotenv.start()
        self.addCleanup(dotenv.stop)
        import venture_tui
        self.tui = venture_tui
        storage = patch.object(venture_tui, "StateManager",
                               side_effect=lambda: StateManager(str(self.db)))
        storage.start()
        self.addCleanup(storage.stop)

    async def create_project(self, app, pilot, name):
        from textual.widgets import Input
        app.screen.query_one("#new_name", Input).value = name
        self.assertTrue(await pilot.click("#create_btn"))
        await pilot.pause()

    async def return_to_hub(self, app, pilot):
        from textual.widgets import Button
        app.screen.query_one("#p_switch", Button).scroll_visible(animate=False)
        await pilot.pause()
        self.assertTrue(await pilot.click("#p_switch"))
        await pilot.pause()
        self.assertIsInstance(app.screen, self.tui.ProjectScreen)

    async def open_project(self, app, pilot, name):
        button = next(b for b in app.screen.query(self.tui.ProjectButton)
                      if b.project_name == name)
        button.scroll_visible(animate=False)
        await pilot.pause()
        self.assertTrue(await pilot.click(button))
        await pilot.pause()
        self.assertIsInstance(app.screen, self.tui.MainScreen)
        self.assertEqual(app.screen.current_project["name"], name)

    async def test_create_switch_and_reopen_normal_name_small_terminal(self):
        name = "Trip change desk"
        app = self.tui.VentureTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            self.assertIsInstance(app.screen, self.tui.ProjectScreen)
            self.assertEqual(list(app.screen.query(self.tui.ProjectButton)), [])
            await self.create_project(app, pilot, name)
            self.assertIsInstance(app.screen, self.tui.MainScreen)
            self.assertEqual(app.screen.current_project["name"], name)
            await self.return_to_hub(app, pilot)
            await self.open_project(app, pilot, name)
        self.assertEqual(self.state.list_projects(), [name])
        restarted = self.tui.VentureTUI()
        async with restarted.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await self.open_project(restarted, pilot, name)

    async def test_literal_names_and_existing_ledger_review(self):
        from textual.widgets import RichLog
        names = ["Trip change desk", "load_[bold] Café"]
        for name in names:
            self.state.save_project(name, {"name": name, "idea": name})
        append_record(str(self.db), names[1], "hypothesis",
                      {"id": "h1", "domain": "customer",
                       "claim": "Fictional task evidence", "impact": "high"})
        app = self.tui.VentureTUI()
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            buttons = list(app.screen.query(self.tui.ProjectButton))
            self.assertEqual(len({button.id for button in buttons}), 2)
            button = next(b for b in buttons if b.project_name == names[1])
            self.assertIn(names[1], str(button.label))
            await self.open_project(app, pilot, names[1])
            self.assertTrue(await pilot.click("#chat_send"))
            await pilot.pause()
            log = app.screen.query_one("#main_chat", RichLog)
            self.assertIn("Fictional task evidence", "\n".join(line.text for line in log.lines))
            await self.return_to_hub(app, pilot)
            await self.open_project(app, pilot, names[0])
            self.assertTrue(await pilot.click("#chat_send"))
            await pilot.pause()
            log = app.screen.query_one("#main_chat", RichLog)
            self.assertNotIn("Fictional task evidence", "\n".join(line.text for line in log.lines))

    async def test_duplicate_create_preserves_existing_record(self):
        name = "Existing project"
        original = {"name": name, "idea": "Retain this", "custom": {"a": 1}}
        self.state.save_project(name, original)
        app = self.tui.VentureTUI()
        async with app.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            await self.create_project(app, pilot, name)
            self.assertIsInstance(app.screen, self.tui.ProjectScreen)
            self.assertEqual(self.state.load_project(name), original)
            await self.open_project(app, pilot, name)
            self.assertEqual(app.screen.current_project["custom"], {"a": 1})
