"""Synthetic report export tests; no TUI, engines, credentials or network."""
import concurrent.futures
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import state_manager

FIXED = datetime(2026, 12, 25, 10, 30, 45)
PROJECT = "Tea Studio"


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="report-export-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"
        self.repo = self.base / "repo"
        self.home.mkdir()
        self.repo.mkdir()
        # Exercise the documented default StateManager path in a disposable
        # home/module directory; never inspect or load a user's actual DB.
        with patch.object(state_manager.os.path, "expanduser", return_value=str(self.home)), \
             patch.object(state_manager, "__file__", str(self.repo / "state_manager.py")):
            self.manager = state_manager.StateManager()
        self.clock = patch.object(state_manager, "datetime")
        self.mock_clock = self.clock.start()
        self.mock_clock.now.return_value = FIXED
        self.addCleanup(self.clock.stop)
        self.manager.save_project(PROJECT, {"idea": "Synthetic original"})

    def test_original_name_unchanged_without_collision(self):
        path = Path(self.manager.export_report(PROJECT))
        self.assertEqual(path.name, "Report_Tea Studio_2026-12-25_10-30-45.md")
        self.assertEqual(path.parent, self.repo / "reports")
        self.assertIn("Synthetic original", path.read_text(encoding="utf-8"))

    def test_two_exports_same_second_preserve_both_revisions(self):
        first = Path(self.manager.export_report(PROJECT))
        prior = first.read_bytes()
        self.manager.save_project(PROJECT, {"idea": "Synthetic revision"})
        second = Path(self.manager.export_report(PROJECT))
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), prior)
        self.assertIn("Synthetic original", first.read_text(encoding="utf-8"))
        self.assertIn("Synthetic revision", second.read_text(encoding="utf-8"))
        self.assertEqual(second.name, "Report_Tea Studio_2026-12-25_10-30-45_2.md")

    def test_existing_report_path_never_overwritten(self):
        target = self.repo / "reports" / "Report_Tea Studio_2026-12-25_10-30-45.md"
        sentinel = b"user's prior synthetic report bytes"
        target.write_bytes(sentinel)
        new = Path(self.manager.export_report(PROJECT))
        self.assertNotEqual(target, new)
        self.assertEqual(target.read_bytes(), sentinel)

    def test_existing_suffix_also_preserved(self):
        path1 = Path(self.manager.export_report(PROJECT))
        path2 = Path(self.manager.export_report(PROJECT))
        before = [path1.read_bytes(), path2.read_bytes()]
        self.manager.save_project(PROJECT, {"idea": "Synthetic third"})
        path3 = Path(self.manager.export_report(PROJECT))
        self.assertEqual(len({path1, path2, path3}), 3)
        self.assertEqual([path1.read_bytes(), path2.read_bytes()], before)
        self.assertIn("Synthetic third", path3.read_text(encoding="utf-8"))

    def test_concurrent_exports_each_keep_distinct_report_file(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            names = list(pool.map(lambda _n: self.manager.export_report(PROJECT), range(8)))
        self.assertEqual(len(set(names)), 8)
        self.assertEqual(len(list((self.repo / "reports").glob("*.md"))), 8)
        for name in names:
            self.assertIn("Synthetic original", Path(name).read_text(encoding="utf-8"))

    def test_unicode_report_content_roundtrip(self):
        self.manager.save_project(PROJECT, {"idea": "കേരളം — fictional"})
        path = Path(self.manager.export_report(PROJECT))
        self.assertIn("കേരളം — fictional", path.read_text(encoding="utf-8"))

    def test_missing_project_legacy_return_unchanged(self):
        self.assertEqual(self.manager.export_report("Synthetic missing"), "Project not found.")
        self.assertEqual(list((self.repo / "reports").iterdir()), [])


    def test_custom_database_exports_beside_db(self):
        custom = self.base / "custom" / "projects.db"
        custom.parent.mkdir()
        manager = state_manager.StateManager(db_path=str(custom))
        manager.save_project(PROJECT, {"idea": "Synthetic isolated custom DB"})
        path = Path(manager.export_report(PROJECT))
        self.assertEqual(path.parent, custom.parent / "reports")
        self.assertIn("Synthetic isolated custom DB", path.read_text(encoding="utf-8"))
        self.assertEqual(list((self.repo / "reports").iterdir()), [])

    def test_two_processes_publish_distinct_complete_reports(self):
        custom = self.base / "processes" / "projects.db"
        custom.parent.mkdir()
        manager = state_manager.StateManager(db_path=str(custom))
        manager.save_project(PROJECT, {"idea": "Synthetic subprocess"})
        script = """
import sys
from datetime import datetime
from unittest.mock import patch
from state_manager import StateManager
manager = StateManager(db_path=sys.argv[1])
with patch("state_manager.datetime") as clock:
    clock.now.return_value = datetime(2026, 12, 25, 10, 30, 45)
    sys.stdin.readline()
    print(manager.export_report(sys.argv[2]), flush=True)
"""
        children = []
        try:
            for _ in range(2):
                children.append(subprocess.Popen(
                    [sys.executable, "-B", "-c", script, str(custom), PROJECT],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    text=True, cwd=Path(state_manager.__file__).resolve().parent,
                    env={"PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1"},
                ))
            for child in children:
                child.stdin.write("start\n")
                child.stdin.flush()
            paths = []
            for child in children:
                stdout, stderr = child.communicate(timeout=10)
                self.assertEqual(child.returncode, 0, stderr)
                paths.append(Path(stdout.strip()))
            self.assertEqual(len(set(paths)), 2)
            self.assertEqual(set(paths), set((custom.parent / "reports").glob("*.md")))
            for path in paths:
                self.assertIn("Synthetic subprocess", path.read_text(encoding="utf-8"))
            self.assertEqual(list((custom.parent / "reports").glob(".report-*")), [])
        finally:
            for child in children:
                if child.poll() is None:
                    child.kill()
                    child.communicate(timeout=5)

    def test_partial_staging_write_failure_cleans_only_owned_stage(self):
        earlier = Path(self.manager.export_report(PROJECT))
        unrelated = earlier.parent / ".report-unrelated.tmp"
        unrelated.write_bytes(b"unrelated synthetic bytes")
        before = earlier.read_bytes()
        factory = state_manager.tempfile.NamedTemporaryFile

        class PartialWriter:
            def __init__(self, *args, **kwargs):
                self.file = factory(*args, **kwargs)
            def __enter__(self):
                self.file.__enter__()
                self.name = self.file.name
                return self
            def __exit__(self, *exc_info):
                return self.file.__exit__(*exc_info)
            def write(self, data):
                self.file.write(data[:6])
                raise OSError("synthetic partial write")

        with patch.object(state_manager.tempfile, "NamedTemporaryFile", PartialWriter):
            with self.assertRaisesRegex(OSError, "synthetic partial write"):
                self.manager.export_report(PROJECT)
        self.assertEqual(earlier.read_bytes(), before)
        self.assertEqual(unrelated.read_bytes(), b"unrelated synthetic bytes")
        self.assertEqual(set(earlier.parent.iterdir()), {earlier, unrelated})

    def test_staging_write_failure_preserves_existing_and_cleans_stage(self):
        previous = Path(self.manager.export_report(PROJECT))
        before = previous.read_bytes()
        with patch.object(state_manager.os, "fsync", side_effect=OSError("synthetic write failure")):
            with self.assertRaisesRegex(OSError, "synthetic write failure"):
                self.manager.export_report(PROJECT)
        self.assertEqual(previous.read_bytes(), before)
        self.assertEqual(list(previous.parent.iterdir()), [previous])

    def test_unsupported_exclusive_publication_fails_and_cleans_stage(self):
        previous = Path(self.manager.export_report(PROJECT))
        before = previous.read_bytes()
        with patch.object(state_manager.os, "link", side_effect=PermissionError("synthetic unavailable")):
            with self.assertRaisesRegex(OSError, "publish report exclusively"):
                self.manager.export_report(PROJECT)
        self.assertEqual(previous.read_bytes(), before)
        self.assertEqual(list(previous.parent.iterdir()), [previous])

    def test_bounded_collision_exhaustion_preserves_existing_and_cleans_stage(self):
        with patch.object(state_manager, "REPORT_COLLISION_LIMIT", 2):
            paths = [Path(self.manager.export_report(PROJECT)) for _ in range(2)]
            before = [p.read_bytes() for p in paths]
            with self.assertRaisesRegex(FileExistsError, "variants exhausted"):
                self.manager.export_report(PROJECT)
        self.assertEqual([p.read_bytes() for p in paths], before)
        self.assertEqual(set(paths), set(paths[0].parent.iterdir()))

if __name__ == "__main__":
    unittest.main()
