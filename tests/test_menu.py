import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess as sp
import tempfile
import time
import unittest
from unittest.mock import patch,Mock
load=runpy.run_path(str(Path(__file__).resolve().parents[1]/"launcher/core/runtime.py"))["load"]


class Picker(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.book=load("taskbook",TASK_ROOT=self.base/"tasks")
        self.menu=load("menu")
        self.env=self.menu["main"].__globals__
        self.env["book"]=self.book

    def test_lifecycle_and_context(self):
        plan=self.menu["plans"]
        self.assertEqual(plan("sample/one"),["sample/one"])
        self.assertEqual(self.menu["lifecycle"](True,False)[0]["phase"],"planned")
        root=self.base/"work"
        (root/"app/.git").mkdir(parents=True)
        self.book["remember"]("sample/one",{"roots":{"app":"branch"}})
        self.assertFalse(plan())
        rows=self.menu["dashboard"]()
        with patch("pathlib.Path.cwd",return_value=root/"app"):
            self.assertEqual(self.menu["preferred"](rows,dict(workspace=root)),"sample/one")
            self.book["remember"]("another",{"roots":{"app":"b"}})
            self.assertIsNone(self.menu["preferred"](self.menu["dashboard"](),dict(workspace=root)))
        row=rows[0]
        self.assertEqual(self.menu["phase"](row),"active")
        row["review"]=dict(verification="current",repositories=[dict(changes=1,remaining=1)])
        self.assertEqual(self.menu["phase"](row),"verified")
        row["review"]["repositories"][0]["changes"]=0
        self.assertEqual(self.menu["phase"](row),"ready for review")
        row["review"]["repositories"][0]["remaining"]=0
        self.assertEqual(self.menu["phase"](row),"merged")
        row["state"]="finished"
        self.assertEqual(self.menu["phase"](row),"archived")
        self.assertTrue(self.menu["cleanup"](row))
        cache=self.menu["project_cache"]
        self.assertEqual(cache(dict(projects=lambda:["ok","--bad","ok"]),True),["ok"])
        self.assertEqual(cache({}),["ok"])

    def test_priorities_and_anonymous_summary(self):
        row={"id":"example","state":"active","status":"missing baseline","attention":["blocked"],"review":{"ready":True}}
        self.assertEqual(self.menu["next_step"](row),"resolve blocker")
        self.assertNotIn("example",str(self.menu["metrics"]([row])))
        with patch("subprocess.run", side_effect=sp.TimeoutExpired("demo",1)),contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit):self.menu["diagnostics"](True,True)
        self.assertEqual(json.loads(out.getvalue())["probes"]["doctor"]["state"],"unknown")

    def test_local_does_not_contact_services(self):
        self.book["remember"]("test/ticket",{},note="next")
        self.book["remember"]("test/done",{},state="finished")
        out=io.StringIO()
        with patch("subprocess.run",side_effect=AssertionError),contextlib.redirect_stdout(out):
            self.menu["main"](["--json"],{})
        rows=json.loads(out.getvalue())
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["next"],"next")
        self.assertNotIn("target",rows[0])

    def test_search_projects_and_recover_timeout(self):
        profile=dict(multi=False,projects=lambda:["one","one","--bad","two"])
        self.assertEqual([v for _,v in self.menu["home"]([],profile) if v[0]=="project"],
                         [("project","one"),("project","two")])
        profile["quick_projects"]=Mock(side_effect=sp.TimeoutExpired("list",2))
        self.assertIn(("open",None),[v for _,v in self.menu["home"]([],profile)])

    def test_age_and_partial_results(self):
        self.book["remember"]("test/sample",{})
        with patch("subprocess.run",side_effect=sp.TimeoutExpired("dev",2)),patch("time.time_ns",return_value=time.time_ns()+8*86400*10**9):
            row=self.menu["dashboard"](True)[0]
        self.assertEqual(row["attention"],["task 8d old"])
        self.assertFalse(row["review"]["ready"])

    def test_cancel_and_multiselect(self):
        options=[("one","one"),("two","two")]
        with patch("shutil.which",return_value=None),patch("builtins.input",side_effect=["2 1","0",""]):
            self.assertEqual(self.menu["choose"]("demo",options,multi=True),["two","one"])
            self.assertEqual(self.menu["choose"]("demo",options),[])
            self.assertEqual(self.menu["choose"]("demo",options),[])
        with patch("shutil.which",return_value="fzf"),patch("subprocess.run",return_value=sp.CompletedProcess([],0,"1\tfake\n")):
            self.assertEqual(self.menu["choose"]("demo",options),[])

    def test_preview_fails_closed(self):
        result=dict(id="demo",ready=False,verification="stale",repositories=[],flags=[])
        launch=Mock()
        with patch.dict(self.env,review=lambda k:result,run=launch),patch("builtins.input",return_value="n"):
            self.menu["finish"]("demo")
            result["ready"]=True
            self.menu["finish"]("demo")
            launch.assert_not_called()
            with patch("builtins.input",return_value="y"):
                self.menu["finish"]("demo")
        launch.assert_called_once_with(["finish","demo","--archive-merged"])

    def test_integration_and_stale(self):
        day=load("day")
        path=self.base/"repo"
        path.mkdir()
        def git(*args):
            return sp.run(["git","-c","user.name=Demo","-c","user.email=test"+chr(64)+"example.invalid",
                           "-c","commit.gpgsign=false","-c","core.hooksPath=/dev/null",*args],
                          cwd=path,capture_output=True,check=True,text=True).stdout.strip()
        def commit(file,data):
            (path/file).write_text(data)
            git("add",file)
            git("commit","-m","change "+data)
        git("init","-b","main")
        commit("base","initial")
        git("checkout","-b","task/demo")
        commit("source","one")
        commit("source","two")
        git("checkout","main")
        git("merge","--squash","task/demo")
        git("commit","-m","combined")
        git("update-ref","refs/remotes/origin/main","HEAD")
        git("checkout","task/demo")
        self.book["remember"]("demo",{})
        probe=lambda row:day["local_probe"]([("sample",path,"task/demo")])
        snap=probe(None)[0][0]["snapshot"]
        with self.book["locked"]() as rows:rows[0]["before_check"]=dict(time=1,repos=[["sample",snap]])
        self.book["checked"]("demo","checks passed")
        def preview():
            with contextlib.redirect_stdout(io.StringIO()) as out:
                day["finish"](["demo","--dry-run","--json"],self.book,probe)
            return json.loads(out.getvalue())
        result=preview()
        self.assertIn("possible squash",result["repositories"][0]["integration"])
        self.assertFalse(result["ready"])
        self.assertEqual(result["verification"],"current")
        git("update-ref","refs/remotes/origin/main","HEAD")
        self.assertTrue(preview()["ready"])
        with self.book["locked"]() as rows:rows[0]["brief"]={"blocker":"pending review"}
        self.assertFalse(preview()["ready"])
        with self.book["locked"]() as rows:rows[0]["brief"]={}
        with self.book["locked"]() as rows:rows[0]["run"]=dict(started=2,inspected=3,agent="codex")
        self.assertEqual(preview()["verification"],"missing_baseline")
        self.assertFalse(preview()["ready"])
        with self.book["locked"]() as rows:del rows[0]["run"]
        commit("new","later")
        git("update-ref","refs/remotes/origin/main","HEAD")
        self.assertEqual(preview()["verification"],"stale")
        self.assertFalse(preview()["ready"])
