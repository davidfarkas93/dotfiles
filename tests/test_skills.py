import contextlib
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

load=runpy.run_path(str(Path(__file__).resolve().parents[1]/"launcher/core/runtime.py"))["load"]
skills=load("skills")
brief=load("brief",PROBE={"sensitive":lambda x:False})


class Skills(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve()
        self.cfg=dict(locations=["installed","other"],always=["base"],verbs=["fix"],
                      aliases={"short":"sample"},rules=[dict(projects=["sample"],required=["ui"]),
                      dict(terms=["unit test"],recommend=["testing"])],cases=[])
        for name in ("base","ui","testing"):
            f=self.home/"installed"/name/"SKILL.md"
            f.parent.mkdir(parents=True)
            f.write_text("---\nname: "+name+"\ndescription: example specialist workflow\n---\n")
        (self.home/"skill-routes.json").write_text(json.dumps(self.cfg))

    def inventory(self):
        return skills["inventory"](self.cfg,self.home,self.home)

    def test_prompt_and_followup(self):
        rows=self.inventory()
        def hint(text):
            return skills["hook"](self.cfg,rows,dict(hook_event_name="UserPromptSubmit",prompt=text,session_id="demo"))
        self.assertIn("ui",str(hint("Make the header smaller in short")))
        self.assertFalse(hint("Why did we fix short?"))
        self.assertFalse(hint("Do not change code, fix proposal only"))
        book=load("taskbook",TASK_ROOT=self.home/"tasks")
        with patch.dict(skills["hook"].__globals__,session_book=book):
            self.assertFalse(hint("yep, go with that"))
            for k in ("one","two"):
                book["remember"](k,{})
                with book["locked"]() as items:
                    for item in items:item["state"]="active"  # ambiguous imported store
                    row=book["select"](items,k)
                    with patch.dict("os.environ",{"CLAUDE_CODE_SESSION_ID":"demo"}):
                        load("reliability")["begin"](row)
                self.assertEqual(bool(hint("yep, go with that")),k=="one")

    def test_route(self):
        plan=skills["route"](self.cfg,self.inventory(),["short","sample"],"unit test")
        self.assertEqual(plan["required"],["base","ui"])
        self.assertEqual(plan["recommended"],["testing"])
        self.assertFalse(plan["blocked"])
        self.assertTrue(all(skills["evaluate"](self.cfg,self.inventory()).values()))

    def test_duplicate_and_broken(self):
        (self.home/"other").mkdir()
        (self.home/"other/ui").symlink_to(self.home/"installed/ui")
        (self.home/"other/broken").symlink_to(self.home/"missing")
        rows=self.inventory()
        self.assertEqual(sum(bool(x["errors"]) for x in rows),3)
        self.assertTrue(skills["route"](self.cfg,rows,["sample"])["blocked"])

    def test_prompt_privacy(self):
        hook=skills["hook"](self.cfg,self.inventory(),dict(hook_event_name="UserPromptSubmit",prompt="fix short redacted-value"))
        self.assertNotIn("redacted-value",str(hook))
        self.assertIn("ui",str(hook))
        self.assertEqual(skills["hook"](self.cfg,[],dict(hook_event_name="Stop")),{})

    def test_agent_and_context(self):
        for args,text in [(["start","--agent"],'{"target":{"project":"short"}}'),
                          (["context"],"## Workspace\n    Project  short\n")]:
            with patch.object(Path,"home",return_value=self.home),contextlib.redirect_stdout(io.StringIO()) as buf:
                skills["dispatch"](args,self.home,lambda:print(text))
            if args[0]=="start":
                self.assertIn("ui",json.loads(buf.getvalue())["skill_plan"]["required"])
            else:self.assertIn("base, ui",buf.getvalue())

    def test_guard(self):
        items=[("a",dict(snapshot="S",root="/a")),("b",dict(snapshot="T",root="/b"))]
        row=dict(state="active",before_check=dict(time=1,repos=[["a","S"],["b","T"]]),
                 checked_ns=2,check="test passed",handoff_ns=3,brief=dict(done="done",next="next"))
        brief["guard"](row,items,["/a","/b"],True)
        with self.assertRaises(SystemExit):brief["guard"](row,items,["/elsewhere"])
        for invalid in [dict(check="failed"),dict(checked_ns=0),dict(handoff_ns=0),dict(brief={}),dict(state="finished")]:
            with self.assertRaises(SystemExit):brief["guard"](dict(row,**invalid),items,[],True)
        items[1][1]["snapshot"]="edited"
        with self.assertRaises(SystemExit):brief["guard"](row,items,[],True)

    def test_real_task_lifecycle(self):
        import subprocess
        path=self.home/"repo"
        path.mkdir()
        def git(*args):
            subprocess.run(["git","-c","user.name=Fixture","-c","user.email=test@example.invalid",
                            "-c","commit.gpgsign=false","-c","core.hooksPath=/dev/null",*args],
                           cwd=path,check=True,capture_output=True)
        git("init")
        (path/"sample").write_text("one")
        git("add","sample")
        git("commit","-m","fixture")
        book=load("taskbook",TASK_ROOT=self.home/"tasks")
        book["remember"]("test/task",{"branch":"main"})
        probe=load("inspect_repo",sensitive=lambda x:False)
        handler=load("brief",PROBE=probe)
        def run(action,*args):
            with contextlib.redirect_stdout(io.StringIO()):
                handler["main"]([action,"test/task",*args],book,
                                lambda row,req,inspect:[("sample",inspect(path))])
        run("context","--root",str(path))
        (path/"sample").write_text("two")
        run("context","--before-check")
        book["checked"]("test/task","checks passed")
        with self.assertRaises(SystemExit):run("context","--guard")
        run("handoff","--done","verified","--next","review")
        run("context","--guard")
        (path/"sample").write_text("three")
        with self.assertRaises(SystemExit):run("context","--guard")

    def test_install_preserves_settings(self):
        target=self.home/".claude/settings.json"
        target.parent.mkdir()
        target.write_text('{"custom":true,"hooks":{"Stop":[]}}')
        with patch.object(Path,"home",return_value=self.home):
            cfg=dict(hooks=".claude/settings.json")
            self.assertFalse(skills["hook_config"](cfg)["configured"])
            self.assertEqual(len(skills["hook_config"](cfg,True)["added"]),3)
            self.assertFalse(skills["hook_config"](cfg,True)["added"])
        self.assertIn("Stop",json.loads(target.read_text())["hooks"])
        self.assertTrue(json.loads(target.read_text())["custom"])
