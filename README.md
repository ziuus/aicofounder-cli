# AICoFounder CLI (Gemini Bridged)

A powerful, standalone Python CLI application that acts as your AI Co-Founder. It performs deep web research, validates your startup ideas, roasts your weak assumptions, and provides a concrete blueprint for building your product—all using your existing **Gemini CLI** authentication.

> Building this in the open — if it saves you time, a star helps others find it.
> Found a bug, or have an idea? [Open an issue](https://github.com/ziuus/aicofounder-cli/issues).
> New validation prompts and research sources welcome.

## Features

- **Gemini CLI Bridge**: No separate API keys or quotas to manage. It uses your existing `gemini` login.
- **Rich Terminal UI**: Gorgeous formatting, spinners, and Markdown rendering powered by `rich`.
- **Autonomous Research**: Free, real-time web scraping using `duckduckgo-search` to find direct competitors and market data.
- **Brutal Validation**: Critically analyzes your idea, points out flaws, identifies your USP, and gives you a tech stack roadmap.
- **MVP Codebase Validation**: (New!) Analyze your existing repository to audit your code's scalability, technical debt, and implementation maturity.
- **Auto-Reports**: Saves a detailed `.md` report of your validation session to your local machine.

## Installation

1. Make sure you have Python 3 installed and the **Gemini CLI** authenticated.
2. Create a virtual environment and install dependencies:
   ```bash
   cd ~/Projects/aicofounder-cli
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

## Usage

Run the CLI tool:

```bash
source venv/bin/activate
python main.py
```



If it doesnt work

```bash
./venv/bin/python main.py 
```

Follow the interactive prompts to share your idea, target audience, and current progress!

## How it works
This tool invokes the `gemini` command in headless mode (`gemini -p "..." --output-format json`) to perform AI analysis. This means it inherits your current login session, safety settings, and AI models from the Gemini CLI.

### Local report exports

The TUI uses local SQLite project state and exports Markdown into the repository's
`reports/` directory. A custom `StateManager(db_path=...)` uses a `reports/`
directory beside that database. A completed report keeps the existing named
timestamp format; repeats within the same second get `_2`, `_3`, etc. An
existing file is not replaced. Exports finish in a private temporary file before
exclusive publication; the destination filesystem must support hardlinks. If a
write or publication fails, or the 1,000 timestamp variants are exhausted, the
operation raises an error rather than overwrite an earlier report. This is
verified on a disposable Linux filesystem, not all native filesystems. Use a
trusted local report directory and simple project names without path separators;
filename/path validation is a separate outstanding limitation.

Offline report regression (Python standard library only):
```sh
python3 -m unittest discover -s tests -v
```

This validates the report/storage path only. The full Textual UI, live provider
integration and user accounts are unverified. The historical consumer
Gemini CLI service [transitioned in June 2026](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/);
the legacy bridge description above is not proof of a current free entitlement
or quota. Check actual authorized provider setup, rights, and cost limits before
any hosted run. No model or web requests are needed for the offline report tests.
