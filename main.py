#!/usr/bin/env python3
import sys


def main():
    command = "aicofounder" if __package__ else "python main.py"
    args = sys.argv[1:]
    provider = None
    if args and args[0] == "--providers":
        print("offline: default, no model calls\nlocal: explicit loopback CPU AI\ngroq: hosted API, check cost and credentials\nclaude: personal logged-in CLI, opt-in only\ncodex: personal logged-in CLI, opt-in only\nAntigravity/OpenCode: unavailable (tool isolation not verified)\nGemini CLI: disabled")
        return 0
    if args and args[0] == "--provider":
        if len(args) < 2 or args[1] not in ("offline", "local", "groq", "claude", "codex"):
            print("Use --provider offline, local, groq, claude or codex. Antigravity/OpenCode/Gemini are unavailable.", file=sys.stderr)
            return 2
        provider = args[1]
        args = args[2:]
        if args and args[0] == "--founder":
            print("The --founder workflow is offline; omit --provider.", file=sys.stderr)
            return 2
    try:
        if args and args[0] in ("--help", "-h"):
            print(f"Usage: {command} [--provider offline|local|groq|claude|codex] [--minimal] or --founder [--db PATH] PROJECT COMMAND")
            print("Offline founder commands: init, show, export, frameworks, stage, hypothesis, evidence, experiment, result, model, brief")
            print("Use --providers to list available backend types; selecting a provider does not invoke it.")
            print("Use --version to see installed package metadata.")
            return 0
        if args and args[0] == "--version":
            if __package__:
                from importlib.metadata import version
                print(version("aicofounder-cli"))
            else:
                print("Source checkout (install the package for version metadata).")
            return 0
        if args and args[0] == "--founder":
            if __package__:
                from .founder_workflow import cli
            else:
                from founder_workflow import cli
            return cli(args[1:])
        if args and args[0] in ["--minimal", "-m"]:
            if __package__:
                from . import venture_minimal
            else:
                import venture_minimal
            import asyncio
            asyncio.run(venture_minimal.run_minimal(provider=provider) if provider is not None else venture_minimal.run_minimal())
        else:
            if __package__:
                from . import venture_tui
            else:
                import venture_tui
            venture_tui.main(provider=provider) if provider is not None else venture_tui.main()
        return 0
    except ModuleNotFoundError as error:
        if error.name in {"textual", "rich", "groq", "dotenv", "ddgs"}:
            print("Interactive dependencies are missing. From the repository root install with pip install '.[tui]'. "
                  "The --founder workflow works without these extras.", file=sys.stderr)
            return 2
        raise
    except Exception as error:
        print(f"\033[31m[!] Venture Error: {error}\033[0m", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
