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

    async def click_visible(self, app, pilot, selector):
        from textual.widgets import Button
        button = app.screen.query_one(selector, Button)
        button.scroll_visible(animate=False)
        await pilot.pause()
        self.assertTrue(await pilot.click(button), selector)
        await pilot.pause()

    async def workspace(self, app, pilot, name):
        from founder_tui import FounderWorkspace
        await self.open_project(app, pilot, name)
        await self.click_visible(app, pilot, "#p_founder")
        self.assertIsInstance(app.screen, FounderWorkspace)

    async def enter_record(self, app, pilot, kind, fields):
        from founder_tui import FounderRecordForm, field_id
        from textual.widgets import Input, Select
        await self.click_visible(app, pilot, "#add-" + kind)
        self.assertIsInstance(app.screen, FounderRecordForm)
        for field, value in fields.items():
            control = app.screen.query_one("#" + field_id(field))
            self.assertIsInstance(control, (Input, Select))
            control.value = value
        await self.click_visible(app, pilot, "#record-save")

    async def test_offline_ui_complete_evidence_cycle_and_export_after_restart(self):
        from founder_tui import FounderWorkspace
        from founder_workflow import read_ledger
        from textual.widgets import Button, RichLog
        from textual.widgets import Input
        name = "Fictional operator"
        app = self.tui.VentureTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await self.create_project(app, pilot, name)
            self.assertIsInstance(app.screen, self.tui.MainScreen)
            await self.click_visible(app, pilot, "#p2")
            self.assertIsInstance(app.screen, self.tui.CanvasScreen)
            for field, value in {"idea": "Quote changes", "audience": "Synthetic operators",
                                 "problem": "Fixture"}.items():
                app.screen.query_one("#canvas_" + field, Input).value = value
            await self.click_visible(app, pilot, "#save_canvas")
            self.assertEqual(self.state.load_project(name)["idea"], "Quote changes")
            await self.click_visible(app, pilot, "#canvas-back")
            self.assertIsInstance(app.screen, self.tui.MainScreen)
            await self.click_visible(app, pilot, "#p_founder")
            self.assertIsInstance(app.screen, FounderWorkspace)
            for kind in ("evidence", "experiment", "result"):
                self.assertTrue(app.screen.query_one("#add-" + kind, Button).disabled)
            await self.enter_record(app, pilot, "stage", {"id": "s1", "stage": "validation"})
            self.assertIsInstance(app.screen, FounderWorkspace)
            await self.enter_record(app, pilot, "hypothesis", {"id": "h1", "domain": "customer",
                                    "claim": "Operators will review changed quotes", "impact": "high"})
            self.assertFalse(app.screen.query_one("#add-evidence", Button).disabled)
            await self.enter_record(app, pilot, "evidence", {"id": "e1", "hypothesis": "h1",
                                    "direction": "inconclusive", "method": "Fictional interview",
                                    "source": "Fixture A", "observed_on": "2026-12-26",
                                    "observation": "No actual customer interview"})
            await self.enter_record(app, pilot, "experiment", {"id": "x1", "hypothesis": "h1",
                                    "method": "Synthetic review", "metric": "Requests",
                                    "threshold": "At least 2 of 5", "deadline": "2026-12-27",
                                    "pass_action": "Review prototype", "fail_action": "Revise positioning"})
            self.assertFalse(app.screen.query_one("#add-result", Button).disabled)
            await self.enter_record(app, pilot, "result", {"id": "r1", "experiment": "x1",
                                    "observed_on": "2026-12-26", "measurement": "1 of 5",
                                    "outcome": "fail", "source": "Fictional fixture"})
            self.assertIsInstance(app.screen, FounderWorkspace)
            self.assertTrue(app.screen.query_one("#add-result", Button).disabled)
        records = read_ledger(str(self.db), name)
        self.assertEqual([r["kind"] for r in records],
                         ["stage", "hypothesis", "evidence", "experiment", "result"])
        self.assertEqual(records[-1]["measurement"], "1 of 5")
        restarted = self.tui.VentureTUI()
        async with restarted.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            await self.workspace(restarted, pilot, name)
            log = restarted.screen.query_one("#founder-ledger", RichLog)
            rendered = " ".join(line.text.strip() for line in log.lines)
            self.assertIn("contradiction reported", rendered)
            self.assertIn("Revise positioning", rendered)
            await self.click_visible(restarted, pilot, "#founder-export")
            reports = list(Path(self.state.reports_dir).glob("*.md"))
            self.assertEqual(len(reports), 1)
            contents = reports[0].read_bytes()
            self.assertIn(b"Revise positioning", contents)
            self.assertIn(b"Quote changes", contents)
            await self.click_visible(restarted, pilot, "#founder-export")
            self.assertEqual(len(list(Path(self.state.reports_dir).glob("*.md"))), 2)
            self.assertEqual(reports[0].read_bytes(), contents)
            await self.click_visible(restarted, pilot, "#founder-back")
            self.assertIsInstance(restarted.screen, self.tui.MainScreen)

    async def test_ui_invalid_record_retains_fields_and_cancel_does_not_write(self):
        from founder_tui import FounderRecordForm, FounderWorkspace
        from founder_workflow import read_ledger
        from textual.widgets import Input, Static, Select
        from textual.widgets._select import InvalidSelectValueError
        name = "Current project"
        for project, hyp in ((name, "current-h"), ("Other project", "other-h")):
            self.state.save_project(project, {"name": project})
            append_record(str(self.db), project, "hypothesis",
                          {"id": hyp, "domain": "customer", "claim": "Synthetic", "impact": "high"})
        app = self.tui.VentureTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await self.workspace(app, pilot, name)
            await self.click_visible(app, pilot, "#add-evidence")
            self.assertIsInstance(app.screen, FounderRecordForm)
            relation = app.screen.query_one("#record-hypothesis", Select)
            with self.assertRaises(InvalidSelectValueError):
                relation.value = "other-h"
            relation.value = "current-h"
            values = {"id": "e1", "method": "Synthetic note", "source": "Fixture",
                      "observed-on": "2026-02-30", "observation": "Preserve this draft"}
            for field, value in values.items():
                app.screen.query_one("#record-" + field, Input).value = value
            app.screen.query_one("#record-direction", Select).value = "support"
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderRecordForm)
            self.assertEqual(len(read_ledger(str(self.db), name)), 1)
            self.assertIn("YYYY-MM-DD", str(app.screen.query_one("#record-error", Static).render()))
            self.assertEqual(app.screen.query_one("#record-observation", Input).value, "Preserve this draft")
            app.screen.query_one("#record-observed-on", Input).value = "2026-12-26"
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderWorkspace)
            self.assertEqual(len(read_ledger(str(self.db), name)), 2)
            await self.click_visible(app, pilot, "#add-hypothesis")
            app.screen.query_one("#record-claim", Input).value = "Cancelled draft"
            await self.click_visible(app, pilot, "#record-cancel")
            self.assertIsInstance(app.screen, FounderWorkspace)
            self.assertEqual(len(read_ledger(str(self.db), name)), 2)
            self.assertEqual(len(read_ledger(str(self.db), "Other project")), 1)
