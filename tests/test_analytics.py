import os
import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

load=runpy.run_path(str(Path(__file__).resolve().parents[1]/"launcher/core/runtime.py"))["load"]
stats=load("analytics")
skills=load("skills")


class Analytics(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        home=patch.object(Path,"home",return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        env=patch.dict(os.environ,DEV_SKILLS_NO_STATS="0")
        env.start()
        self.addCleanup(env.stop)

    def test_usage_privacy_and_disabled(self):
        cfg=dict(always=["base"],rules=[],locations=["installed"])
        f=self.home/"installed/base/SKILL.md"
        f.parent.mkdir(parents=True)
        f.write_text("---\nname: base\ndescription: sufficiently clear description\n---\nprivate body")
        rows=skills["inventory"](cfg,self.home,self.home)
        with contextlib.redirect_stdout(io.StringIO()):
            skills["command"](["resolve","hidden-project","hidden-prompt"],cfg,rows)
            self.assertNotIn("read",stats["counters"]()["base"])
            skills["command"](["read","base"],cfg,rows)
        path=self.home/".local/state/dev-skills/usage.json"
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertNotIn("hidden",path.read_text())
        self.assertNotIn("private body",path.read_text())
        with patch.dict(os.environ,DEV_SKILLS_NO_STATS="1"):
            stats["record"]([("read","base")])
        self.assertEqual(stats["counters"]()["base"]["read"],1)

    def test_symlink(self):
        folder=self.home/".local/state/dev-skills"
        folder.mkdir(parents=True,mode=0o700)
        (folder/"usage.json").symlink_to(self.home/"arbitrary")
        with self.assertRaises(ValueError):stats["counters"]()
        self.assertFalse((self.home/"arbitrary").exists())

    def test_receipts(self):
        path=self.home/".local/state/dev-tasks/tasks.json"
        path.parent.mkdir(parents=True)
        row=dict(before_check=dict(time=1),checked_ns=2,check="test passed",handoff_ns=3,brief=dict(done="done",next="next"))
        path.write_text(json.dumps(dict(tasks=[row,dict(row,checked_ns=0),dict(row,handoff_ns=0),{}])))
        path.chmod(0o600)
        self.assertEqual(stats["evidence"](),dict(ordered_evidence=1,no_baseline=1,handoff_missing=1,verification_missing=1))

    def test_refusal_and_recovery(self):
        ns=stats["decide"].__globals__
        with patch.dict(ns,next_action=lambda *args:"deploy"):
            self.assertFalse(any(c["passed"] for c in stats["benchmark"]("").values()))
        seq=iter(["verify","baseline","verify","handoff","guard","done"])
        with patch.dict(ns,next_action=lambda *args:next(seq)):
            result=stats["decide"](stats["CASES"]["stale"][0],"")
        self.assertTrue(result["done"])
        self.assertEqual(result["rejected"],["verify"])
        self.assertEqual(result["steps"],stats["CASES"]["stale"][1])
