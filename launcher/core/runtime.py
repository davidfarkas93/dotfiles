"""Load the local shared modules and compare the installed code across profiles."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import stat
import subprocess as sp

API = 1
ROOT = Path(__file__).resolve().parent
MODULES = ("prepare", "menu", "reliability", "analytics", "skills", "flow", "day", "brief", "desktop", "health", "inspect_repo", "taskbook", "web")


def checked(name):
    path = ROOT/(name+".py")
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise SystemExit("Check ownership and permissions of "+path.name)
    return path


def load(name, **options):
    if name not in MODULES:
        raise ValueError("Unknown shared component")
    if name in ("skills","brief","taskbook"):options["reliability"]=load("reliability")
    if name=="day":options["checkout_probe"]=load("inspect_repo",sensitive=lambda name: True)["inspect_repo"]
    if name in ("menu","day"):options["evidence"]=load("reliability")["receipt"]
    if name=="menu":
        options["book"]=load("taskbook")
    if name=="skills":
        options["stats"]=load("analytics")
        options["session_book"]=load("taskbook")
    return runpy.run_path(str(checked(name)), init_globals=options)


def status():
    digest = hashlib.sha256()
    for module in (*MODULES, "runtime"):
        source = checked(module).read_bytes()
        compile(source, module+".py", "exec")
        digest.update(module.encode()+b"\0"+source+b"\0")
    result = sp.run(["git","--no-optional-locks","status","--porcelain","-uall","--","."],
                    cwd=ROOT, capture_output=True, check=True)
    return dict(api=API, fingerprint=digest.hexdigest()[:16], clean=not result.stdout)


def diagnose(report):
    info = status()
    report.add("Shared dev core", info["clean"], "Review the shared dotfiles checkout",
               "API {} · {}".format(info["api"], info["fingerprint"]))

    report.add("Zen browser", load("web")["installed"](), "Check /Applications/Zen.app")

def main(args):
    p = argparse.ArgumentParser(prog="dev core", description="Check this login's shared code. Compare fingerprints across logins.")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(args)
    info = status()
    if args.json:
        print(json.dumps(info))
    else:
        print("Shared dev core · API",info["api"],"·",info["fingerprint"])
        print("Clean" if info["clean"] else "Review changes under launcher/core")
    if not info["clean"]:
        raise SystemExit(1)
