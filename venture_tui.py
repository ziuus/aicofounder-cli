import asyncio
from textual.app import App, ComposeResult
from textual.widgets import Header, Footer, Static, Button, RichLog, Input, ProgressBar, Label
from textual.containers import Container, VerticalScroll, Horizontal, Vertical
from textual.binding import Binding
from textual.screen import Screen
from textual.reactive import reactive
from textual.worker import Worker, WorkerState
from rich.text import Text

if __package__:
    from .state_manager import StateManager
    from .agent_manager import VentureAgentManager, ProviderError, require_text
else:
    from state_manager import StateManager
    from agent_manager import VentureAgentManager, ProviderError, require_text

# --- Modern Components ---

class MissionHeader(Static):
    """A sleek, modern header with dynamic status."""
    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Label("🚀 [bold]Venture[/bold] | Mission Control", id="app-title")
            yield Static(self.app.agent_manager.provider_status(), id="status-indicator")

# --- Phase Screens (Modernized) ---

class BasePhaseScreen(Screen):
    BINDINGS = [Binding("escape", "phase_back", "Back")]
    DEFAULT_CSS = """
    BasePhaseScreen .main-container { grid-size: 2 1; height: 1fr; }
    BasePhaseScreen #phase-back { height: 3; }
    """
    def __init__(self, state_manager: StateManager, agent_manager: VentureAgentManager, current_project: dict):
        super().__init__()
        self.state_manager = state_manager
        self.agent_manager = agent_manager
        self.current_project = current_project
        self.provider_busy = False

    def action_phase_back(self) -> None:
        if self.provider_busy:
            self.notify_user("Wait for the current AI request to finish.", severity="warning")
        else:
            self.app.pop_screen()

    def try_begin_provider(self) -> bool:
        if self.provider_busy:
            self.notify_user("An AI request is already running.", severity="warning")
            return False
        self.provider_busy = True
        return True

    def finish_provider(self) -> None:
        self.provider_busy = False
        self.query_one("#status-indicator", Static).update(
            Text(self.agent_manager.provider_status())
        )

    def save_analysis(self, **fields) -> None:
        candidate = dict(self.current_project)
        candidate.update(fields)
        self.state_manager.save_project(self.current_project["name"], candidate)
        self.current_project.update(fields)

    def notify_user(self, message: str, title: str = "Info", severity: str = "information"):
        self.app.notify(message, title=title, severity=severity)

class IdeaDiscoveryScreen(BasePhaseScreen):
    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(classes="main-container"):
            with VerticalScroll(id="input-area", classes="glass-panel"):
                yield Static("[bold cyan]0. Reverse Discovery[/bold cyan]\nFind gaps based on your profile.")
                yield Label("Your Skills", classes="field-label")
                self.skills_input = Input(placeholder="Python, Rust, UX Design...", value=self.current_project.get("user_skills", ""))
                yield self.skills_input
                yield Label("Interests", classes="field-label")
                self.interests_input = Input(placeholder="Fintech, Space, Web3...", value=self.current_project.get("user_interests", ""))
                yield self.interests_input
                yield Button("Generate Opportunities", variant="primary", id="find_ideas_button")
                yield ProgressBar(total=100, id="discovery_progress", classes="hidden")
            
            with Vertical(id="display-area", classes="glass-panel"):
                yield Label("AI Strategy Suggestions", classes="section-title")
                self.output_log = RichLog(id="ideas_log", wrap=True, highlight=True, markup=True)
                yield self.output_log
        yield Button("Back", id="phase-back")
        yield Footer()

    def on_mount(self) -> None:
        if self.current_project.get("generated_ideas"):
            self.output_log.write(Text(str(self.current_project["generated_ideas"])))

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "phase-back":
            self.action_phase_back()
            return
        if self.provider_busy:
            return
        if event.button.id == "find_ideas_button":
            skills = self.skills_input.value.strip()
            interests = self.interests_input.value.strip()
            if not skills and not interests:
                self.notify_user("Please enter your profile data.", severity="error")
                return
            
            if not self.try_begin_provider():
                return
            self.query_one("#discovery_progress").remove_class("hidden")
            self.output_log.clear()
            self.output_log.write("[bold cyan]Consulting the Strat-Agent...[/bold cyan]\n")
            self.run_worker(self.perform_discovery(skills, interests))

    async def perform_discovery(self, skills: str, interests: str):
        try:
            # FIX: Using asyncio.to_thread for blocking agent calls
            ideas = await asyncio.to_thread(self.agent_manager.current_engine.find_ideas, skills, interests)
            ideas = require_text(ideas)
            self.save_analysis(generated_ideas=ideas, user_skills=skills, user_interests=interests)
            self.output_log.write(Text(ideas))
        except Exception as e:
            self.output_log.write(Text("Discovery Error: " + (str(e) if isinstance(e, ProviderError) else "operation failed; previous result unchanged."), style="red"))
        finally:
            self.query_one("#discovery_progress").add_class("hidden")
            self.finish_provider()

class ResearchScreen(BasePhaseScreen):
    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(classes="main-container"):
            with VerticalScroll(id="research-controls", classes="glass-panel"):
                yield Static("[bold cyan]1. Deep Research[/bold cyan]\nAutonomous market gap analysis.")
                self.query_input = Input(placeholder="Describe market or problem...", value=self.current_project.get("research_query", ""))
                yield self.query_input
                yield Button("Launch Scrapers", variant="primary", id="start_research_button")
                yield ProgressBar(total=100, id="research_progress", classes="hidden")
            
            with Vertical(id="research-display", classes="glass-panel"):
                yield Label("Market Intelligence", classes="section-title")
                self.output_log = RichLog(id="research_log", wrap=True, highlight=True, markup=True)
                yield self.output_log
        yield Button("Back", id="phase-back")
        yield Footer()

    def on_mount(self) -> None:
        if self.current_project.get("research_data"):
            self.output_log.write(Text(str(self.current_project["research_data"])))

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "phase-back":
            self.action_phase_back()
            return
        if self.provider_busy:
            return
        if event.button.id == "start_research_button":
            query = self.query_input.value.strip()
            if query and self.try_begin_provider():
                self.query_one("#research_progress").remove_class("hidden")
                self.output_log.clear()
                self.output_log.write(Text(f"Scouring web for: {query}...", style="cyan"))
                self.run_worker(self.perform_research(query))

    async def perform_research(self, query: str):
        try:
            results = await asyncio.to_thread(self.agent_manager.current_engine.perform_research, query)
            results = require_text(results)
            self.save_analysis(research_data=results, research_query=query)
            self.output_log.write(Text(results))
        except Exception as e:
            self.output_log.write(Text("Research Error: " + (str(e) if isinstance(e, ProviderError) else "operation failed; previous result unchanged."), style="red"))
        finally:
            self.query_one("#research_progress").add_class("hidden")
            self.finish_provider()

class CanvasScreen(BasePhaseScreen):
    DEFAULT_CSS = """
    CanvasScreen .main-container { grid-size: 2 1; grid-columns: 1fr 1fr; }
    CanvasScreen #canvas-back { height: 3; }
    """

    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(classes="main-container"):
            with VerticalScroll(classes="glass-panel"):
                yield Static("[bold cyan]Project basics[/bold cyan]\nDescribe the idea, audience and problem.")
                yield Label("Idea", classes="field-label")
                self.idea_input = Input(value=self.current_project.get("idea", ""), id="canvas_idea")
                yield self.idea_input
                yield Label("Target audience", classes="field-label")
                self.audience_input = Input(value=self.current_project.get("audience", ""), id="canvas_audience")
                yield self.audience_input
                yield Label("Problem", classes="field-label")
                self.problem_input = Input(value=self.current_project.get("problem", ""), id="canvas_problem")
                yield self.problem_input
                yield Button("Save locally", variant="primary", id="save_canvas")

            with VerticalScroll(classes="glass-panel"):
                yield Label("Saved project details", classes="section-title")
                self.summary = Static(id="canvas_summary")
                yield self.summary
        yield Button("Back (discard unsaved)", id="canvas-back")
        yield Footer()

    def on_mount(self) -> None:
        self.update_summary()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save_canvas":
            self.current_project["idea"] = self.idea_input.value.strip()
            self.current_project["audience"] = self.audience_input.value.strip()
            self.current_project["problem"] = self.problem_input.value.strip()
            self.state_manager.save_project(self.current_project["name"], self.current_project)
            self.update_summary()
            self.notify_user("Project details saved locally.")
        elif event.button.id == "canvas-back":
            self.app.pop_screen()

    def update_summary(self) -> None:
        text = Text()
        for key in ("idea", "audience", "problem"):
            text.append(key.capitalize() + ": ", style="bold")
            text.append(self.current_project.get(key) or "Not entered")
            text.append("\n\n")
        self.query_one("#canvas_summary").update(text)

class ValidationScreen(BasePhaseScreen):
    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(classes="main-container"):
            with VerticalScroll(classes="glass-panel"):
                yield Static("[bold cyan]3. Adversarial Validation[/bold cyan]\nBrutal roasts and risk assessment.")
                yield Button("Run Venture Roast", variant="warning", id="run_roast")
                yield Button("Export Final Report", variant="success", id="export_report")
                yield ProgressBar(total=100, id="roast_progress", classes="hidden")
            
            with Vertical(classes="glass-panel"):
                yield Label("Brutal Truth Log", classes="section-title")
                self.output_log = RichLog(id="roast_log", wrap=True, highlight=True, markup=True)
                yield self.output_log
        yield Button("Back", id="phase-back")
        yield Footer()

    def on_mount(self) -> None:
        if self.current_project.get("validation_report"):
            self.output_log.write(Text(str(self.current_project["validation_report"])))

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "phase-back":
            self.action_phase_back()
            return
        if self.provider_busy:
            return
        if event.button.id == "run_roast":
            if not self.try_begin_provider():
                return
            self.query_one("#roast_progress").remove_class("hidden")
            self.output_log.clear()
            self.output_log.write("[bold orange3]Initiating adversarial audit...[/bold orange3]\n")
            self.run_worker(self.perform_roast())
        elif event.button.id == "export_report":
            path = self.state_manager.export_report(self.current_project["name"])
            self.notify_user(f"Report exported: {path}")

    async def perform_roast(self):
        idea = self.current_project.get("idea", "")
        audience = self.current_project.get("audience", "")
        if not idea:
            self.output_log.write("[red]Error: Define your idea in Phase 2 first![/red]")
        else:
            try:
                report = await asyncio.to_thread(self.agent_manager.current_engine.validate_idea, idea, audience, "MVP stage", self.current_project.get("research_data", ""))
                report = require_text(report)
                self.save_analysis(validation_report=report)
                self.output_log.write(Text(report))
            except Exception as e:
                self.output_log.write(Text("Roast Error: " + (str(e) if isinstance(e, ProviderError) else "operation failed; previous result unchanged."), style="red"))
        self.query_one("#roast_progress").add_class("hidden")
        self.finish_provider()

class BuildScreen(BasePhaseScreen):
    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(classes="main-container"):
            with VerticalScroll(classes="glass-panel"):
                yield Static("[bold cyan]4. Technical Blueprint[/bold cyan]\nRoadmaps and Code Audits.")
                yield Button("Generate Tech Roadmap", variant="primary", id="gen_roadmap")
                yield Label("Codebase Path", classes="field-label")
                self.path_input = Input(placeholder=".", value=".")
                yield self.path_input
                yield Button("Run Technical Audit", variant="warning", id="run_audit")
                yield ProgressBar(id="build_progress", classes="hidden")
            
            with Vertical(classes="glass-panel"):
                yield Label("Architectural Analysis", classes="section-title")
                self.output_log = RichLog(id="build_log", wrap=True, highlight=True, markup=True)
                yield self.output_log
        yield Button("Back", id="phase-back")
        yield Footer()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "phase-back":
            self.action_phase_back()
            return
        if self.provider_busy:
            return
        if event.button.id == "gen_roadmap":
            if not self.try_begin_provider():
                return
            self.query_one("#build_progress").remove_class("hidden")
            self.output_log.write(Text("Requesting a technical roadmap...", style="cyan"))
            self.run_worker(self.perform_roadmap())
        elif event.button.id == "run_audit":
            if not self.try_begin_provider():
                return
            path = self.path_input.value.strip()
            self.query_one("#build_progress").remove_class("hidden")
            self.output_log.write(Text(f"Auditing: {path}", style="yellow"))
            self.run_worker(self.perform_audit(path))

    async def perform_roadmap(self):
        try:
            result = await asyncio.to_thread(
                self.agent_manager.current_engine.generate_roadmap,
                self.current_project.get("idea", ""),
                self.current_project.get("audience", ""),
                self.current_project.get("problem", ""),
            )
            result = require_text(result)
            self.save_analysis(mvp_roadmap=result)
            self.output_log.write(Text(result))
        except Exception as e:
            self.output_log.write(Text("Roadmap Error: " + (str(e) if isinstance(e, ProviderError)
                                    else "operation failed; previous result unchanged."), style="red"))
        finally:
            self.query_one("#build_progress").add_class("hidden")
            self.finish_provider()

    async def perform_audit(self, path: str):
        try:
            audit = await asyncio.to_thread(self.agent_manager.current_engine.analyze_codebase, path)
            audit = require_text(audit)
            self.save_analysis(codebase_audit=audit)
            self.output_log.write(Text(audit))
        except Exception as e:
            self.output_log.write(Text("Audit Error: " + (str(e) if isinstance(e, ProviderError) else "operation failed; previous result unchanged."), style="red"))
        finally:
            self.query_one("#build_progress").add_class("hidden")
            self.finish_provider()

# --- Main Landing ---

class MainScreen(Screen):
    def __init__(self, state_manager, agent_manager, current_project):
        super().__init__()
        self.state_manager = state_manager
        self.agent_manager = agent_manager
        self.current_project = current_project

    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with Container(id="landing-grid"):
            with VerticalScroll(id="phase-selector", classes="glass-panel"):
                yield Label(Text("Project: ").append(self.current_project["name"], style="bold"), id="proj-tag")
                yield Button("0. Idea Discovery", id="p0", classes="p-btn")
                yield Button("1. Deep Research", id="p1", classes="p-btn")
                yield Button("2. Startup Canvas", id="p2", classes="p-btn")
                yield Button("3. Brutal Validation", id="p3", classes="p-btn")
                yield Button("4. Technical Build", id="p4", classes="p-btn")
                yield Button("Founder decisions (offline)", id="p_founder", classes="p-btn")
                yield Button("Switch Project", id="p_switch", variant="error")
            
            with Vertical(id="mission-brief", classes="glass-panel"):
                yield Label("Mission Briefing", classes="section-title")
                yield Static(Text("Welcome back, Founder. Select a mission phase to execute strategy for ").append(self.current_project["name"], style="cyan").append("."), id="brief-text")
                yield Button("Choose AI provider", id="p_provider")
                yield RichLog(id="main_chat", classes="chat-box", markup=True)
                with Horizontal(id="chat-row"):
                    yield Button("Review founder decisions", variant="primary", id="chat_send")
        yield Footer()

    def on_screen_resume(self) -> None:
        self.query_one("#status-indicator", Static).update(Text(self.agent_manager.provider_status()))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        screens = {
            "p0": IdeaDiscoveryScreen,
            "p1": ResearchScreen,
            "p2": CanvasScreen,
            "p3": ValidationScreen,
            "p4": BuildScreen
        }
        if event.button.id in screens:
            self.app.push_screen(screens[event.button.id](self.state_manager, self.agent_manager, self.current_project))
        elif event.button.id == "p_provider":
            self.app.push_screen(ProviderScreen())
        elif event.button.id == "p_founder":
            if __package__:
                from .founder_tui import FounderWorkspace
            else:
                from founder_tui import FounderWorkspace
            self.app.push_screen(FounderWorkspace(self.state_manager, self.current_project["name"]))
        elif event.button.id == "chat_send":
            if __package__:
                from .founder_workflow import read_ledger, render_ledger
            else:
                from founder_workflow import read_ledger, render_ledger
            self.query_one("#main_chat", RichLog).write(Text(render_ledger(read_ledger(self.state_manager.db_path, self.current_project["name"]))))
        elif event.button.id == "p_switch":
            self.app.pop_screen()

class ProviderScreen(Screen):
    """Choose the active backend for this session, without launching it."""
    BINDINGS = [Binding("escape", "provider_back", "Back")]
    DEFAULT_CSS = """
    ProviderScreen #provider-options { height: 1fr; padding: 1 2; }
    ProviderScreen #provider-options Button { width: 100%; }
    ProviderScreen #provider-back { height: 3; }
    """
    def compose(self) -> ComposeResult:
        yield MissionHeader()
        with VerticalScroll(id="provider-options", classes="glass-panel"):
            yield Label("AI provider (session only)", classes="section-title")
            yield Static(id="provider-current")
            yield Button("Offline - no model calls", id="provider-offline")
            yield Static("Founder decisions and evidence work without AI.", classes="description")
            yield Button("Local - your CPU model/server", id="provider-local")
            yield Static("Requires a loopback /v1 server and model alias from the environment. No cloud key.", classes="description")
            yield Button("Groq - hosted API (plan may charge)", id="provider-groq", variant="warning")
            yield Static("Requires an exported key and verified account plan. Selecting does not contact the API. Explicit analysis can send input to Groq.", classes="description")
            yield Button("Claude Code - personal plan", id="provider-claude", variant="warning")
            yield Static("Prompt-only; local installed CLI, personal login, no extra billing and no managed hooks must be confirmed. No projects or tools.", classes="description")
            yield Button("Codex - personal plan", id="provider-codex", variant="warning")
            yield Static("Prompt-only; existing ChatGPT login, no extra billing, no managed tools. No shell or file tools.", classes="description")
            yield Button("Antigravity - unavailable", id="provider-antigravity", disabled=True)
            yield Static("No verified no-tools startup isolation yet.", classes="description")
            yield Button("OpenCode - unavailable", id="provider-opencode", disabled=True)
            yield Static("Global plugins and configuration isolation not yet verified.", classes="description")
            yield Button("Gemini CLI - disabled", id="provider-lightweight", disabled=True)
            yield Static("Legacy consumer CLI retired; successor integration not verified.", classes="description")
        yield Button("Back", id="provider-back")
        yield Footer()

    def update_current(self) -> None:
        manager = self.app.agent_manager
        self.query_one("#provider-current", Static).update(Text(manager.provider_status()))
        self.query_one("#status-indicator", Static).update(Text(manager.provider_status()))

    def on_mount(self) -> None:
        self.update_current()

    def action_provider_back(self) -> None:
        self.app.pop_screen()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id
        if button_id == "provider-back":
            self.action_provider_back()
        elif button_id in ("provider-offline", "provider-local", "provider-groq", "provider-claude", "provider-codex"):
            self.app.agent_manager.set_engine(button_id.removeprefix("provider-"))
            self.update_current()


class ProjectButton(Button):
    def __init__(self, project_name: str, index: int):
        # Project names are data, not Textual identifiers or Rich markup.
        super().__init__(Text(f"🚀 {project_name}"), id=f"project-{index}", classes="proj-entry")
        self.project_name = project_name


class ProjectScreen(Screen):
    def project_buttons(self):
        return [
            ProjectButton(name, index)
            for index, name in enumerate(self.app.state_manager.list_projects())
        ]

    def compose(self) -> ComposeResult:
        yield Header()
        with Vertical(id="startup-hub"):
            yield Static("✨ [bold cyan]Venture Hub[/bold cyan]", id="hub-title")
            with VerticalScroll(id="proj-list"):
                yield from self.project_buttons()
            yield Input(placeholder="Enter startup name...", id="new_name")
            yield Button("Create New Startup Mission", variant="success", id="create_btn")
        yield Footer()

    async def on_screen_resume(self) -> None:
        # The same hub remains on the screen stack while a project is open.
        # Refresh its list when returning so newly created projects are visible.
        project_list = self.query_one("#proj-list", VerticalScroll)
        await project_list.remove_children()
        await project_list.mount(*self.project_buttons())

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if isinstance(event.button, ProjectButton):
            name = event.button.project_name
            data = self.app.state_manager.load_project(name)
            if data is None:
                self.app.notify("This project no longer exists.", severity="warning")
                return
            data["name"] = name
            self.app.push_screen(MainScreen(self.app.state_manager, self.app.agent_manager, data))
        elif event.button.id == "create_btn":
            name = self.query_one("#new_name", Input).value.strip()
            if name:
                if self.app.state_manager.load_project(name) is not None:
                    self.app.notify("A project with this name already exists. Open it instead.", severity="warning")
                    return
                data = {"name": name, "current_phase": "discovery"}
                self.app.state_manager.save_project(name, data)
                self.app.push_screen(MainScreen(self.app.state_manager, self.app.agent_manager, data))

class VentureTUI(App):
    CSS_PATH = "venture.css"

    def __init__(self, provider: str | None = None):
        super().__init__()
        self.startup_provider = provider

    def on_mount(self) -> None:
        self.state_manager = StateManager()
        self.agent_manager = VentureAgentManager(default_engine=self.startup_provider) if self.startup_provider is not None else VentureAgentManager()
        self.push_screen(ProjectScreen())

def main(provider: str | None = None):
    VentureTUI(provider=provider).run()

if __name__ == "__main__":
    main()
