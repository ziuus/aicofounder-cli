#!/usr/bin/env python3
import sys


def main():
    command = "aicofounder" if __package__ else "python main.py"
    try:
        if len(sys.argv) > 1 and sys.argv[1] in ("--help", "-h"):
            print(f"Usage: {command} [--minimal | --founder [--db PATH] PROJECT COMMAND]")
            print("Offline founder commands: init, show, export, frameworks, stage, hypothesis, evidence, experiment, result, model, brief")
            print("Use --version to see installed package metadata.")
            return 0
        if len(sys.argv) > 1 and sys.argv[1] == "--version":
            if __package__:
                from importlib.metadata import version
                print(version("aicofounder-cli"))
            else:
                print("Source checkout (install the package for version metadata).")
            return 0
        if len(sys.argv) > 1 and sys.argv[1] == "--founder":
            if __package__:
                from .founder_workflow import cli
            else:
                from founder_workflow import cli
            return cli(sys.argv[2:])
        if len(sys.argv) > 1 and sys.argv[1] in ["--minimal", "-m"]:
            if __package__:
                from . import venture_minimal
            else:
                import venture_minimal
            import asyncio
            asyncio.run(venture_minimal.run_minimal())
        else:
            if __package__:
                from . import venture_tui
            else:
                import venture_tui
            venture_tui.main()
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
