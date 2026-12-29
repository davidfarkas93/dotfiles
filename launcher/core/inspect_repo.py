"""Read bounded repository metadata without reading file contents."""
import json
import os
from pathlib import Path
import re
import subprocess as sp


def inspect_repo(folder):
    sensitive=globals()["sensitive"]
    folder=Path(folder).resolve()
    def git(*args):
        return sp.run(["git","--no-optional-locks","-c","core.fsmonitor=false",*args],
                      env=dict(os.environ,GIT_NO_LAZY_FETCH="1",GIT_TERMINAL_PROMPT="0"),
                      cwd=folder,capture_output=True,check=True,timeout=25).stdout.decode("utf8","replace")
    top=Path(git("rev-parse","--show-toplevel").rstrip("\n"))
    if top!=folder and top not in folder.parents:raise ValueError("Invalid Git root")
    branch=git("branch","--show-current").strip()
    head=git("rev-parse","--short=12","HEAD").strip()
    changes=git("status","--porcelain=v1","-z","--no-renames","--untracked-files=normal",
                "--ignore-submodules=all","--",".").split("\0")
    # Record metadata only. Never read or transmit the contents of edited files.
    import hashlib
    digest=hashlib.sha256()
    digest.update(git("rev-parse","HEAD").encode())
    digest.update(branch.encode())
    complete=True
    metadata=changes
    if len(changes)>3001:complete=False
    if any(entry.endswith("/") for entry in changes):
        # Keep user-facing paths grouped, but detect edits within new directories.
        metadata=git("status","--porcelain=v1","-z","--no-renames","--untracked-files=all",
                     "--ignore-submodules=all","--",".").split("\0")
        if len(metadata)>3001:complete=False
    for entry in metadata[:3001]:
        if not entry:continue
        rel=entry[3:]
        digest.update(entry.encode()+b"\0")
        if rel.endswith("/") or "\ufffd" in rel:
            complete=False
            continue
        try:
            st=(top/rel).lstat()
            digest.update(str((st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)).encode())
        except FileNotFoundError:
            digest.update(b"deleted")
        except OSError:
            complete=False
    visible=[]
    hidden=0
    guides=set()
    def guide_paths(p):
        while p==top or top in p.parents:
            for name in ("AGENTS.md","CLAUDE.md"):
                f=p/name
                if f.is_file() and f.resolve()==f:guides.add(str(f.relative_to(top)))
            p=p.parent
    guide_paths(folder)
    for item in changes:
        if not item:continue
        name=item[3:]
        if sensitive(name) or "\ufffd" in name:
            hidden+=1
        elif len(visible)<40:
            visible.append(item[:2]+" "+name)
            guide_paths((top/name).parent)
    skills=[]
    for base in (top/".agents/skills",top/".claude/skills",top/".codex/skills"):
        if base.resolve()!=base:continue
        for f in sorted(base.glob("*/SKILL.md")):
            if f.is_file() and f.resolve()==f and not sensitive(f.parent.name):
                skills.append(str(f.relative_to(top)))
    if git("rev-parse","--short=12","HEAD").strip()!=head or git("branch","--show-current").strip()!=branch:
        raise SystemExit("Checkout changed during collection. Retry.")
    return dict(root=str(folder),snapshot=digest.hexdigest() if complete else None,branch=branch,head=head,changes=visible,total=len(changes)-1,hidden=hidden,
                guides=sorted(guides)[:25],skills=skills[:25])


if __name__=="__main__":
    print(json.dumps(inspect_repo(Path.cwd())))
