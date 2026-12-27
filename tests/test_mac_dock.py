import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"launcher"))
import mac_dock as dock


def tile(name):
    return {'tile-data': {'file-label': name, 'file-data': {'_CFURLString': name}}}


class Dock(unittest.TestCase):
    def test_scoped_pins(self):
        old = tile("Zen")
        old["GUID"] = 42
        with patch.object(dock, "app", side_effect=tile):
            personal = dock.layout(["Example"], [old, tile("Other")])
            work = dock.layout(["Other"], personal)
        self.assertIs(personal[0], old)
        self.assertEqual(dock.pins(personal), [*dock.COMMON, "Example"])
        self.assertEqual(dock.pins(work), [*dock.COMMON, "Other"])

    def test_preview_repeat_and_restore(self):
        original = [tile("Zen"), tile("Other")]
        state = original.copy()
        with tempfile.TemporaryDirectory() as d, patch.object(dock, "app", side_effect=tile), patch.object(dock, "read", side_effect=lambda: state.copy()), patch.object(dock, "write", side_effect=lambda items: state.__setitem__(slice(None), items)) as write, patch("builtins.print"):
            home = Path(d)
            dock.change(["Example"], "preview", home)
            self.assertEqual(list(home.iterdir()), [])
            dock.change(["Example"], "apply", home)
            dock.change(["Example"], "apply", home)
            self.assertEqual(write.call_count, 1)
            self.assertEqual((home/".config/dev-login/original-dock.plist").stat().st_mode & 0o777, 0o600)
            dock.change(["Example"], "restore", home)
            self.assertEqual(state, original)

    def test_rollback(self):
        original = [tile("Zen")]
        with tempfile.TemporaryDirectory() as d, patch.object(dock, "app", side_effect=tile), patch.object(dock, "read", return_value=original), patch.object(dock, "write", side_effect=[RuntimeError(), None]) as write, patch("builtins.print"):
            with self.assertRaises(RuntimeError):
                dock.change(["Example"], "apply", Path(d))
            write.assert_called_with(original)
