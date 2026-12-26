"""Provider-free Textual entry and review of the existing founder ledger."""
import sqlite3
import uuid

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Button, Input, Label, RichLog, Select, Static

from founder_workflow import DOMAINS, FIELDS, STAGE_FOCUS, append_record, read_ledger, render_ledger


RECORD_TITLES = {
    "stage": "Set stage",
    "hypothesis": "Add hypothesis",
    "evidence": "Record evidence",
    "experiment": "Plan experiment",
    "result": "Record result",
}
CHOICES = {
    "stage": [(stage.title(), stage) for stage in STAGE_FOCUS],
    "domain": [(title, domain) for domain, (title, _) in DOMAINS.items()],
    "impact": [("Low", "low"), ("Medium", "medium"), ("High", "high")],
    "direction": [("Supports", "support"), ("Contradicts", "contradict"), ("Inconclusive", "inconclusive")],
    "outcome": [("Passed threshold", "pass"), ("Failed threshold", "fail"), ("Inconclusive", "inconclusive")],
}
LABELS = {
    "id": "Record ID (unique within this project)",
    "claim": "Claim to test",
    "hypothesis": "Related hypothesis",
    "experiment": "Related experiment",
    "observed_on": "Observation date (YYYY-MM-DD)",
    "deadline": "Deadline (YYYY-MM-DD)",
    "pass_action": "Action if threshold passes",
    "fail_action": "Action if threshold fails",
    "source": "Source / provenance",
    "measurement": "Actual measurement",
}
DATE_FIELDS = {"observed_on", "deadline"}


def field_id(field: str) -> str:
    return "record-" + field.replace("_", "-")


def relation_choices(records, kind):
    completed = {record["experiment"] for record in records if record["kind"] == "result"}
    return [
        (Text(f"{record['id']}: {record.get('claim', record.get('method', ''))[:72]}"), record["id"])
        for record in records
        if record["kind"] == kind and (kind != "experiment" or record["id"] not in completed)
    ]


class FounderWorkspace(Screen):
    """One project’s local ledger; actions depend on real saved records."""

    DEFAULT_CSS = """
    FounderWorkspace #founder-title { height: auto; padding: 0 1; text-style: bold; }
    FounderWorkspace #founder-status { height: auto; max-height: 3; padding: 0 1; }
    FounderWorkspace #founder-workspace { height: 1fr; }
    FounderWorkspace #founder-actions { width: 26; height: 1fr; padding: 0 1; }
    FounderWorkspace #founder-actions Button { width: 100%; margin-bottom: 1; }
    FounderWorkspace #founder-ledger { width: 1fr; height: 1fr; border: solid #30363d; }
    FounderWorkspace #founder-back { height: 3; }
    """

    def __init__(self, state_manager, project_name):
        super().__init__()
        self.state_manager = state_manager
        self.project_name = project_name

    def compose(self) -> ComposeResult:
        yield Label(Text("Founder decisions · ").append(self.project_name), id="founder-title")
        yield Static("Local records only. No AI requests or independent validation.", id="founder-status")
        with Horizontal(id="founder-workspace"):
            with VerticalScroll(id="founder-actions"):
                for kind, title in RECORD_TITLES.items():
                    yield Button(title, id=f"add-{kind}")
                yield Button("Export report", id="founder-export", variant="success")
            yield RichLog(id="founder-ledger", wrap=True, markup=False, min_width=1, auto_scroll=False)
        yield Button("Back to project", id="founder-back")

    def refresh_ledger(self) -> None:
        log = self.query_one("#founder-ledger", RichLog)
        log.clear()
        try:
            records = read_ledger(self.state_manager.db_path, self.project_name)
            log.write(Text(render_ledger(records)), scroll_end=False)
        except (ValueError, sqlite3.Error, KeyError, TypeError):
            self.query_one("#founder-status", Static).update(
                "Unable to read this project's ledger. Return without making changes."
            )
            for button in self.query("#founder-actions Button"):
                button.disabled = True
            return
        has_hypothesis = bool(relation_choices(records, "hypothesis"))
        self.query_one("#add-stage", Button).disabled = False
        self.query_one("#add-hypothesis", Button).disabled = False
        self.query_one("#founder-export", Button).disabled = False
        for kind in ("evidence", "experiment"):
            self.query_one(f"#add-{kind}", Button).disabled = not has_hypothesis
        self.query_one("#add-result", Button).disabled = not bool(relation_choices(records, "experiment"))

    def on_mount(self) -> None:
        self.refresh_ledger()

    def on_screen_resume(self) -> None:
        self.refresh_ledger()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        action = event.button.id
        if action == "founder-back":
            self.app.pop_screen()
        elif action == "founder-export":
            try:
                path = self.state_manager.export_report(self.project_name)
                if path == "Project not found.":
                    raise ValueError("Project not found")
                self.query_one("#founder-status", Static).update(Text(f"Saved local report: {path}"))
            except (ValueError, sqlite3.Error, OSError):
                self.query_one("#founder-status", Static).update("Report not saved. Existing reports were not replaced.")
        elif action and action.startswith("add-"):
            kind = action.removeprefix("add-")
            if kind in RECORD_TITLES:
                try:
                    records = read_ledger(self.state_manager.db_path, self.project_name)
                except (ValueError, sqlite3.Error):
                    self.query_one("#founder-status", Static).update("Project unavailable. No record saved.")
                    return
                relation = {"evidence": "hypothesis", "experiment": "hypothesis", "result": "experiment"}.get(kind)
                if relation and not relation_choices(records, relation):
                    self.query_one("#founder-status", Static).update("Required record unavailable. Review the ledger first.")
                    self.refresh_ledger()
                    return
                self.app.push_screen(FounderRecordForm(self.state_manager, self.project_name, kind, records))


class FounderRecordForm(Screen):
    """A bounded local form, sharing the canonical CLI validation and storage."""

    DEFAULT_CSS = """
    FounderRecordForm #record-title { height: auto; padding: 0 1; text-style: bold; }
    FounderRecordForm #record-fields { height: 1fr; padding: 0 1; }
    FounderRecordForm #record-fields Label { height: auto; margin-top: 1; }
    FounderRecordForm #record-fields Input, FounderRecordForm #record-fields Select { width: 100%; }
    FounderRecordForm #record-error { height: auto; max-height: 4; padding: 0 1; color: #ff8b8b; }
    FounderRecordForm #record-actions { height: 3; }
    FounderRecordForm #record-actions Button { width: 1fr; }
    """

    def __init__(self, state_manager, project_name, kind, records):
        super().__init__()
        self.state_manager = state_manager
        self.project_name = project_name
        self.kind = kind
        self.records = records

    def compose(self) -> ComposeResult:
        yield Label(Text(RECORD_TITLES[self.kind] + " · ").append(self.project_name), id="record-title")
        with VerticalScroll(id="record-fields"):
            for field in FIELDS[self.kind]:
                ident = field_id(field)
                yield Label(LABELS.get(field, field.replace("_", " ").capitalize()))
                if field in CHOICES:
                    yield Select(CHOICES[field], prompt="Choose", id=ident)
                elif field in ("hypothesis", "experiment"):
                    options = relation_choices(self.records, field)
                    yield Select(options, prompt="Choose existing record", id=ident)
                else:
                    default = f"{self.kind}-{uuid.uuid4().hex[:10]}" if field == "id" else ""
                    yield Input(value=default, placeholder="YYYY-MM-DD" if field in DATE_FIELDS else "",
                                max_length=80 if field == "id" else 2000, id=ident)
        yield Static("", id="record-error")
        with Horizontal(id="record-actions"):
            yield Button("Save local record", id="record-save", variant="success")
            yield Button("Cancel (discard input)", id="record-cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "record-cancel":
            self.app.pop_screen()
            return
        if event.button.id != "record-save":
            return
        data = {}
        for field in FIELDS[self.kind]:
            control = self.query_one("#" + field_id(field))
            value = control.value
            data[field] = value if isinstance(value, str) else ""
        try:
            append_record(self.state_manager.db_path, self.project_name, self.kind, data)
        except ValueError as error:
            self.query_one("#record-error", Static).update(Text(str(error)))
            return
        except (sqlite3.Error, OSError):
            self.query_one("#record-error", Static).update("Could not save local record. No successful save confirmed.")
            return
        self.app.notify("Local record saved.")
        self.app.pop_screen()
