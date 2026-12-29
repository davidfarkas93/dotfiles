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

    def test_finish_defaults_to_preview_for_plugins(self):
        self.profile.write_text(json.dumps(dict(self.config,mode="plugin")))
        (self.home/"dev").write_text("import sys\ndef main(ui):return sys.argv[1:]\n")
        (self.home/"dev").chmod(0o600)
        for flag in ([],["--dry-run"],["--archive-merged"]):
            with patch.dict(env,HOME=self.home,PROFILE=self.profile),patch("pwd.getpwuid",return_value=self.user),patch("sys.argv",["dev","finish","demo",*flag]):
                self.assertEqual(dev["main"](),["finish","demo",*(flag or ["--dry-run"])])

    def test_install_local_and_repeat(self):
        cmd = str(root/"launcher/install-local")
        with patch("pathlib.Path.home", return_value=self.home), patch("pwd.getpwuid", return_value=self.user), patch("sys.argv", [cmd, str(self.base)]), patch("builtins.print"):
            for _ in range(2):
                runpy.run_path(cmd)
        self.assertEqual((self.home/".local/bin/dev").resolve(), root/"launcher/dev")
        self.assertEqual((self.home/".config/dev-login/profile.json").stat().st_mode & 0o777, 0o600)


class TestAccountSwitch(unittest.TestCase):
    def setUp(self):
        self.tool = runpy.run_path(str(root/"dot_local/bin/executable_dev-switch"))
        self.env = self.tool["apply"].__globals__
        self.pair = [dict(serial="s1", main=True, external=True, degrees=0, res="1920x1080",
                          origin="(0,0)", hz="60", depth="8", scaling="off"),
                     dict(serial="s2", main=False, external=True, degrees=0, res="1920x1080",
                          origin="(1920,-577)", hz="60", depth="8", scaling="off")]
        self.cfg = self.tool["layout"](self.pair, 270)

    def test_refuse_ambiguous_or_reversed(self):
        primary, other = self.pair
        for changes in (dict(serial="s1"), dict(serial="s0"), dict(external=False), dict(main=True)):
            with self.assertRaises(RuntimeError):
                self.tool["layout"]([primary, dict(other, **changes)], 270)
        self.assertFalse(self.tool["matches"](self.pair[::-1], self.cfg))

    def test_layout_and_readback(self):
        target = self.tool["mode"](self.cfg, 270)
        self.assertEqual(target["res"], "1080x1920")
        self.assertEqual(target["origin"], "(1920,-577)")
        portrait = [self.pair[0], target]
        back = self.tool["layout"](portrait, 270)
        self.assertEqual(self.tool["mode"](back, 0), self.pair[1])
        for before, after, angle in ((self.pair, portrait, 270), (portrait, self.pair, 0)):
            runner = Mock()
            with patch.dict(self.env, ready=lambda:True, closed=lambda:True,
                            run=runner, screens=Mock(side_effect=[before, after])), patch("time.sleep"):
                self.tool["apply"](self.cfg, angle)
                self.assertIn("id:s2 ", runner.call_args.args[1])
                self.assertIn("degree:"+str(angle), runner.call_args.args[1])

    def test_skip_open_and_fail_closed(self):
        runner = Mock()
        with patch.dict(self.env, ready=lambda:True, closed=lambda:False, run=runner):
            self.tool["apply"](self.cfg, 0)
            runner.assert_not_called()
        with patch.dict(self.env, ready=lambda:True, closed=lambda:True, run=runner,
                        screens=lambda:self.pair), patch("time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "verification failed"):
                self.tool["apply"](self.cfg, 270)
        with patch.dict(self.env, ready=lambda:False, run=runner):
            with self.assertRaisesRegex(RuntimeError, "active"):
                self.tool["apply"](self.cfg, 0)

    def test_failed_preparation_cannot_select_user(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp)/"layout.json"
            cfg.write_text(json.dumps(dict(self.cfg, peer=1234)))
            runner = Mock()
            with patch.dict(self.env, STATE=Path(tmp), CONFIG=cfg, ready=lambda:True,
                            closed=lambda:True, run=runner, screens=lambda:self.pair[::-1]):
                with self.assertRaises(RuntimeError):
                    self.tool["main"]([])
            runner.assert_not_called()
