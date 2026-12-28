"""Offline launch and task-link fixtures."""
import contextlib
import io
from pathlib import Path
import runpy
import tempfile
import unittest
from urllib.parse import urlunsplit
from unittest.mock import patch

load=runpy.run_path(str(Path(__file__).resolve().parents[1]/"launcher/core/runtime.py"))["load"]
web=load("web")


class Zen(unittest.TestCase):
    def setUp(self):
        stack=contextlib.ExitStack()
        self.addCleanup(stack.close)
        home=Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.book=load("taskbook",TASK_ROOT=home/"state")
        self.book["remember"]("example",{"branch":"main"},url="https://example.org/a")
        self.calls=stack.enter_context(patch("subprocess.run"))
        stack.enter_context(patch.dict(web["launch"].__globals__,installed=lambda:True))
        self.output=stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

    def call(self,*args):
        return web["command"](list(args),self.book,lambda *_:[("repo","https://example.org/a")],lambda _:False)

    def test_validate(self):
        for url in ["file:///tmp/x","javascript:alert(1)",urlunsplit(("https","u@host","","","")),"https://x.org/?v=1",
                    "https://x.org/#path","https://x.org/%0a","http://localhost:3000","--args",
                    "https://a.org/path\\example","https://a.org:invalid"]:
            with self.assertRaises(SystemExit):web["validate"](url)
        self.calls.assert_not_called()

    def test_task_edits(self):
        self.call("--add","https://example.org/b","--dry-run")
        self.call("--list")
        self.assertNotIn("example.org/b",self.output.getvalue())
        self.call("--add","https://example.org/b","--add","https://example.org/b")
        self.call("--list")
        self.calls.assert_not_called()
        self.call()
        self.calls.assert_called_once()
        self.assertEqual(self.calls.call_args.args[0],["/usr/bin/open","-g","-a","/Applications/Zen.app",
                                                      "https://example.org/a","https://example.org/b"])
        self.call("--remove","https://example.org/a")
        self.call("--only","links")
        self.assertEqual(self.calls.call_args.args[0][4:],["https://example.org/b"])

    def test_preview(self):
        self.assertEqual(list(web["plan"]({},[],5400)),["http://localhost:5400/"])
        with self.assertRaises(SystemExit):web["plan"]({},[],0)
        self.call("-p","one","--dry-run")
        self.calls.assert_not_called()

    def test_missing_app(self):
        with patch.dict(web["launch"].__globals__,installed=lambda:False):
            with self.assertRaises(SystemExit):self.call()
            web["optional"]({},[("repo","https://example.org")])
        self.calls.assert_not_called()
