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

    def test_all_framework_choices_and_unknown_preserving_input_encoding(self):
        from founder_tui import framework_choices, serialize_model_inputs
        from founder_workflow import DOMAINS, MODEL_FIELDS, model_values
        from decimal import Decimal
        records = [{"kind": "hypothesis", "id": domain, "domain": domain} for domain in DOMAINS]
        pairs = {value for _, value in framework_choices(records)}
        self.assertEqual(pairs, {(domain, name) for name, (domain, _) in MODEL_FIELDS.items()})
        for name, (_, fields) in MODEL_FIELDS.items():
            with self.subTest(framework=name):
                encoded = serialize_model_inputs(name, {field: "" for field in fields})
                self.assertEqual(model_values(name, encoded), dict.fromkeys(fields))
        fields = MODEL_FIELDS["market_size"][1]
        values = dict.fromkeys(fields, "")
        values.update(currency="INR", total_customers="10", annual_price="100.250")
        decoded = model_values("market_size", serialize_model_inputs("market_size", values))
        self.assertEqual(decoded["annual_price"], Decimal("100.250"))
        self.assertIsNone(decoded["reachable_customers"])
        for invalid in ("not a number", "NaN", "true", "[1]", "1e9999999999999999999999"):
            values["annual_price"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                serialize_model_inputs("market_size", values)

    async def choose_framework(self, app, pilot, hypothesis, framework):
        from founder_tui import FrameworkChooser, FounderModelForm
        from textual.widgets import Select
        await self.click_visible(app, pilot, "#add-model")
        self.assertIsInstance(app.screen, FrameworkChooser)
        app.screen.query_one("#framework-choice", Select).value = (hypothesis, framework)
        await self.click_visible(app, pilot, "#framework-next")
        self.assertIsInstance(app.screen, FounderModelForm)

    async def test_ui_frameworks_and_brief_retain_validation_restart_and_export(self):
        from founder_tui import FounderModelForm, FounderRecordForm, FounderWorkspace, FrameworkChooser, field_id
        from founder_workflow import read_ledger, model_values, model_outputs, MODEL_FIELDS
        from textual.widgets import Button, Input, RichLog, Select, Static
        from textual.widgets._select import InvalidSelectValueError
        from decimal import Decimal
        name = "Fictional planning project"
        self.state.save_project(name, {"name": name, "idea": "Synthetic workflow"})
        self.state.save_project("Other project", {"name": "Other project"})
        for project, domain, hyp in ((name, "market", "h-market"),
                                       (name, "economics", "h-cost"),
                                       (name, "customer", "h-customer"),
                                       ("Other project", "market", "h-other")):
            append_record(str(self.db), project, "hypothesis",
                          {"id": hyp, "domain": domain, "claim": "Fictional assumptions", "impact": "high"})
        app = self.tui.VentureTUI()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            await self.workspace(app, pilot, name)
            self.assertFalse(app.screen.query_one("#add-model", Button).disabled)
            await self.click_visible(app, pilot, "#add-model")
            self.assertIsInstance(app.screen, FrameworkChooser)
            chooser = app.screen.query_one("#framework-choice", Select)
            for bad_value in (("h-other", "market_size"), ("h-customer", "market_size")):
                with self.assertRaises(InvalidSelectValueError):
                    chooser.value = bad_value
            chooser.value = ("h-market", "market_size")
            await self.click_visible(app, pilot, "#framework-next")
            self.assertIsInstance(app.screen, FounderModelForm)
            values = {"id": "m-market", "currency": "INR", "total_customers": "1000",
                      "reachable_customers": "1200", "initial_customers": "10", "annual_price": "100.25"}
            for key, value in values.items():
                app.screen.query_one("#" + field_id(key), Input).value = value
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderModelForm)
            self.assertIn("Inconsistent nested counts", str(app.screen.query_one("#record-error", Static).render()))
            self.assertEqual(app.screen.query_one("#record-annual-price", Input).value, "100.25")
            self.assertEqual(len(read_ledger(str(self.db), name)), 3)
            app.screen.query_one("#record-reachable-customers", Input).value = "100"
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderWorkspace)

            await self.choose_framework(app, pilot, "h-cost", "unit_economics")
            values = {"id": "m-economics", "currency": "INR", "price_per_unit": "100.1",
                      "variable_cost_per_unit": "30", "monthly_inflow": "0", "monthly_outflow": "100"}
            for key, value in values.items():
                app.screen.query_one("#" + field_id(key), Input).value = value
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderWorkspace)

            await self.choose_framework(app, pilot, "h-customer", "customer_job")
            for key, value in {"id": "m-job", "segment": "Fictional operators",
                               "job": "Review quote changes"}.items():
                app.screen.query_one("#" + field_id(key), Input).value = value
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderWorkspace)

            await self.click_visible(app, pilot, "#add-brief")
            self.assertIsInstance(app.screen, FounderRecordForm)
            self.assertEqual(app.screen.kind, "brief")
            app.screen.query_one("#record-hypothesis", Select).value = "h-customer"
            values = {"id": "b1", "audience": "Fictional operators", "problem": "Quote confusion",
                      "hook": "One date changes", "before": "Manual log", "after": "One revised quote",
                      "action": "Open review", "benefit": "Clearer records", "cta": "Review sample",
                      "caption": "Fictional example", "source": "Invented fixture only",
                      "format": "15-second concept", "owner": "Fictional role", "next_date": "2026-12-27"}
            for key, value in values.items():
                app.screen.query_one("#" + field_id(key), Input).value = value
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderRecordForm)
            self.assertIn("rights must be nonempty", str(app.screen.query_one("#record-error", Static).render()))
            self.assertEqual(app.screen.query_one("#record-hook", Input).value, "One date changes")
            app.screen.query_one("#record-rights", Input).value = "Original fictional material; no publication authorized"
            await self.click_visible(app, pilot, "#record-save")
            self.assertIsInstance(app.screen, FounderWorkspace)

        records = {record["id"]: record for record in read_ledger(str(self.db), name)}
        self.assertEqual(len(records), 7)
        market = model_values("market_size", records["m-market"]["inputs"])
        self.assertEqual(market["annual_price"], Decimal("100.25"))
        self.assertEqual(model_outputs("market_size", market)["TAM annual"], "100250.00")
        economics = model_values("unit_economics", records["m-economics"]["inputs"])
        self.assertIsNone(economics["cash"])
        self.assertEqual(model_outputs("unit_economics", economics)["Contribution per unit"], "70.10")
        self.assertEqual(model_outputs("unit_economics", economics)["Runway months"], "unknown (missing input)")
        job = model_values("customer_job", records["m-job"]["inputs"])
        self.assertEqual(job["job"], "Review quote changes")
        self.assertIsNone(job["pain"])
        self.assertEqual(records["b1"]["rights"], "Original fictional material; no publication authorized")
        self.assertEqual(len(read_ledger(str(self.db), "Other project")), 1)

        restarted = self.tui.VentureTUI()
        async with restarted.run_test(size=(120, 36)) as pilot:
            await pilot.pause()
            await self.workspace(restarted, pilot, name)
            log = restarted.screen.query_one("#founder-ledger", RichLog)
            rendered = " ".join(line.text.strip() for line in log.lines)
            self.assertIn("100250.00", rendered)
            self.assertIn("70.10", rendered)
            self.assertIn("Review quote changes", rendered)
            self.assertIn("not published or submitted", rendered)
            await self.click_visible(restarted, pilot, "#founder-export")
            report = next(Path(self.state.reports_dir).glob("*.md")).read_text()
            self.assertIn("100250.00", report)
            self.assertIn("Review quote changes", report)
            self.assertIn("Original fictional material", report)
            self.assertIn("Draft marketing/demo briefs", report)

    async def test_all_twelve_frameworks_save_restart_review_and_export(self):
        """Enter all existing models, reject invalid saves, restart and export."""
        from decimal import Decimal
        from founder_workflow import MODEL_FIELDS, NUMERIC, model_values, model_outputs, read_ledger
        from founder_tui import FounderWorkspace, FounderModelForm, field_id
        from textual.widgets import Button, Input, Static, RichLog

        # Deliberately fictional values; no actual market / financial claims.
        SCENARIOS = {
            "customer_job": {"segment":"FixtureSegment","context":"Shared workshop","job":"Review changed work order","workaround":"Notebook","pain":"Lost version","desired_outcome":"Trace changes"},
            "business_model": {"segment":"FixtureMicrobusiness","value":"Order tracking","channel":"Referral","relationship":"Office help","revenue":"Subscription test","resources":"Local work queue","activities":"Validate requests","partners":"Workshop","costs":"Hosting"},
            "alternatives": {"alternative":"FixtureSpreadsheet","switching_cost":"Relearn form","differentiator":"Audit trail","proof_needed":"One order demo"},
            "market_size": {"currency":"INR","total_customers":"2400","reachable_customers":"130","initial_customers":"10","annual_price":"125.5"},
            "mvp_priority": {"feature":"FixtureAudit","reach":"120","impact":"2","confidence":"0.75","effort_days":"3"},
            "funnel": {"channel":"FixtureReferral","exposures":"200","leads":"50","sales":"10","acquisition_cost":"1000","currency":"USD"},
            "unit_economics": {"currency":"USD","price_per_unit":"100","variable_cost_per_unit":"30.25","cash":"1200","monthly_inflow":"200","monthly_outflow":"400"},
            "activation_retention": {"cohort":"FixtureTrial","period":"Month one","eligible_users":"100","activated_users":"50","returning_activated_users":"20"},
            "operations": {"activity":"FixtureReceive","owner":"Coordinator","capacity":"Twenty orders","bottleneck":"Manual checking"},
            "risk_register": {"risk":"FixtureLeak","affected_users":"Operators","control":"Local storage","review_needed":"Access audit"},
            "investor_story": {"customer_problem":"FixtureDuplicate","evidence":"Synthetic rehearsal only","business_model":"Trial","milestone":"Prototype","funding_need":"Not yet known","use_of_funds":"Testing"},
            "pricing": {"buyer":"FixtureBuyer","offer":"Workflow trial","currency":"EUR","proposed_price":"27.45","price_test":"Trial interview","comparison":"Spreadsheet"}
        }
        NEGATIVE = {
            "market_size": ("reachable_customers","2401","Inconsistent nested counts"),
            "mvp_priority": ("confidence","1.01","confidence is a fraction"),
            "funnel": ("sales","51","Inconsistent nested counts"),
            "unit_economics": ("variable_cost_per_unit","-1","nonnegative"),
            "activation_retention": ("returning_activated_users","51","Inconsistent nested counts"),
            "pricing": ("currency","usd","three-letter uppercase"),
        }
        OUTPUTS = {
            "market_size": {"TAM annual":"301200.00","SAM annual":"16315.00","SOM annual":"1255.00"},
            "mvp_priority": {"RICE-style ranking (reach × impact × confidence / effort days)":"60.00"},
            "funnel":{"Lead conversion fraction":"0.25","Sales conversion fraction":"0.20","Cost per acquired customer":"100.00"},
            "unit_economics":{"Contribution per unit":"69.75","Contribution margin fraction":"0.70","Monthly net burn":"200.00","Runway months":"6.00"},
            "activation_retention":{"Activation fraction":"0.50","Activated-cohort retention fraction":"0.40"}
        }

        name="Synthetic independent framework project"
        self.assertEqual(set(SCENARIOS),set(MODEL_FIELDS))
        app=self.tui.VentureTUI()
        async with app.run_test(size=(80,24)) as pilot:
            await pilot.pause()
            await self.create_project(app,pilot,name)
            await self.click_visible(app,pilot,"#p_founder")
            self.assertIsInstance(app.screen,FounderWorkspace)
            for framework,(domain,fields) in MODEL_FIELDS.items():
                hyp="hyp-"+framework.replace("_","-")
                await self.enter_record(app,pilot,"hypothesis",{"id":hyp,"domain":domain,"claim":"Synthetic assumption "+framework,"impact":"medium"})
                model="model-"+framework.replace("_","-")
                await self.choose_framework(app,pilot,hyp,framework)
                self.assertIsInstance(app.screen,FounderModelForm)
                vals=SCENARIOS[framework]
                self.assertEqual(set(vals),set(fields))
                # All actual widgets filled, with save via Textual's Pilot. No calls to append_record.
                app.screen.query_one("#record-id",Input).value=model
                for key,value in vals.items(): app.screen.query_one("#"+field_id(key),Input).value=value
                before=read_ledger(str(self.db),name)
                # Test real domain-specific invalid constraints when provided; other text-only
                # models have no required field (blank = unknown), so use common ID boundary.
                field,bad,error=NEGATIVE.get(framework,("id","invalid id","ASCII"))
                app.screen.query_one("#"+field_id(field),Input).value=bad
                await self.click_visible(app,pilot,"#record-save")
                self.assertIsInstance(app.screen,FounderModelForm)
                self.assertIn(error,str(app.screen.query_one("#record-error",Static).render()))
                self.assertEqual(read_ledger(str(self.db),name),before)
                for key,value in vals.items():
                    if key!=field:self.assertEqual(app.screen.query_one("#"+field_id(key),Input).value,value)
                app.screen.query_one("#"+field_id(field),Input).value=model if field=="id" else vals[field]
                # Textual ignores repeat mouse clicks during its active button effect.
                # Observe readiness rather than relying on CPU/load-dependent timing.
                save = app.screen.query_one("#record-save", Button)
                for _ in range(40):
                    if not save.has_class("-active"):
                        break
                    await pilot.pause(0.05)
                self.assertFalse(save.has_class("-active"), f"{framework}: Save stayed active")
                await self.click_visible(app,pilot,"#record-save")
                if isinstance(app.screen, FounderModelForm):
                    self.fail(f"{framework}: corrected Save did not finish: "
                              + str(app.screen.query_one("#record-error", Static).render()))
                self.assertIsInstance(app.screen,FounderWorkspace, framework)
                row=read_ledger(str(self.db),name)[-1]
                self.assertEqual((row["id"],row["kind"],row["hypothesis"],row["framework"],row["framework_version"]),(model,"model",hyp,framework,1))
                expected={k:Decimal(v) if k in NUMERIC else v for k,v in vals.items()}
                self.assertEqual(model_values(framework,row["inputs"]),expected)
                self.assertEqual(model_outputs(framework,expected),OUTPUTS.get(framework,{}))
        restarted=self.tui.VentureTUI()
        async with restarted.run_test(size=(120,36)) as pilot:
            await pilot.pause()
            await self.workspace(restarted,pilot,name)
            log=restarted.screen.query_one("#founder-ledger",RichLog)
            rendered=" ".join(line.text.strip() for line in log.lines)
            await self.click_visible(restarted,pilot,"#founder-export")
            reports=list(Path(self.state.reports_dir).glob("*.md"))
            self.assertEqual(len(reports),1)
            report=reports[0].read_text()
            for framework,values in SCENARIOS.items():
                model="model-"+framework.replace("_","-")
                self.assertIn(model,rendered)
                self.assertIn(model,report)
                for key,value in OUTPUTS.get(framework,{}).items():
                    self.assertIn(value,rendered)
                    self.assertIn(value,report)
                # Unique free-text marker should survive review and export, except purely numeric/economics.
                markers=[v for v in values.values() if v.startswith("Fixture")]
                for value in markers:
                    self.assertIn(value,rendered)
                    self.assertIn(value,report)
                row=next(r for r in read_ledger(str(self.db),name) if r["id"]==model)
                self.assertEqual(model_values(framework,row["inputs"]),{k:Decimal(v) if k in NUMERIC else v for k,v in values.items()})
            self.assertEqual(len(read_ledger(str(self.db),name)),24)
