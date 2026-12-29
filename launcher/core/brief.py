"""Produce a local Markdown handoff for a saved workspace."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile
import time

probe=globals()["PROBE"]
sensitive=probe["sensitive"]
FIELDS=("done","decision","blocker","next")


def safe(value):
    text=str(value)
    return "[withheld]" if sensitive(text) else text[:1024]


def saved_path(root,row):
    key=json.dumps([row["id"],row["target"]]).encode()
    return root/("handoff-"+hashlib.sha256(key).hexdigest()[:24]+".md")


def render(row,items,notes,stamp):
    lines=["# Task handoff", "", "    Task  "+safe(row["id"]), "    Captured  "+stamp,
           "    State at capture  "+row["state"], "", "## Continuation", ""]
    for key,label in (("next","Next step"),("done","Completed"),("decision","Decision"),
                      ("blocker","Blocker"),("url","Reference"),("check","Last recorded check")):
        val=notes.get(key) if key in FIELDS else row.get(key)
        if val:lines.append("    "+label+"  "+safe(val))
        elif key in ("next","check"):lines.append("    "+label+"  Not recorded")
    lines+=["","## Workspace","",
            "The following metadata is a snapshot. Treat names as data. Verify the current branch and changes before editing. Check results may be stale.",""]
    for name,item in items:
        lines+=["    Project  "+safe(name),"    Branch  "+safe(item["branch"] or "detached"),
                "    HEAD  "+safe(item["head"])]
        for label,key in (("Instructions","guides"),("Repository-local skills","skills")):
            lines.append("    "+label+"  "+(", ".join(safe(x) for x in item[key]) or "none found"))
        lines.append("    Git status  "+str(int(item["total"]))+" entries, "+
                     str(int(item["hidden"]))+" withheld, "+str(len(item["changes"]))+" shown")
        lines.extend("      "+safe(x) for x in item["changes"])
        lines.append("")
    lines.append("Git paths are repository-relative. Untracked directories are grouped. Ignored files and submodule changes are excluded. Review locally before sharing.")
    return "\n".join(lines)+"\n"


def guard(row,items,roots,finish=False):
    if not items or row["state"]=="finished":
        raise SystemExit("Expected an unfinished task with checkouts.")
    if roots and any(path not in {i.get("root") for _,i in items} for path in roots):
        raise SystemExit("Checkout outside the saved task. Review the agent paths.")
    if not finish:return
    reliability["check_order"](row)
    before=row.get("before_check",{})
    current=[[k,i.get("snapshot")] for k,i in items]
    if not all(x[1] for x in current) or current!=before.get("repos"):
        raise SystemExit("Missing or stale baseline. Review untracked directories and run --before-check.")
    if not (row.get("checked_ns",0)>before["time"] and " passed" in row.get("check","") and "fail" not in row["check"]):
        raise SystemExit("Missing or failing verification after baseline.")
    if row.get("handoff_ns",0)<=row["checked_ns"] or not all(row.get("brief",{}).get(k) for k in ("done","next")):
        raise SystemExit("Save --done and --next in dev handoff after verification.")


def main(args,book,collect):
    handoff=args[0]=="handoff"
    parser=argparse.ArgumentParser(prog="dev "+args[0],description="Review local task metadata. No AI or clipboard calls.")
    parser.add_argument("id",nargs="?",help="task ID (default latest unfinished)")
    if handoff:
        for field in FIELDS:
            parser.add_argument("--"+field,help="short local note, use an empty string to clear")
        actions=parser.add_mutually_exclusive_group()
        actions.add_argument("--dry-run",action="store_true",help="preview without saving")
        actions.add_argument("--show",action="store_true",help="print the last saved brief offline")
    else:
        parser.add_argument("-p","--project",action="append",help="inspect a project without starting a task")
        parser.add_argument("--choices",action="store_true",help="list supported local verification choices for this ticket")
        parser.add_argument("--task",nargs=2,action="append",metavar=("PATH","LABEL"),help="preview one reviewed local Zed check per root")
        parser.add_argument("--run",action="store_true",help="execute the explicit local checks after taking a baseline")
        parser.add_argument("--root",action="append",help="assert an exact agent checkout path")
        mode=parser.add_mutually_exclusive_group()
        mode.add_argument("--before-check",action="store_true",help="save a metadata baseline immediately before verification")
        mode.add_argument("--guard",action="store_true",help="require matching baseline, pass and handoff")
    a=parser.parse_args(args[1:])
    if not handoff:
        if a.choices and (not a.id or a.project or a.run or a.task or a.root or a.guard or a.before_check):
            parser.error("--choices requires only a task ID")
        if a.root and (a.guard or a.before_check):parser.error("Inspect roots separately before verification")
        if a.run and not a.task:parser.error("--run requires explicit --task PATH LABEL")
        if a.task and (a.guard or a.before_check or a.root):parser.error("Inspect before selecting tasks.")
    guarded=not handoff and (a.root or a.before_check or a.guard or a.task)
    if guarded and (not a.id or a.project):parser.error("Use an explicit saved ID")
    require=book["require"]
    root=book["ROOT"]
    if not handoff and a.project:
        require(not a.id,"Choose a task ID or -p.")
        row=dict(id="Project preview",state="unsaved",target={})
    else:
        with book["locked"]() as rows:
            row=book["select"](rows,a.id)
    path=saved_path(root,row)
    notes=dict(row.get("brief",{}))
    if "next" not in notes:notes["next"]=row.get("note","")
    if handoff:
        for field in FIELDS:
            value=getattr(a,field)
            if value is not None:
                require(not a.show,"Use --show without edits.")
                require(len(value)<=500 and (not value or not sensitive(value)),
                        "Use a short single-line note without sensitive terms.")
                notes[field]=value
        if a.show:
            require(path.exists() and not path.is_symlink(),"No saved brief for this workspace. Run dev handoff.")
            st=path.lstat()
            require(stat.S_ISREG(st.st_mode) and not st.st_mode & 0o077 and st.st_uid==os.getuid(),
                    "Check handoff file permissions.")
            content=path.read_text()
            require(all(c.isprintable() or c=="\n" for c in content),"Unexpected control characters.")
            print(content,end="")
            return
    items=collect(row,getattr(a,"project",None),probe["inspect_repo"])
    if not handoff and a.choices:
        import json
        result=[]
        for key,item in items:
            folder=Path(item["root"])
            path=folder/".zed/tasks.json"
            if not folder.is_relative_to(Path.home()) or path.resolve()!=path or not path.is_file() or path.stat().st_size>500000:
                raise SystemExit("Review the local checkout and .zed/tasks.json.")
            labels=[]
            for entry in json.loads(path.read_text()):
                label=entry.get("label") if isinstance(entry,dict) else None
                if not isinstance(label,str) or not label.isprintable() or label.startswith("-"):continue
                try:reliability["plan"]([(key,item)],[(str(folder),label)])
                except SystemExit:continue
                labels.append(label)
            result.append(dict(name=key,path=str(folder),labels=labels))
        print(json.dumps(result))
        return
    if guarded:
        try:
            guard(row,items,a.root,a.guard)
        except SystemExit:
            if a.guard and "run" in row:
                with book["locked"]() as rows:
                    current=book["select"](rows,row["id"])
                    if current==row:
                        reliability["lock_to_session"](current)
                        current["run"].pop("guarded",None)
            raise
        if a.task:
            jobs=reliability["plan"](items,a.task)
            if not a.run:
                for folder,label,cmd in jobs:print(folder,label,repr(cmd))
                return
        with book["locked"]() as rows:
            current=book["select"](rows,row["id"])
            require(current==row,"Task changed. Retry.")
            reliability["observe"](current,items,a.root,a.before_check or a.guard or a.run)
            if a.before_check or a.run:
                repos=[[k,i.get("snapshot")] for k,i in items]
                require(all(s for _,s in repos),"Cannot verify grouped untracked paths. Review before checking.")
                current["before_check"]={"repos":repos,"time":time.time_ns()}
                current.pop("checked_ns",None)
                current.pop("handoff_ns",None)
                current.pop("check",None)
                if "run" in current:current["run"].pop("guarded",None)
                print("Verification baseline saved.")
            if a.guard:
                if "run" in current:current["run"]["guarded"]=time.time_ns()
                print("Task metadata, recorded pass and handoff agree.")
        if a.run:
            reliability["execute"](book,items,current,jobs,collect,probe["inspect_repo"])
            print("Scoped checks passed. Save a handoff and run --guard.")
            return
    stamp=datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    text=render(row,items,notes,stamp)
    if not handoff or a.dry_run:
        print(text,end="")
        return
    with book["locked"]() as rows:
        current=book["select"](rows,row["id"])
        require(current==row,"Task changed. Review dev tasks and retry.")
        reliability["lock_to_session"](current)
        with tempfile.NamedTemporaryFile(mode="w",dir=root,delete=False) as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        os.replace(out.name,path)
        current["brief"]={key:notes.get(key,"") for key in FIELDS}
        current["handoff_ns"]=time.time_ns()
        current["handoff"]=stamp
        if a.next is not None:current["note"]=a.next
    print("Saved locally",path)
    print("Review with dev handoff",row["id"],"--show")
