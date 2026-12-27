"""Synthetic local projects only. No SSH, app launches or account access."""
import json
import os
from pathlib import Path
import runpy
import subprocess as sp
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch, Mock

root = Path(__file__).resolve().parents[1]
dev = runpy.run_path(str(root/"launcher/dev"))
env = dev["main"].__globals__


class TestLauncher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.base = self.home/"Projects"
        self.path = self.base/"group/demo"
        self.path.mkdir(parents=True)
        sp.run(["git", "init", "-q", self.path], check=True)
        self.user = SimpleNamespace(pw_dir=str(self.home), pw_name="fixture")
        self.profile = self.home/"profile.json"
        self.config = dict(login="fixture", workspace="Projects", mode="local",
                           label="Example", dock=[], claude=True)
        self.profile.write_text(json.dumps(self.config))
        self.profile.chmod(0o600)

    def test_identity_and_permissions(self):
        load = dev["load_profile"]
        self.assertEqual(load(self.profile, self.home, self.user)[0], self.config)
        with self.assertRaises(SystemExit):
            load(self.profile, self.base, self.user)
        self.user.pw_name = "wrong"
        with self.assertRaises(SystemExit):
            load(self.profile, self.home, self.user)
        self.profile.chmod(0o666)
        with self.assertRaises(SystemExit):
            dev["trusted"](self.profile, self.home)

    def test_paths_and_linked_checkout(self):
        (self.base/"outside").symlink_to(self.home)
        other = self.base/"linked"
        other.mkdir()
        (other/".git").write_text("gitdir: ../group/demo/.git")
        self.assertEqual(sorted(dev["projects"](self.base)), ["group/demo", "linked"])
        self.assertEqual(dev["resolve"](self.base, "group/demo"), self.path)
        for name in ("/", "..", "outside/Projects/group/demo", "missing"):
            with self.assertRaises(SystemExit):
                dev["resolve"](self.base, name)

    def test_picker(self):
        ui = dev["Interface"]("Example")
        with patch("sys.stdin.isatty", return_value=True), patch("shutil.which", return_value="/bin/fzf"), patch("subprocess.run") as run:
            run.return_value = sp.CompletedProcess([], 0, "demo\nother\n")
            self.assertEqual(ui.choose(["demo", "other"]), "demo")
            run.return_value = sp.CompletedProcess([], 130)
            self.assertEqual(ui.choose(["demo"]), "")

    def test_open_editor_agent_and_terminal(self):
        with patch.dict(env, HOME=self.home), patch("os.chdir") as cd, patch("os.execv") as start, patch("builtins.print"):
            ui = Mock()
            dev["local"](self.config, ui, ["open", "group/demo"])
            cd.assert_called_once_with(self.path)
            ui.editor.assert_called_once_with(self.path)
            start.assert_called_with("/bin/zsh", ["zsh", "-l"])
            dev["local"](self.config, ui, ["-t", "group/demo"])
            dev["local"](self.config, ui, ["claude", "group/demo"])
            self.assertEqual(start.call_args.args[0], str(self.home/".local/bin/claude"))
            ui.editor.assert_called_once()

    def test_local_does_not_load_plugin(self):
        with patch.dict(env, HOME=self.home, PROFILE=self.profile), patch("pwd.getpwuid", return_value=self.user), patch("sys.argv", ["dev", "list"]), patch("runpy.run_path") as load, patch("builtins.print") as out:
            dev["main"]()
            load.assert_not_called()
            out.assert_called_once_with("group/demo")

    def test_private_entry(self):
        self.profile.write_text(json.dumps(dict(self.config, mode="plugin")))
        (self.home/"dev").write_text('def main(ui): return ui.label\n')
        (self.home/"dev").chmod(0o600)
        with patch.dict(env, HOME=self.home, PROFILE=self.profile), patch("pwd.getpwuid", return_value=self.user), patch("sys.argv", ["dev", "status"]):
            self.assertEqual(dev["main"](), "Example")

    def test_install_local_and_repeat(self):
        cmd = str(root/"launcher/install-local")
        with patch("pathlib.Path.home", return_value=self.home), patch("pwd.getpwuid", return_value=self.user), patch("sys.argv", [cmd, str(self.base)]), patch("builtins.print"):
            for _ in range(2):
                runpy.run_path(cmd)
        self.assertEqual((self.home/".local/bin/dev").resolve(), root/"launcher/dev")
        self.assertEqual((self.home/".config/dev-login/profile.json").stat().st_mode & 0o777, 0o600)
