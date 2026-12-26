import os
import asyncio
import http.client
import json
import re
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
        }

    @property
    def current_engine(self) -> BaseAgentEngine:
        name = self._current_engine_name
        if name == "offline":
            raise ProviderError("AI is offline. Explicitly select local or groq to enable analysis.")
        if name == "lightweight":
            raise ProviderError("Gemini CLI advisory bridge is disabled; use offline founder decisions.")
        if name not in ("groq", "local"):
            raise ProviderError("Unknown AI provider; select groq or local explicitly.")
        engine = self.engines[name]
        if not engine.is_available():
            if name == "local":
                raise ProviderError("Local AI is not configured. Set AICOFOUNDER_LOCAL_URL and AICOFOUNDER_LOCAL_MODEL.")
            raise ProviderError("Groq is not configured. Export GROQ_API_KEY after verifying your provider plan.")
        return engine

    def provider_status(self) -> str:
        name = self._current_engine_name
        if name == "offline":
            return "AI: Offline (choose local or groq)"
        if name == "lightweight":
            return "AI: Gemini disabled"
        if name not in ("groq", "local"):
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
        if isinstance(engine, LocalEngine):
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
        if engine_name == "lightweight":
            raise ProviderError("Gemini CLI advisory bridge is disabled.")
        if engine_name not in ("offline", "groq", "local"):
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
        self._current_engine_name = engine_name

    def get_available_engines(self) -> list[str]:
        return [name for name in ("groq", "local") if self.engines[name].is_available()]
