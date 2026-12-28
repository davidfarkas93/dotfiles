"""Use independent temporary homes to verify the shared profile contract."""
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]/"launcher/core"
runtime = runpy.run_path(str(root/"runtime.py"))
load = runtime["load"]


class Core(unittest.TestCase):
    def test_isolated_tasks_and_handoffs(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            first=load("taskbook", TASK_ROOT=base/"first")
            second=load("taskbook", TASK_ROOT=base/"second")
            first["remember"]("demo",{"branch":"main"},note="next")
            with second["locked"]() as rows:
                self.assertEqual(rows,[])
            with first["locked"]() as rows:
                row=first["select"](rows)
                self.assertEqual(row["note"],"next")
                renderer=load("brief",PROBE={"sensitive":lambda x:False})
                self.assertIn("next",renderer["render"](row,[],{"next":"next"},"now"))
            self.assertEqual((base/"first/tasks.json").stat().st_mode & 0o777,0o600)
            with self.assertRaises(SystemExit):
                first["remember"]("demo",{},url="https://invalid.invalid/?q=test")

    def test_local_discovery(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            (base/"group/a/.git").mkdir(parents=True)
            (base/"linked").mkdir()
            (base/"linked/.git").touch()
            (base/"node_modules/demo/.git").mkdir(parents=True)
            (base/"alias").symlink_to(base/"group")
            self.assertEqual(set(load("desktop")["repositories"](base)),
                             {str(base/"group/a"),str(base/"linked")})

    def test_loader_guards(self):
        with self.assertRaises(ValueError):load("../dev")
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            f=base/"health.py"
            f.symlink_to(root/"health.py")
            with patch.dict(runtime["checked"].__globals__,ROOT=base):
                with self.assertRaises(SystemExit):load("health")

    def test_report(self):
        report=load("health")["Report"]()
        report.add("fixture",False,"review")
        with patch("builtins.print"),self.assertRaises(SystemExit):
            report.finish(True)
