import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

load=runpy.run_path(str(Path(__file__).resolve().parents[1]/"launcher/core/runtime.py"))["load"]
rel=load("reliability")


class Reliability(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home=Path(tmp.name).resolve()
        for p in (patch.object(Path,"home",return_value=home),
                  patch.dict(os.environ,CLAUDE_CODE_SESSION_ID="fixture-session",DEV_SKILLS_NO_STATS="1")):
            p.start()
            self.addCleanup(p.stop)
        self.book=load("taskbook",TASK_ROOT=home/"tasks")
        self.handler=load("brief",PROBE=load("inspect_repo",sensitive=lambda x:False))
        self.items=[]
        self.pairs=[]
        for name in ("producer","consumer"):
            root=home/name
            (root/".zed").mkdir(parents=True)
            data=[dict(label="Verify",command="true",cwd="$ZED_WORKTREE_ROOT")]
            (root/".zed/tasks.json").write_text(json.dumps(data))
            self.items.append((name,dict(root=str(root),snapshot=name,branch="test",head="head",
                              guides=[],skills=[],total=0,hidden=0,changes=[])))
            self.pairs+=["--task",str(root),"Verify"]
        self.begin()

    def begin(self):
        with patch.object(sys,"argv",["dev","resume","ticket","--agent"]):
            self.book["remember"]("ticket",{"fixture":True})

    def call(self,*args,action="context"):
        with contextlib.redirect_stdout(io.StringIO()):
            self.handler["main"]([action,"ticket",*args],self.book,lambda *a:self.items)

    def state(self):
        return rel["report"](self.book)["claude"]

    def inspect(self):
        for _,item in self.items:self.call("--root",item["root"])

    def test_scoped_run(self):
        self.assertIn("missing_inspection",self.state())
        self.call("--root",self.items[0][1]["root"])
        with self.assertRaises(SystemExit):self.call("--before-check")
        with self.assertRaises(SystemExit):self.call(*self.pairs,"--run")
        self.inspect()
        self.call(*self.pairs)
        self.assertIn("missing_baseline",self.state())
        self.call(*self.pairs,"--run")
        self.assertIn("missing_handoff",self.state())
        self.call("--done","tested","--next","review",action="handoff")
        self.call("--guard")
        self.assertIn("guard_passed_at_last_probe",self.state())
        self.items[-1][1]["snapshot"]="edited"
        with self.assertRaises(SystemExit):self.call("--guard")
        self.assertIn("needs_guard",self.state())
        self.begin()
        with self.assertRaises(SystemExit):self.call("--guard")
        self.assertNotIn("fixture-session",(self.book["ROOT"]/"tasks.json").read_text())

    def test_wrong_session_and_failure(self):
        with patch.dict(os.environ,CLAUDE_CODE_SESSION_ID="other"):
            with self.assertRaises(SystemExit):self.inspect()
        self.inspect()
        with self.assertRaises(SystemExit):self.call(*self.pairs[:3],"--run")
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],1)):
            with self.assertRaises(SystemExit):self.call(*self.pairs,"--run")
        self.assertIn("failed_check",self.state())
        self.items[0][1]["branch"]="other"
        with self.assertRaises(SystemExit):self.call("--before-check")

    def test_stop_is_scoped_and_once(self):
        events=[]
        stop=lambda **kw:rel["stop"](kw,self.book,events.extend)
        self.assertEqual(stop(session_id="other"),{})
        self.assertEqual(stop(session_id="fixture-session",stop_hook_active=True),{})
        self.assertEqual(stop(session_id="fixture-session")["decision"],"block")
        self.assertEqual(stop(session_id="fixture-session"),{})
        self.assertEqual(events,[("stop_review","@claude")])

    def test_stop_rechecks_stale(self):
        self.inspect()
        self.call(*self.pairs,"--run")
        self.call("--done","verified","--next","review",action="handoff")
        self.call("--guard")
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],1)) as verify:
            result=rel["stop"]({"session_id":"fixture-session"},self.book,lambda e:None)
            self.assertEqual(verify.call_args.args[0][-2:],["--","ticket"])
            self.assertEqual(result["decision"],"block")
            self.assertIn("needs_guard",self.state())

    def test_codex_and_manual(self):
        with patch.dict(os.environ,CLAUDE_CODE_SESSION_ID="",CODEX_THREAD_ID="thread"):
            self.begin()
            self.assertIn("codex",rel["report"](self.book))
            with patch.object(sys,"argv",["dev","start","--agent","--dry-run"]):
                self.book["remember"]("dry",{})
            self.assertEqual(sum(rel["report"](self.book)["codex"].values()),1)
