"""Smoke-test the real installed package from a disposable directory/home.

Run this with the installed virtual environment's Python, not the checkout's
uninstalled interpreter. --tui also exercises the optional installed TUI.
"""
import argparse
import asyncio
from contextlib import contextmanager
from importlib.metadata import distribution
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import tempfile
from unittest.mock import patch


@contextmanager
def inside(path):
    old = Path.cwd()
    os.chdir(path)
    try:
        yield
    finally:
        os.chdir(old)


def smoke(tui):
    import aicofounder
    metadata = distribution("aicofounder-cli")
    package = Path(aicofounder.__file__).resolve().parent
    assert package.is_relative_to(Path(metadata.locate_file("")).resolve()), "Not an installed package"
    assert (package / "venture.css").is_file(), "Missing installed stylesheet"
    executable = Path(sysconfig.get_path("scripts")) / ("aicofounder.exe" if os.name == "nt" else "aicofounder")
    assert executable.is_file(), "Installed console entry point is missing"
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        cwd = root / "working"
        home = root / "home"
        cwd.mkdir()
        home.mkdir()
        # No inherited provider credentials; dotenv is disabled for this test.
        env = {"PATH": os.defpath, "HOME": str(home), "USERPROFILE": str(home),
               "PYTHON_DOTENV_DISABLED": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

        def run(*args, status=0):
            result = subprocess.run([str(executable), *args], cwd=cwd, env=env,
                                    text=True, capture_output=True, timeout=20)
            assert result.returncode == status, (args, result.returncode, result.stdout, result.stderr)
            return result.stdout + result.stderr

        assert run("--version").strip() == metadata.version
        assert "aicofounder" in run("--help")
        name = "Installed fictional project"
        run("--founder", name, "init", "--idea", "Local workflow", "--audience", "Fictional operator",
            "--problem", "Synthetic problem")
        run("--founder", name, "hypothesis", "--id", "h1", "--domain", "customer",
            "--claim", "Synthetic install proof", "--impact", "high")
        assert "Synthetic install proof" in run("--founder", name, "show")
        first = Path(run("--founder", name, "export").strip())
        second = Path(run("--founder", name, "export").strip())
        assert first.parent == home / ".venture" / "reports"
        assert first != second and b"Synthetic install proof" in first.read_bytes()
        assert not (package / "reports").exists(), "Reports written inside distribution"

        if not tui:
            import importlib.util
            if importlib.util.find_spec("textual") is None:
                assert "Interactive dependencies are missing" in run(status=2)
        else:
            async def actual_tui():
                from textual.widgets import Button, RichLog, Select, Input
                from ddgs import DDGS  # Verify actual declared import only; never query it.
                from aicofounder.venture_tui import VentureTUI, ProjectButton
                from aicofounder.founder_tui import FounderWorkspace, FounderRecordForm

                assert DDGS is not None

                async def click(app, pilot, selector):
                    button = app.screen.query_one(selector, Button)
                    button.scroll_visible(animate=False)
                    await pilot.pause()
                    assert await pilot.click(button), selector
                    await pilot.pause()

                app = VentureTUI()
                async with app.run_test(size=(80, 24)) as pilot:
                    await pilot.pause()
                    project = next(b for b in app.screen.query(ProjectButton) if b.project_name == name)
                    await click(app, pilot, "#" + project.id)
                    await click(app, pilot, "#p_founder")
                    assert isinstance(app.screen, FounderWorkspace)
                    log = app.screen.query_one("#founder-ledger", RichLog)
                    assert "Synthetic install proof" in " ".join(line.text.strip() for line in log.lines)
                    await click(app, pilot, "#add-stage")
                    assert isinstance(app.screen, FounderRecordForm)
                    app.screen.query_one("#record-id", Input).value = "s1"
                    app.screen.query_one("#record-stage", Select).value = "validation"
                    await click(app, pilot, "#record-save")
                    assert isinstance(app.screen, FounderWorkspace)

            with patch.dict(os.environ, env, clear=True), inside(cwd):
                asyncio.run(actual_tui())
            assert "Stage: validation" in run("--founder", name, "show")
        print("Installed core entry point, package resource, project storage and report paths passed"
              + ("; installed TUI/CLI interoperability passed." if tui else "."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tui", action="store_true")
    smoke(parser.parse_args().tui)
