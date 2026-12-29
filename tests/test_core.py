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

    def test_session_evidence(self):
        with tempfile.TemporaryDirectory() as t,patch.object(Path,"home",return_value=Path(t).resolve()),patch.dict(os.environ,DEV_SKILLS_NO_STATS="0"):
            stats=load("analytics")
            book=load("taskbook",TASK_ROOT=Path.home()/"tasks")
            for step in ("session","hint","stop"):data=stats["trace"](step,"synthetic-id",now=1)
            self.assertNotIn("synthetic-id",str(data))
            self.assertEqual(stats["evidence_summary"](data,book),{"sessions":1,"routed_sessions_with_stop":1})
            self.assertEqual(stats["trace"](None,now=32*86400),{})

    def test_prepare_cache(self):
        import subprocess as sp
        import shutil
        import json
        with tempfile.TemporaryDirectory() as t,patch.object(Path,"home",return_value=Path(t).resolve()):
            p=Path.home()/"project"
            p.mkdir()
            sp.run(["git","init","-q"],cwd=p,check=True)
            (p/".gitignore").write_text("node_modules\n.venv\n")
            prepare=load("prepare")["prepare"]
            self.assertIn("manual",prepare(p))
            package={"name":"sample","version":"1.0.0"}
            (p/"package.json").write_text(json.dumps(package))
            lock=p/"package-lock.json"
            lock.write_text(json.dumps(dict(package,lockfileVersion=3,packages={"":package})))
            self.assertEqual(prepare(p,"auto"),"manual")
            node=p/"node_modules"
            node.mkdir()
            with self.assertRaises(SystemExit):prepare(p,"enable")
            node.rmdir()
            if shutil.which("npm") and shutil.which("node"):
                self.assertIn("prepared",prepare(p,"enable"))
                old=node.resolve()
                self.assertIn("reused",prepare(p,"auto"))
                lock.write_text(lock.read_text()+"\n")
                with patch.dict(prepare.__globals__,build=lambda *a: (_ for _ in ()).throw(ValueError())):
                    with self.assertRaises(ValueError):prepare(p,"auto")
                self.assertEqual(old,node.resolve())
                self.assertIn("prepared",prepare(p,"auto"))
                self.assertNotEqual(old,node.resolve())
                prepare(p,"disable")
                self.assertEqual(prepare(p,"auto"),"manual")
            lock.unlink()
            if shutil.which("uv"):
                (p/"pyproject.toml").write_text('[project]\nname="sample"\nversion="1.0.0"\nrequires-python=">=3.9"\n')
                sp.run(["uv","lock","--offline","--no-config","--no-python-downloads"],cwd=p,check=True)
                self.assertIn("prepared",prepare(p,"enable"))
                self.assertIn("reused",prepare(p,"auto"))
                self.assertTrue((p/".venv/bin/python").is_file())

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

class Daily(unittest.TestCase):
    def setUp(self):
        import subprocess
        import datetime
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name).resolve()
        self.book=load("taskbook",TASK_ROOT=self.root/"book")
        self.day=load("day")
        self.bounds=self.day["bounds_for"](datetime.date.today())
        self.repo=self.root/"repo"
        self.repo.mkdir()
        def git(*args):
            subprocess.run(["git","-c","commit.gpgSign=false","-c","core.hooksPath=/dev/null",*args],
                           cwd=self.repo,capture_output=True,check=True)
        self.git=git
        git("init","-b","main")
        git("config","user.name","Example")
        git("config","user.email","me"+chr(64)+"example.invalid")
        git("commit","--allow-empty","-m","fixture")
        git("update-ref","refs/remotes/origin/main","HEAD")
        git("checkout","-b","task/demo")

    def test_calendar_and_author(self):
        self.git("commit","--allow-empty","--author=Peer <other"+chr(64)+"example.invalid>","-m","foreign")
        data=self.day["inspect"](self.repo,"demo",self.bounds)
        self.assertEqual([x["subject"] for x in data["commits"]],["fixture"])
        self.assertEqual(self.day["inspect"](self.repo,"demo",(1,2))["commits"],[])

    def test_finish(self):
        self.book["remember"]("demo",{})
        self.book["checked"]("demo","checks passed")
        probe=lambda row:self.day["local_probe"]([("repo",self.repo,"task/demo")])
        with patch("builtins.print"):
            self.day["finish"](["demo"],self.book,probe)
            with self.assertRaises(SystemExit):self.book["manage"](["finish","demo"])
            with self.book["locked"]() as rows:self.assertNotEqual(rows[0]["state"],"finished")
            self.day["finish"](["demo","--dry-run"],self.book,probe)
            (self.repo/"edit").touch()
            with self.assertRaises(SystemExit):
                self.day["finish"](["demo","--archive-merged"],self.book,probe)
            (self.repo/"edit").unlink()
            self.git("commit","--allow-empty","-m","work")
            with self.assertRaises(SystemExit):
                self.day["finish"](["demo","--archive-merged"],self.book,probe)
            self.git("update-ref","refs/remotes/origin/main","HEAD")
            with self.assertRaises(SystemExit):
                self.day["finish"](["demo","--archive-merged"],self.book,probe)
            snapshot=probe({})[0][0]["snapshot"]
            with self.book["locked"]() as rows:
                rows[0]["before_check"]={"repos":[["repo",snapshot]],"time":1}
            self.book["checked"]("demo","checks passed")
            self.day["finish"](["demo","--archive-merged"],self.book,probe)
        with self.book["locked"]() as rows:
            self.assertEqual(rows[0]["state"],"finished")
            self.assertIn("finished",self.day["activity"](rows,self.bounds)[0]["events"])

    def test_dedup_and_privacy(self):
        import json
        self.book["remember"]("demo",{},note="local note")
        def collect(bounds):
            return self.day["scan"]({"one":self.repo,"two":self.repo},bounds),[],[]
        with patch("builtins.print") as out:
            self.day["dashboard"](["report","--json"],self.book,collect)
        text=out.call_args.args[0]
        self.assertNotIn("local note",text)
        self.assertEqual(json.loads(text)["count"],1)

    def test_partial(self):
        with patch("builtins.print"),self.assertRaises(SystemExit):
            self.day["dashboard"](["today"],self.book,lambda b:([],[],["offline"]))

class Workflow(Daily):
    def test_review_flags(self):
        review=load("flow")["review"]
        item=review(self.day,self.repo,"demo","task/demo","main")
        self.assertIn("already integrated",item["issues"])
        with self.assertRaises(ValueError):
            review(self.day,self.repo,"demo","other","main")
        (self.repo/"example").write_text("content\n")
        self.git("add","example")
        self.git("commit","-m","addition")
        self.git("update-ref","refs/remotes/origin/task/demo","HEAD")
        item=review(self.day,self.repo,"demo","task/demo","main")
        self.assertEqual(item["issues"],[])
        self.assertEqual(item["subjects"],["addition"])

    def test_create_guard(self):
        from unittest.mock import Mock
        flow=load("flow")
        self.book["remember"]("demo",{})
        create=Mock()
        def probe(row,live):
            return [flow["review"](self.day,self.repo,"demo","task/demo","main")]
        with patch("builtins.print"),self.assertRaises(SystemExit):
            flow["pr"](["demo","--create"],self.book,probe,create)
        create.assert_not_called()

    def test_weekly(self):
        import json
        self.book["remember"]("demo",{})
        def collect(bounds):
            self.assertTrue(166*3600<bounds[1]-bounds[0]<170*3600)
            return [],[],[]
        with patch("builtins.print") as out:
            self.day["dashboard"](["report","--weekly","--json"],self.book,collect,lambda d,s:dict(text="draft"))
        self.assertIn(" through ",json.loads(out.call_args.args[0])["date"])

    def test_no_model(self):
        data=dict(date="today",repositories=[],activity=[dict(id="demo",events=["active"])],warnings=[])
        with patch("subprocess.run",side_effect=OSError):
            self.assertFalse(load("flow")["summarize"](data,"summary")["generated"])
        self.assertTrue(data["warnings"])

    def test_audit(self):
        import json
        audit=load("flow")["audit"]
        self.assertTrue(audit("example",self.repo,"AGENTS.md")["issues"])
        (self.repo/"AGENTS.md").write_text("Verify .zed/tasks.json")
        (self.repo/".zed").mkdir()
        (self.repo/".zed/tasks.json").write_text(json.dumps([dict(label="Verify",command="git diff --check")]))
        self.assertIn("whitespace only",audit("example",self.repo,"AGENTS.md")["issues"])
