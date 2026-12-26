# AICoFounder CLI (Gemini Bridged)

A Python CLI for startup planning, evidence-based decisions and optional AI-assisted research. The offline founder ledger is available without provider authentication; live model integrations are not independently verified by this change.

> Building this in the open — if it saves you time, a star helps others find it.
> Found a bug, or have an idea? [Open an issue](https://github.com/ziuus/aicofounder-cli/issues).
> New validation prompts and research sources welcome.

## Features

- **Gemini CLI Bridge (held)**: Previously used the existing `gemini` login; unattended tool approval is disabled pending a verified read-only integration. Offline founder decisions are available now.
- **Rich Terminal UI**: Gorgeous formatting, spinners, and Markdown rendering powered by `rich`.
- **Optional research integration (not live-tested)**: uses `ddgs` for search and requires verified, authorized provider setup where applicable.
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
The optional interactive provider modes remain separately unverified.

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

## How it works
The previous bridge invoked the `gemini` command in headless mode (`gemini -p "..." --output-format json`) to perform AI analysis. The Gemini bridge is intentionally on hold until read-only tool permissions can be verified; the prior invocation enabled unattended tool approval. The offline founder workflow does not invoke any model. Existing Groq text-only analysis remains separately available if configured; no external provider behavior was verified in this change.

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
all 12 schemas, with actual Textual entry, correction, restart, review and export of
market sizing, unit economics, a customer job, and a complete draft marketing
brief. Tests cover literal decimal values, unknowns retained as null, invalid
nested counts, rejected cross-project/mismatched choices and missing rights.
They were run on Python 3.12 and Textual 8.2.8; other UI screens, physical
terminal rendering, live providers and user accounts remain unverified. The historical consumer
Gemini CLI service [transitioned in June 2026](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/);
the legacy bridge description above is not proof of a current free entitlement
or quota. Check actual authorized provider setup, rights, and cost limits before
any hosted run. No model or web requests are needed for the offline report tests.
