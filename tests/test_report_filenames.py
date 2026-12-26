"""Synthetic filename-component regressions; no external reads."""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime

from state_manager import StateManager, report_project_component

class FilenameTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.db=self.root/"projects.db"
        self.state=StateManager(str(self.db))
    def test_safe_existing_name_format_preserved(self):
        self.assertEqual(report_project_component("Tea Studio"),"Tea Studio")
    def test_unsafe_names_remain_inside_report_directory(self):
        names=["../outside", "x/../../outside", r"..\outside", r"C:\outside", "/absolute", "x:y", "കേരളം", "a"*1000]
        sentinel=self.root/"outside"
        sentinel.write_bytes(b"synthetic sentinel")
        expected=set()
        with patch("state_manager.datetime") as clock:
            clock.now.return_value=datetime(2026,12,25,10,30,45)
            for name in names:
                self.state.save_project(name,{"idea":"synthetic"})
                one=Path(self.state.export_report(name))
                two=Path(self.state.export_report(name))
                self.assertEqual(one.parent,self.root/"reports")
                self.assertEqual(two.parent,one.parent)
                self.assertNotEqual(one,two)
                self.assertIn("encoded-"+hashlib.sha256(name.encode()).hexdigest(),one.name)
                self.assertLess(len(one.name.encode()),255)
                self.assertIn(name,one.read_text())
                expected.update((one,two))
        self.assertEqual(set((self.root/"reports").iterdir()),expected)
        self.assertEqual(sentinel.read_bytes(),b"synthetic sentinel")
    def test_preexisting_symlink_not_followed_or_replaced(self):
        name="../outside"
        self.state.save_project(name,{"idea":"synthetic"})
        sentinel=self.root/"sentinel"
        sentinel.write_bytes(b"unchanged")
        target=self.root/"reports"/f"Report_{report_project_component(name)}_2026-12-25_10-30-45.md"
        target.symlink_to(sentinel)
        with patch("state_manager.datetime") as clock:
            clock.now.return_value=datetime(2026,12,25,10,30,45)
            report=Path(self.state.export_report(name))
        self.assertTrue(target.is_symlink()); self.assertEqual(sentinel.read_bytes(),b"unchanged")
        self.assertNotEqual(report,target);self.assertIn("synthetic",report.read_text())

if __name__=="__main__": unittest.main()
