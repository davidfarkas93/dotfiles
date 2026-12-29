"""Local Git recovery drills and structured health reporting."""
import json
import os
import subprocess as sp


def command(*args, cwd=None, timeout=90, env=None):
    return sp.run(args, cwd=cwd, timeout=timeout, env=env, check=True,
                  text=True, capture_output=True).stdout.strip()


def git(repo, *args):
    return command("git", "--no-optional-locks", *args, cwd=repo)


def restore_repo(repo, dest):
    head = git(repo, "rev-parse", "HEAD")
    command("git", "-c", "core.hooksPath=/dev/null", "clone", "--no-local",
            "--quiet", "--no-recurse-submodules", str(repo), str(dest))
    git(dest, "fsck", "--full", "--no-progress")
    if git(dest, "rev-parse", "HEAD") != head or git(dest, "status", "--porcelain"):
        raise ValueError("Restored checkout mismatch")
    return head[:8]


class Report:
    def __init__(self):
        self.rows = []

    def add(self, name, ok, hint="", detail=""):
        self.rows.append(dict(name=name, status="ok" if ok else "check",
                              action="" if ok else hint, detail=detail))

    def note(self, name, detail):
        self.rows.append(dict(name=name, status="info", detail=detail, action=""))

    def probe(self, name, fn, hint):
        try:
            self.add(name, True, detail=fn() or "")
        except (OSError, ValueError, KeyError, TypeError, sp.SubprocessError, SystemExit):
            self.add(name, False, hint)

    def finish(self, machine, strict=True):
        failed = sum(r["status"]=="check" for r in self.rows)
        if machine:
            print(json.dumps({"findings":failed,"checks":self.rows},ensure_ascii=False))
        else:
            groups={}
            for r in self.rows:
                if r["status"]=="check" and r["action"]:
                    groups.setdefault(r["action"],[]).append(r)
            shown=set()
            for r in self.rows:
                group=groups.get(r["action"],[])
                if len(group)>2:
                    if r["action"] in shown:continue
                    shown.add(r["action"])
                    print("CHECK ",len(group),"findings ·",r["action"],"· use --json for detail")
                    continue
                print(r["status"].upper().ljust(6), r["name"], r["detail"],
                      ("→ "+r["action"]) if r["action"] else "")
        if failed and strict:
            raise SystemExit(1)


def inventory(report, repo, label, action):
    dirty = git(repo, "status", "--porcelain=v1", "--no-renames", "-z", "-uall")
    count = len([v for v in dirty.split("\0") if v])
    report.add(label+" working tree", not count, action,
               f"{count} pending paths, HEAD "+git(repo,"rev-parse","--short","HEAD"))
