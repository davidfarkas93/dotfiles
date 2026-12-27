"""Manage only the current Mac login's pinned application tiles."""
import os
from pathlib import Path
import plistlib
import pwd
import subprocess as sp
import sys
import time

DOMAIN = "com.apple.dock"
KEY = "persistent-apps"
COMMON = ("Zen", "Zed", "Ghostty", "System Settings", "Apps")



def read():
    return plistlib.loads(sp.check_output(["/usr/bin/defaults", "export", DOMAIN, "-"]))[KEY]


def app(name):
    folder = "/System/Applications" if name in ("System Settings", "Apps") else "/Applications"
    path = Path(folder) / (name + ".app")
    bundle = plistlib.loads((path / "Contents/Info.plist").read_bytes())["CFBundleIdentifier"]
    return {"tile-type": "file-tile", "tile-data": {
        "file-label": name, "bundle-identifier": bundle, "file-type": 169 if name == "Apps" else 41,
        "file-data": {"_CFURLString": path.as_uri() + "/", "_CFURLStringType": 15}}}


def layout(extras, current):
    by_url = {tile.get("tile-data", {}).get("file-data", {}).get("_CFURLString"): tile for tile in current}
    result = []
    for name in COMMON + tuple(extras):
        tile = app(name)
        result.append(by_url.get(tile["tile-data"]["file-data"]["_CFURLString"], tile))
    return result


def pins(tiles):
    return [t.get("tile-data", {}).get("file-data", {}).get("_CFURLString", t.get("tile-type")) for t in tiles]


def write(tiles):
    args = ["/usr/bin/defaults", "write", DOMAIN, KEY, "-array"]
    sp.run(args + [plistlib.dumps(t).decode() for t in tiles], check=True, stderr=sp.PIPE)
    if pins(read()) != pins(tiles):
        raise RuntimeError("The Dock preference did not match the requested layout.")
    sp.run(["/usr/bin/killall", "-u", pwd.getpwuid(os.getuid()).pw_name, "Dock"], check=True)
    time.sleep(2)
    if pins(read()) != pins(tiles):
        raise RuntimeError("The Dock did not retain the requested layout.")


def change(extras, action, home=None):
    if action not in ("preview", "apply", "restore"):
        raise SystemExit("Use dev dock preview, apply or restore.")
    folder = (home or Path.home()) / ".config/dev-login"
    backup = folder / "original-dock.plist"
    current = read()
    if action == "restore":
        if not backup.is_file():
            raise SystemExit("No original Dock saved for this login.")
        target = plistlib.loads(backup.read_bytes())
    else:
        target = layout(extras, current)
    print(" → ".join(t.get("tile-data", {}).get("file-label", "Spacer") for t in target))
    if action == "preview" or pins(current) == pins(target):
        return
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not backup.exists():
        with backup.open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            plistlib.dump(current, f)
    if read() != current:
        raise SystemExit("Dock changed during setup. Review the pins and retry.")
    try:
        write(target)
    except (OSError, RuntimeError, sp.SubprocessError):
        write(current)
        raise
    print("Original pins saved in", backup)


def main(extras, args):
    if len(args) > 1:
        raise SystemExit("Use dev dock preview, apply or restore.")
    try:
        change(extras, args[0] if args else "preview")
    except (OSError, RuntimeError, sp.SubprocessError, KeyError) as error:
        sys.exit("Dock operation failed. Check installed apps, Dock policy and the saved pins. " + type(error).__name__)
