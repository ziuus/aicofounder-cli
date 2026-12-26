# AICoFounder CLI (Gemini Bridged)

A Python CLI for startup planning, evidence-based decisions and optional AI-assisted research. The founder ledger defaults offline and requires no model or account. Explicit local AI advisory mode can run against a separately launched loopback OpenAI-compatible server; one small CPU model was tested locally. Hosted provider code is available but no live hosted account, entitlement, or key was verified.

> Building this in the open — if it saves you time, a star helps others find it.
> Found a bug, or have an idea? [Open an issue](https://github.com/ziuus/aicofounder-cli/issues).
> New validation prompts and research sources welcome.

## Features

- **Gemini CLI Bridge (held)**: Previously used the existing `gemini` login; unattended tool approval is disabled pending a verified read-only integration. Offline founder decisions are available now.
- **Rich Terminal UI**: Gorgeous formatting, spinners, and Markdown rendering powered by `rich`.
- **Optional hosted Groq research integration (not live-tested)**: requires explicit provider selection and exported key; uses `ddgs` search only in hosted mode. Confirm your own plan and data permissions before use.
- **Local AI advisory**: explicitly configured numeric loopback only; no cloud key, no automatic web research or external tools, bounded requests. Small models generate draft advice, not verified evidence.
- **Brutal Validation**: Critically analyzes your idea, points out flaws, identifies your USP, and gives you a tech stack roadmap.
- **MVP Codebase Validation**: (New!) Analyze your existing repository to audit your code's scalability, technical debt, and implementation maturity.
- **Auto-Reports**: Saves a detailed `.md` report of your validation session to your local machine.

## Installation

Python 3.10+ is declared; the current package candidate and terminal workflow
were verified on CPython 3.12/Linux x86_64. Install from a checkout in a virtual
environment; this is a local candidate, not a published PyPI release.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
aicofounder --version
aicofounder --help
```

The installed `aicofounder --founder ...` commands use only Python's standard
library at runtime. For the terminal UI, install the optional dependencies:

```sh
python -m pip install '.[tui]'
aicofounder
```

The source-checkout workflow remains supported: from the repository root,
`python -m pip install -r requirements.txt`, then `python main.py`.
The optional hosted provider remains unverified. Local CPU inference was exercised with the documented loopback setup below.

For the verified CPython 3.12 Linux x86_64 dependency set, the lock pins the
public build and optional runtime wheels with SHA-256 hashes. It is not a
cross-platform lock:

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-lock-linux-py312.txt
python -m pip install --no-deps --no-build-isolation .
python -m pip check
python tests/verify_installed.py --tui
```

The installed package keeps its local database at `~/.venture/projects.db`
and writes new reports to `~/.venture/reports/`, not the installation
directory. Source-checkout runs keep their legacy repository report path.
Existing reports are not moved or deleted. Custom database exports stay
beside that database. Neither a provider login nor credentials are required
for local founder commands.

## Offline founder decisions (no AI provider required)

With the optional TUI dependencies installed, open `python main.py`, create
or select a project, and use **Startup Canvas** to save its idea, audience
and problem. Return to the project and choose **Founder decisions (offline)**.
Set its stage, add a testable hypothesis, record evidence with a source and
observation date, plan an experiment with a metric and threshold, then record
its outcome. The form offers only relations in that project and uses the
same validation and append-only records as the CLI. A failed validation
retains the form for correction; Cancel discards unsubmitted input. Review
the prioritized actions and export a new local Markdown report. No provider
request is needed for these screens.

Choose **Add framework model** to select an existing hypothesis and a
matching model from the 12-framework registry. Enter its individual fields;
leave unknown values blank, rather than assuming zero. Numerical entries use
the same validated, decimal-preserving scenario arithmetic as the CLI.
Choose **Draft marketing brief** to prepare a linked audience, problem,
creative concept, before/after, action, benefit, CTA, caption, source, rights,
format, owner and review date. This only saves a local draft; nothing is
rendered, posted or submitted. Both paths retain invalid input for correction,
use project-local relations, and appear in the existing ledger and report.

For dependency-free entry, run the following commands without the optional
TUI dependencies.

Create a project locally without a provider, or use an existing Venture workspace project, then maintain explicit, append-only evidence and experiments:

```bash
python main.py --founder "My project" init --idea "Trip change desk" --audience "Tour operators" --problem "Supplier confirmations are scattered"
python main.py --founder "My project" hypothesis --id h1 --domain customer --claim "Small operators need to track itinerary changes" --impact high
python main.py --founder "My project" evidence --id e1 --hypothesis h1 --direction support --method interview --source "Interview note A (synthetic)" --observed-on 2026-01-01 --observation "One operator described a manual workaround"
python main.py --founder "My project" experiment --id x1 --hypothesis h1 --method "Interview five operators" --metric "Operators reporting the problem" --threshold "At least 3 of 5" --deadline 2026-01-15 --pass-action "Prototype the workflow" --fail-action "Revisit the segment"
python main.py --founder "My project" show
python main.py --founder "My project" export
```

Set an explicit stage (discovery, validation, launch or growth) using `stage --id stage1 --stage validation`; it supplies stage-specific review guidance, without overriding contradictory evidence. Run `python main.py --founder "My project" frameworks` to list versioned structured model fields. Add a model with `model --id m1 --hypothesis h1 --framework customer_job --inputs '{...}'`, using exactly the listed fields and JSON null for unknowns. Sizing, prioritization, sales funnel, contribution margin, cash-runway and cohort arithmetic use only entered scenario inputs and do not infer missing values. Use `--help` on each subcommand for recording results and other fields. The ledger is stored separately in the existing local SQLite project database, survives normal project saves, and appears in exported reports. Evidence and outcomes are user-reported, not independently verified; conflicting evidence remains visible. Unassessed domains remain open, and the numbers are explicit scenario arithmetic, not verified market estimates or legal and financial determinations. The workflow is not an autonomous execution or payment system.

The founder brief record is a draft-only handoff for a marketing/demo experiment; it includes audience, problem, hook, before/after, action, benefit, CTA, caption, source, rights, format, owner and next date. It does not render or publish media.

## Optional AI providers (explicit opt-in)

The default is offline. AI action buttons give an actionable message without
launching an external request when no provider is selected. The terminal
status distinguishes not configured, configured (connection not verified),
and a successful response in this session. Failures, timeouts, empty/malformed
responses and truncated local responses do not replace previous good results.

### Local advisory (no hosted account required)

Start your own trusted OpenAI-compatible local server with only a numeric loopback
bind. The software does not fetch models or start a server automatically. For
example, an already-installed llama.cpp server can run a small approved GGUF:

```sh
llama-server -m /path/to/your-approved-model.gguf --alias local-founder \
  --host 127.0.0.1 --port 17938 -ngl 0 -t 4 -tb 4 -c 2048 -np 1 \
  --no-ui --no-agent --no-ui-mcp-proxy --timeout 30
export AICOFOUNDER_PROVIDER=local
export AICOFOUNDER_LOCAL_URL=http://127.0.0.1:17938/v1
export AICOFOUNDER_LOCAL_MODEL=local-founder
aicofounder --minimal
```

Use an installed server with documented flags appropriate to your version;
the tested version was llama.cpp b13368, with its built-in UI and agent
functions disabled. Use a model you have permission to run. Only the exact
HTTP 127.0.0.1 numeric endpoint with an explicit port and /v1 path is accepted.
No proxy, credentials, redirects or automatic hosted fallback; 30-second
request timeout, 256 completion tokens, bounded prompt and response size.
Local mode does not scrape the web: record your own evidence and review output.
The small Qwen2.5-0.5B-Instruct Q4_K_M example (491 MB model file) produced
an advisory response in both source and freshly installed CLI and TUI,
with persistent synthetic project data. A disposable Python 3.12 installation
from a clean wheel and cached hash-locked dependencies passed pip check. This verifies connectivity, not comprehensive analysis quality,
accuracy or the memory budget of every model. Physical devices remain untested.

### Select the active AI provider

On the project dashboard, choose **Choose AI provider** and select Offline,
Local or Groq. Selection is session-only: no API call, web search, secret write,
or automatic fallback occurs. Missing configuration is shown as not configured;
a configured provider is not claimed connected until an actual response arrives.
The legacy Gemini CLI is visible as disabled. Hosted Groq can incur charges:
verify your specific account plan before requesting analysis.

For CLI startup override, list or select explicitly:

```sh
aicofounder --providers
aicofounder --provider offline
aicofounder --provider local --minimal
```

An explicit flag takes precedence over AICOFOUNDER_PROVIDER for this invocation.
The structured `--founder` commands remain offline, without any AI backend.

### Existing locally installed coding CLIs (experimental, opt-in)

The tool may invoke Claude Code or Codex installed on your own POSIX machine.
These are **prompt-only advisory** adapters, not autonomous coding agents. They
do not browse, inspect projects, send repo paths, launch subagents or use
external tools. The user's verified personal plan must have extra billing
disabled; normal local login is reused by the CLI, never loaded or copied by
AICoFounder. Do not use these with managed/enterprise configurations or paid
API credentials. An existing login does not prove a no-cost entitlement.

After verifying your own plan, actual CLI install and absence of managed
customizations, opt in for the current shell only. This is an acknowledgement,
not a secret, price guarantee or billing switch.

```sh
export AICOFOUNDER_CLAUDE_CONSENT=personal-plan-no-extra-billing-no-managed-hooks
aicofounder --provider claude --minimal
# OR, for your installed Codex:
export AICOFOUNDER_CODEX_CONSENT=personal-plan-no-extra-billing-no-managed-hooks
aicofounder --provider codex --minimal
```

The project dashboard also exposes these options. Choosing one does not run the
executable or authenticate; an actual analysis request runs a bounded child
process in an empty temporary working directory. Claude Code checks version
2.1.259 or newer and its CLI-reported personal claude.ai authentication method;
the adapter denies known managed policy files. It disables built-in and MCP
tools, hooks, slash expansion, chrome and session persistence, and denies all
permission prompts. Codex uses read-only, ephemeral mode, no approval
escalation, user config ignored, disables shell/unified exec, hooks, plugins,
apps, goals, memory, subagents, image tool and web search, and requires its
ChatGPT sign-in. Unsupported flags, stale login, output errors, tool events or
timeouts fail closed. The allowed environment contains only HOME, filtered
PATH and basic terminal metadata; custom credential stores may not work.

These modes are not a security boundary against a malicious CLI binary or
administrator-managed settings; only use trusted official binaries and a
verified personal/unmanaged account. To avoid disclosing input, use
non-confidential text only. An actual login is not tested here; fake executable
tests exercise the transport and failure behavior. The native CLI itself may
refresh its own cached login or report metered usage; no account changes are
made by AICoFounder. Do not enable paid overages.

Antigravity and OpenCode are visible but disabled: their documented headless
modes do not yet establish a safe isolated no-tool startup when global
customizations/hooks/plugins are present. No arbitrary command fallback.
Official references: [Claude CLI](https://code.claude.com/docs/en/cli-reference),
[Claude managed hooks](https://code.claude.com/docs/en/hooks),
[Codex read-only example](https://developers.openai.com/cookbook/examples/codex/code_modernization),
[Antigravity headless](https://antigravity.google/docs/cli/headless/),
[OpenCode configuration](https://opencode.ai/docs/config/).

### Hosted Groq (optional, may incur charges depending on your account)

Confirm your exact account plan, model access and usage limits before using any
external provider. Groq Free and Developer tiers differ; a key is not proof
of a free plan. See [Groq rate limits](https://console.groq.com/docs/rate-limits)
and [billing FAQ](https://console.groq.com/docs/billing-faqs).
No secrets are loaded from tracked or automatically discovered .env files.
Export your own authorized key securely in your shell (do not embed it in code):

```sh
export AICOFOUNDER_PROVIDER=groq
export GROQ_MODEL=openai/gpt-oss-120b
# Export GROQ_API_KEY securely through your existing secret setup.
aicofounder
```

Groq's legacy Llama 3.3 70B model was [retired on Free and Developer plans
August 16, 2026](https://console.groq.com/docs/deprecations); the default is the
documented replacement, overridable for your actual authorized account. The
SDK uses bounded requests, no automatic retries, and explicit successful text
validation. Hosted research runs a search request only after explicit opt-in
and a configured provider. The technical audit sends a limited listing of
non-hidden relative filenames, not file contents, and labels this limit.
The previous Gemini CLI bridge remains disabled pending safe, current
read-only permissions and service support. No automatic provider fallback.

### Local report exports

The source-checkout TUI uses local SQLite project state and exports Markdown into the repository's
`reports/` directory; installed runs use `~/.venture/reports/`. A custom `StateManager(db_path=...)` uses a `reports/`
directory beside that database. A completed report keeps the existing named
timestamp format; repeats within the same second get `_2`, `_3`, etc. An
existing file is not replaced. Exports finish in a private temporary file before
exclusive publication; the destination filesystem must support hardlinks. If a
write or publication fails, or the 1,000 timestamp variants are exhausted, the
operation raises an error rather than overwrite an earlier report. This is
verified on a disposable Linux filesystem, not all native filesystems. Use a trusted local report directory. Simple ASCII names retain their existing filename format; other project names use a bounded SHA-256 encoded component, never a path. The full project name remains in the report.

Offline report regression (Python standard library only):
```sh
python3 -m unittest discover -s tests -v
```

The standard-library tests validate storage and reports. With the declared
optional dependencies installed, the same command also exercises the actual
Textual project hub: create a normal named project, return to the hub, reopen
after restart, select literal names safely, preserve an existing duplicate
name, and review project-specific evidence at 80×24 and 120×36 terminal sizes.
The focused headless Textual tests also exercise a fresh project and canvas,
stage, hypothesis, evidence, experiment, reported result, restart, prioritized
review, repeated exclusive export, invalid-date correction and cancel with
no write. The framework selection mapping and blank-input encoding were checked for
all 12 schemas, with actual Textual entry, correction, restart, review and export
of each structured framework model and a complete draft marketing brief. Tests cover literal decimal values, unknowns retained as null, invalid
nested counts, rejected cross-project/mismatched choices and missing rights.
They were run on Python 3.12 and Textual 8.2.8; all five previously broken AI UI actions were additionally exercised with
synthetic SDK responses and isolated SQLite (success, timeout and missing
configuration), plus direct malformed/auth/rate-limit/null response tests.
The local transport rejects remote URLs and redirects. The actual local CPU
mode was exercised separately. Hosted live inference, user accounts and
physical terminal rendering remain unverified. The historical consumer
Gemini CLI service [transitioned in June 2026](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/);
the legacy bridge description above is not proof of a current free entitlement
or quota. Check actual authorized provider setup, rights, and cost limits before
any hosted run. No model or web requests are needed for the offline report tests.
