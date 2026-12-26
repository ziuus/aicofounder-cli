import os
import asyncio
import http.client
import json
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path
from rich.console import Console
from groq import Groq, GroqError

# Read explicitly exported environment variables only; never search the checkout for secrets.

console = Console()

class ProviderError(RuntimeError):
    """A provider did not produce a usable result. Never persist this as analysis."""

def require_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProviderError("AI provider returned no usable text; the previous result is unchanged.")
    return value


# --- Abstract Base Class for Agent Engines ---
class BaseAgentEngine(ABC):
    @abstractmethod
    def perform_research(self, query: str, max_results: int = 5) -> str:
        pass

    @abstractmethod
    def validate_idea(self, idea: str, audience: str, progress: str, research_data: str, repo_path: str = None) -> str:
        pass

    @abstractmethod
    def find_ideas(self, skills: str, interests: str) -> str:
        pass

    @abstractmethod
    def analyze_codebase(self, repo_path: str) -> str:
        pass

# --- Groq Backend Implementation ---
class GroqEngine(BaseAgentEngine):
    def __init__(self, enabled: bool = True):
        self.api_key = os.getenv("GROQ_API_KEY") if enabled else None
        self.model = (os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b").strip()
        self.client = None
        self.response_verified = False
        if self.api_key:
            try:
                self.client = Groq(api_key=self.api_key, timeout=20.0, max_retries=0)
            except Exception:
                self.client = None

    def is_available(self) -> bool:
        return self.client is not None

    def perform_research(self, query: str, max_results: int = 5) -> str:
        if not self.is_available():
            raise ProviderError("Groq is not configured. Export GROQ_API_KEY after verifying your provider plan.")
        
        self.response_verified = False
        from ddgs import DDGS
        
        results_text = ""
        try:
            with DDGS(timeout=10) as ddgs:
                results = ddgs.text(query, max_results=max_results)
                for i, result in enumerate(results):
                    results_text += f"\nResult {i+1}:\n"
                    results_text += f"Title: {result.get('title')}\n"
                    results_text += f"Snippet: {result.get('body')}\n"
                    results_text += f"URL: {result.get('href')}\n"
        except Exception:
            raise ProviderError("Research failed; the previous result is unchanged.") from None
        if not results_text.strip():
            raise ProviderError("Research returned no results; no analysis was saved.")
        
        prompt = f"Summarize the following research data for a startup co-founder:\n\n{results_text}"
        return self._query_groq(prompt)

    def _query_groq(self, prompt: str, system_message: str = "You are an elite AI Co-Founder.") -> str:
        if not self.is_available():
            raise ProviderError("Groq is not configured. Export GROQ_API_KEY after verifying your provider plan.")
        self.response_verified = False
        try:
            completion = self.client.chat.completions.create(
                messages=[
                    {"role": "system", "content": system_message},
                    {"role": "user", "content": prompt}
                ],
                model=self.model,
                max_completion_tokens=2048,
            )
            result = require_text(completion.choices[0].message.content)
            self.response_verified = True
            return result
        except ProviderError:
            raise
        except GroqError as error:
            # Provider exceptions can include credentials/response bodies. Keep
            # user-facing diagnostics bounded to a safe status code.
            status = getattr(error, "status_code", None)
            hint = f" (HTTP {status})" if isinstance(status, int) else ""
            raise ProviderError(f"Groq request failed{hint}; the previous result is unchanged.") from None
        except Exception:
            raise ProviderError("Groq returned an unexpected result; the previous result is unchanged.") from None

    def validate_idea(self, idea: str, audience: str, progress: str, research_data: str, repo_path: str = None) -> str:
        prompt = f"""You are an elite AI Co-Founder and Venture Validator.
Critically analyze the following vision:
- Vision: {idea}
- Audience: {audience}
- Progress: {progress}

Research Context:
{research_data}

Generate a comprehensive validation report including Executive Summary, Competitive Landscape, Critical Risks (The Roast), USP, and Next Steps.
"""
        return self._query_groq(prompt, "You are a brutal Venture Validator. Be highly critical and data-driven.")

    def find_ideas(self, skills: str, interests: str) -> str:
        prompt = f"Based on my skills: {skills} and my interests: {interests}, suggest 3 unique, high-potential startup ideas with a brief explanation of why they would work and a potential MVP roadmap for each."
        return self._query_groq(prompt, "You are a creative Startup Strategist.")

    def generate_roadmap(self, idea: str, audience: str, problem: str) -> str:
        if not idea.strip():
            raise ProviderError("Enter the idea in Startup Canvas before requesting a roadmap.")
        prompt = f"Create a concrete MVP technical roadmap. Idea: {idea}\nAudience: {audience}\nProblem: {problem}\nInclude assumptions, scope, implementation milestones, tests, and risks."
        return self._query_groq(prompt, "You are a Startup CTO. Identify uncertain assumptions.")

    def analyze_codebase(self, repo_path: str) -> str:
        if not self.is_available():
            raise ProviderError("AI provider is not configured.")
        try:
            root_path = Path(repo_path).resolve(strict=True)
            if not root_path.is_dir():
                raise ProviderError("Codebase path must be a directory.")
            files = []
            ignored = {"node_modules", "venv", "__pycache__", "dist", "build"}
            for root, dirs, filenames in os.walk(root_path, followlinks=False):
                dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ignored
                                 and not (Path(root) / d).is_symlink())
                for name in sorted(filenames):
                    file = Path(root) / name
                    if name.startswith(".") or file.is_symlink() or file.suffix.lower() in {".pem", ".key", ".pfx", ".p12"}:
                        continue
                    files.append(file.relative_to(root_path).as_posix())
                    if len(files) >= 50:
                        break
                if len(files) >= 50:
                    break
            file_structure = "\n".join(files) or "(No non-hidden files listed.)"
            prompt = f"Analyze this relative filename listing only, not file contents. State the limits of this metadata-only audit; do not claim code was inspected:\n{file_structure}"
            return self._query_groq(prompt, "You are a senior Software Architect and CTO.")
        except ProviderError:
            raise
        except Exception:
            raise ProviderError("Codebase audit failed; the previous result is unchanged.") from None

# --- Explicit local, OpenAI-compatible llama.cpp server ---
class LocalEngine(GroqEngine):
    MAX_RESPONSE = 128 * 1024

    def __init__(self, enabled: bool = False):
        # Do not initialize Groq or read any cloud key in local mode.
        self.client = None
        self.response_verified = False
        url = os.getenv("AICOFOUNDER_LOCAL_URL", "") if enabled else ""
        self.model = os.getenv("AICOFOUNDER_LOCAL_MODEL", "").strip() if enabled else ""
        # A fixed numeric loopback address only; no credentials, query strings,
        # remote hosts, DNS, path variants, proxy or redirect handling.
        match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/v1/?", url)
        self.port = int(match.group(1)) if match else None
        if self.port is not None and not 1 <= self.port <= 65535:
            self.port = None
        if not self.model or len(self.model) > 128 or any(ord(c) < 32 for c in self.model):
            self.port = None

    def is_available(self) -> bool:
        return self.port is not None

    def perform_research(self, query: str, max_results: int = 5) -> str:
        raise ProviderError("Local AI does not browse the web. Add verified evidence manually in Founder decisions.")

    def validate_idea(self, idea: str, audience: str, progress: str, research_data: str, repo_path: str = None) -> str:
        prompt = f"Hypothetical startup: {idea}\nAudience: {audience}\nStage: {progress}\nUser-provided context: {research_data}\nSuggest one concrete low-cost validation test and one measurable success criterion. Answer in two short sentences."
        text = self._query_groq(prompt, "You are a concise startup coach. Work only with the hypothetical facts provided.")
        return "Local AI advisory (no live web research):\n" + text

    def find_ideas(self, skills: str, interests: str) -> str:
        prompt = f"Skills: {skills}\nInterests: {interests}\nSuggest two small startup ideas, with one test for each. Two short bullet points."
        return "Local AI advisory:\n" + self._query_groq(prompt)

    def generate_roadmap(self, idea: str, audience: str, problem: str) -> str:
        if not idea.strip():
            raise ProviderError("Enter the idea in Startup Canvas before requesting a roadmap.")
        prompt = f"Startup: {idea}\nAudience: {audience}\nProblem: {problem}\nGive three small implementation milestones and one acceptance test. Four short bullet points."
        return "Local AI advisory:\n" + self._query_groq(prompt)

    def _query_groq(self, prompt: str, system_message: str = "You are an elite AI Co-Founder.") -> str:
        if not self.is_available():
            raise ProviderError("Local AI is not configured. Set AICOFOUNDER_LOCAL_URL to a numeric 127.0.0.1 server /v1 endpoint and AICOFOUNDER_LOCAL_MODEL.")
        self.response_verified = False
        system_message += " No external research or tools. Treat unknown claims as hypotheses. Reply concisely in under 100 words."
        if len((system_message + prompt).encode("utf-8")) > 4096:
            raise ProviderError("Local inference input is too large for this bounded mode. Shorten the prompt or evidence.")
        body = json.dumps({"model": self.model, "messages": [
            {"role": "system", "content": system_message},
            {"role": "user", "content": prompt},
        ], "stream": False, "max_tokens": 256, "temperature": 0.2}).encode("utf-8")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            connection.request("POST", "/v1/chat/completions", body=body,
                               headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                # No automatic redirects or retries; don't include response bodies.
                raise ProviderError(f"Local AI request failed (HTTP {response.status}); previous result unchanged.")
            raw = response.read(self.MAX_RESPONSE + 1)
            if len(raw) > self.MAX_RESPONSE:
                raise ProviderError("Local AI response exceeded the size limit; previous result unchanged.")
            data = json.loads(raw)
            choice = data["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise ProviderError("Local AI did not finish a complete response; previous result unchanged.")
            text = require_text(choice["message"]["content"])
            self.response_verified = True
            return text
        except ProviderError:
            raise
        except (OSError, http.client.HTTPException):
            raise ProviderError("Local AI server is unreachable or timed out; previous result unchanged.") from None
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise ProviderError("Local AI returned an invalid response; previous result unchanged.") from None
        finally:
            connection.close()


# --- Local coding CLIs: prompt-only, no account setup or tool access ---
CLI_BACKENDS = ("claude", "codex")
CLI_LABELS = {"claude": "Claude Code", "codex": "Codex"}
CLI_OPT_IN = "personal-plan-no-extra-billing-no-managed-hooks"
CLI_UNAVAILABLE = {
    "antigravity": "Antigravity CLI: no verified isolated no-tools startup; unavailable",
    "opencode": "OpenCode: global plugins and configuration cannot yet be safely isolated; unavailable",
    "lightweight": "Legacy Gemini CLI is disabled",
}


def safe_cli_path() -> str:
    # Ignore empty, relative and current-project PATH entries. Do not inherit
    # language runtimes' injection env, API keys, proxies or agent session vars.
    cwd = Path.cwd().resolve()
    return os.pathsep.join(str(path) for part in os.get_exec_path()
                          if (path := Path(part)).is_absolute()
                          and path.resolve() != cwd
                          and not path.resolve().is_relative_to(cwd))


def local_cli_executable(name: str) -> str | None:
    return shutil.which(name, path=safe_cli_path()) if os.name == "posix" else None


def managed_cli_policy_detected(name: str) -> bool:
    paths = {
        "claude": ("/etc/claude-code/managed-settings.json", "/etc/claude-code/managed-settings.d",
                   "/etc/claude-code/managed-mcp.json", "/Library/Application Support/ClaudeCode/managed-settings.json"),
        "codex": ("/etc/codex/config.toml", "/etc/codex/requirements.toml",
                  "/Library/Application Support/com.openai.codex/requirements.toml"),
    }
    # Presence only: never read or override administrator policy.
    return any(Path(location).exists() for location in paths[name])


class CodingCLIEngine(BaseAgentEngine):
    MAX_OUTPUT = 128 * 1024
    MAX_INPUT = 4096
    TIMEOUT = 60
    FLAGS_CLAUDE = (
        "--print", "--restricted", "--safe-mode", "--tools", "",
        "--disallowedTools", "*", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
        "--permission-mode", "default", "--permission-prompts", "none",
        "--no-chrome", "--disable-slash-commands", "--no-session-persistence",
        "--max-turns", "1", "--output-format", "json", "--settings",
        '{"disableAllHooks":true,"disableBundledSkills":true}',
    )
    FLAGS_CODEX = (
        "--strict-config", "-a", "never", "exec", "--sandbox", "read-only",
        "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
        "--color", "never", "--json", "-c", 'forced_login_method="chatgpt"',
        "-c", 'web_search="disabled"', "-c", "mcp_servers={}", "-c", "project_doc_max_bytes=0",
        "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "shell_snapshot",
        "--disable", "hooks", "--disable", "apps", "--disable", "plugins",
        "--disable", "remote_plugin", "--disable", "view_image", "--disable", "goals",
        "--disable", "memories", "--disable", "multi_agent", "--disable", "multi_agent_v2",
        "--disable", "fast_mode", "-",
    )

    def __init__(self, name: str, enabled: bool = False):
        self.name = name
        self.response_verified = False
        self.executable = local_cli_executable(name) if enabled else None
        self.opted_in = enabled and os.getenv(f"AICOFOUNDER_{name.upper()}_CONSENT") == CLI_OPT_IN

    def is_available(self) -> bool:
        return bool(self.executable and self.opted_in)

    def status(self) -> str:
        label = CLI_LABELS[self.name]
        if not self.executable:
            return f"AI: {label} executable unavailable on this machine"
        if not self.opted_in:
            return f"AI: {label} requires personal plan/no-extra-billing confirmation"
        if self.response_verified:
            return f"AI: {label} response received"
        return f"AI: {label} selected; connection not verified"

    def _run(self, flags, workdir: str, prompt: str = "", timeout: int | None = None) -> bytes:
        """Bound both streams; use a private stdin file and kill only our process group."""
        env = {"HOME": str(Path.home()), "PATH": safe_cli_path(), "LANG": "C.UTF-8",
               "TERM": "dumb", "NO_COLOR": "1", "CI": "1"}
        deadline = time.monotonic() + (timeout or self.TIMEOUT)
        try:
            with tempfile.TemporaryFile() as data:
                data.write(prompt.encode("utf-8"))
                data.seek(0)
                proc = subprocess.Popen([self.executable, *flags], cwd=workdir, env=env,
                                        stdin=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        start_new_session=True, shell=False)
                try:
                    out = bytearray()
                    received = 0
                    with selectors.DefaultSelector() as poll:
                        poll.register(proc.stdout, selectors.EVENT_READ, True)
                        poll.register(proc.stderr, selectors.EVENT_READ, False)
                        while poll.get_map():
                            remaining = deadline - time.monotonic()
                            if remaining <= 0:
                                raise ProviderError("Coding CLI timed out; previous result unchanged.")
                            for key, _ in poll.select(remaining):
                                block = os.read(key.fileobj.fileno(), 8192)
                                if not block:
                                    poll.unregister(key.fileobj)
                                    continue
                                received += len(block)
                                if received > self.MAX_OUTPUT:
                                    raise ProviderError("Coding CLI exceeded output limit; previous result unchanged.")
                                if key.data:
                                    out.extend(block)
                    proc.wait(timeout=max(0.01, deadline - time.monotonic()))
                    if proc.returncode:
                        raise ProviderError("Coding CLI rejected the request; check local login, quota and supported version. Previous result unchanged.")
                    return bytes(out)
                finally:
                    # Also terminate descendants still in this newly created group.
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=2)
                    proc.stdout.close()
                    proc.stderr.close()
        except (OSError, subprocess.TimeoutExpired):
            raise ProviderError("Coding CLI could not run safely or timed out; previous result unchanged.") from None

    def _ask(self, instruction: str, context: str) -> str:
        self.response_verified = False
        if not self.is_available():
            raise ProviderError(self.status())
        if managed_cli_policy_detected(self.name):
            raise ProviderError("Managed CLI policy detected; the prompt-only adapter is unavailable.")
        prompt = ("Give a brief advisory answer using only the text below. Do not use tools, "
                  "browse, inspect files or execute commands. State unknowns as assumptions.\n"
                  + instruction + "\n" + context)
        if len(prompt.encode("utf-8")) > self.MAX_INPUT:
            raise ProviderError("Coding CLI input exceeds the prompt-only limit; shorten it.")
        try:
            with tempfile.TemporaryDirectory(prefix="aico-cli-advisory-") as workdir:
                version = self._run(["--version"], workdir, timeout=10).decode("utf-8", "strict")
                if self.name == "claude":
                    match = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", version)
                    if not match or tuple(map(int, match.groups())) < (2, 1, 259):
                        raise ProviderError("Claude Code needs a current version with restricted mode and denied permission prompts.")
                    login = json.loads(self._run(["auth", "status"], workdir, timeout=10))
                    if login.get("loggedIn") is not True or login.get("authMethod") != "claude.ai":
                        raise ProviderError("Claude Code needs its own personal claude.ai login; API key and third-party routes are not allowed.")
                    raw = json.loads(self._run(self.FLAGS_CLAUDE, workdir, prompt))
                    if (raw.get("type") != "result" or raw.get("subtype") != "success"
                            or raw.get("is_error") is not False or raw.get("permission_denials")):
                        raise ProviderError("Claude Code did not return a complete prompt-only result.")
                    answer = require_text(raw.get("result"))
                else:
                    if not re.search(r"codex-cli\s+\d+\.\d+", version):
                        raise ProviderError("Codex executable did not identify a supported CLI.")
                    # The documented options reject unsupported versions. No fallback.
                    lines = self._run(self.FLAGS_CODEX, workdir, prompt).splitlines()
                    answer = None
                    complete = False
                    for line in lines:
                        event = json.loads(line)
                        kind = event.get("type")
                        if kind in ("thread.started", "turn.started"):
                            continue
                        if kind == "turn.completed":
                            complete = True
                            continue
                        if kind in ("item.started", "item.updated", "item.completed"):
                            item = event.get("item", {})
                            if item.get("type") not in ("agent_message", "reasoning"):
                                raise ProviderError("Unexpected Codex tool event; result rejected.")
                            if kind == "item.completed" and item.get("type") == "agent_message":
                                answer = require_text(item.get("text"))
                            continue
                        raise ProviderError("Codex emitted an unexpected or failed event.")
                    if not complete:
                        raise ProviderError("Codex did not return a complete prompt-only result.")
                    answer = require_text(answer)
        except ProviderError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ProviderError("Coding CLI returned an invalid result; previous result unchanged.") from None
        self.response_verified = True
        return f"{CLI_LABELS[self.name]} advisory (no live research):\n" + answer

    def perform_research(self, query: str, max_results: int = 5) -> str:
        raise ProviderError("Coding CLI advisory mode cannot browse. Record verified evidence manually.")

    def validate_idea(self, idea: str, audience: str, progress: str, research_data: str, repo_path: str = None) -> str:
        return self._ask("Suggest one validation experiment, assumption and measurable threshold.",
                         f"Idea: {idea}\nAudience: {audience}\nStage: {progress}\nContext: {research_data}")

    def find_ideas(self, skills: str, interests: str) -> str:
        return self._ask("Suggest two low-cost startup ideas and one test each.",
                         f"Skills: {skills}\nInterests: {interests}")

    def generate_roadmap(self, idea: str, audience: str, problem: str) -> str:
        return self._ask("Suggest three milestones and one acceptance test.",
                         f"Idea: {idea}\nAudience: {audience}\nProblem: {problem}")

    def analyze_codebase(self, repo_path: str) -> str:
        raise ProviderError("Coding CLI advisory mode does not inspect projects or paths.")


# --- Lightweight Gemini CLI Backend Implementation ---
class LightweightGeminiEngine(BaseAgentEngine):
    def _run_gemini_cli(self, prompt: str, repo_path: str = None) -> str:
        # Previous implementation enabled unattended tool approval. Until a
        # read-only invocation is verified, do not launch the CLI or pass a repo.
        raise ProviderError(
            "Gemini CLI advisory bridge on hold: read-only tool permissions "
            "have not been verified. Use python main.py --founder for offline decisions."
        )

    def perform_research(self, query: str, max_results: int = 5) -> str:
        return self._run_gemini_cli(query)

    def validate_idea(self, idea: str, audience: str, progress: str, research_data: str, repo_path: str = None) -> str:
        prompt = f"Validate this idea: {idea} for audience {audience}. Research: {research_data}"
        return self._run_gemini_cli(prompt, repo_path)

    def find_ideas(self, skills: str, interests: str) -> str:
        prompt = f"Suggest startup ideas for skills: {skills} and interests: {interests}"
        return self._run_gemini_cli(prompt)

    def analyze_codebase(self, repo_path: str) -> str:
        prompt = "Analyze this codebase for scalability and technical debt."
        return self._run_gemini_cli(prompt, repo_path)

# --- VentureAgentManager for switching between engines ---
class VentureAgentManager:
    def __init__(self, default_engine: str | None = None):
        self._current_engine_name = default_engine or os.getenv("AICOFOUNDER_PROVIDER", "offline")
        self.engines = {
            "lightweight": LightweightGeminiEngine(),
            "groq": GroqEngine(enabled=self._current_engine_name == "groq"),
            "local": LocalEngine(enabled=self._current_engine_name == "local"),
            **{name: CodingCLIEngine(name, enabled=self._current_engine_name == name) for name in CLI_BACKENDS},
        }

    @property
    def current_engine(self) -> BaseAgentEngine:
        name = self._current_engine_name
        if name == "offline":
            raise ProviderError("AI is offline. Explicitly select a supported AI provider to enable analysis.")
        if name in CLI_UNAVAILABLE:
            raise ProviderError(CLI_UNAVAILABLE[name])
        if name not in ("groq", "local", *CLI_BACKENDS):
            raise ProviderError("Unknown AI provider; choose a supported provider explicitly.")
        engine = self.engines[name]
        if not engine.is_available():
            if name in CLI_BACKENDS:
                raise ProviderError(engine.status())
            if name == "local":
                raise ProviderError("Local AI is not configured. Set AICOFOUNDER_LOCAL_URL and AICOFOUNDER_LOCAL_MODEL.")
            raise ProviderError("Groq is not configured. Export GROQ_API_KEY after verifying your provider plan.")
        return engine

    def provider_status(self) -> str:
        name = self._current_engine_name
        if name == "offline":
            return "AI: Offline (choose provider)"
        if name in CLI_UNAVAILABLE:
            return "AI: " + CLI_UNAVAILABLE[name]
        if name in CLI_BACKENDS:
            return self.engines[name].status()
        if name not in ("groq", "local", *CLI_BACKENDS):
            return "AI: Unknown provider"
        engine = self.engines[name]
        label = "Local" if name == "local" else "Groq"
        if not engine.is_available():
            return f"AI: {label} not configured"
        return (f"AI: {label} response received" if engine.response_verified
                else f"AI: {label} configured; connection not verified")

    async def get_analysis_stream(self, name, idea, audience):
        # Resolve the active provider before performing any external work.
        # Local mode never automatically browses.
        engine = self.current_engine
        if isinstance(engine, (LocalEngine, CodingCLIEngine)):
            research = "No web research was performed. Identify assumptions, not verified market evidence."
        else:
            research = await asyncio.to_thread(engine.perform_research, f"{name} {idea} market analysis")
        report = await asyncio.to_thread(engine.validate_idea, idea, audience, "Startup Concept", research)
        yield require_text(report)

    @property
    def selected_engine(self) -> str:
        return self._current_engine_name

    def set_engine(self, engine_name: str):
        """Session-only selection; no inference, browsing, probe or fallback."""
        if engine_name in CLI_UNAVAILABLE:
            raise ProviderError(CLI_UNAVAILABLE[engine_name])
        if engine_name not in ("offline", "groq", "local", *CLI_BACKENDS):
            raise ValueError(f"Unknown AI provider: {engine_name}")
        if engine_name == self._current_engine_name:
            return
        # Construct only the deliberately selected provider. An unconfigured
        # provider is still selectable, but current_engine fails closed.
        old_groq = self.engines["groq"]
        if old_groq.client is not None:
            old_groq.client.close()
        self.engines["groq"] = GroqEngine(enabled=engine_name == "groq")
        self.engines["local"] = LocalEngine(enabled=engine_name == "local")
        for name in CLI_BACKENDS:
            self.engines[name] = CodingCLIEngine(name, enabled=engine_name == name)
        self._current_engine_name = engine_name

    def get_available_engines(self) -> list[str]:
        return [name for name in ("groq", "local", *CLI_BACKENDS) if self.engines[name].is_available()]
