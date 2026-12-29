"""Per-login task bookmarks. Task state stays inside the current home."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from urllib.parse import urlsplit

ROOT = globals().get("TASK_ROOT",Path.home()/".local/state/dev-tasks")


def require(ok, message):
    if not ok:
        raise SystemExit(message)


@contextlib.contextmanager
def locked():
    require(ROOT.resolve()==ROOT, "Check task directory symlinks.")
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=ROOT.stat()
    require(st.st_uid==os.getuid() and not st.st_mode & 0o077, "Expected private task directory (0700).")
    fd=os.open(str(ROOT),os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        path=ROOT/"tasks.json"
        records=[]
        if path.exists() or path.is_symlink():
            st=path.lstat()
            require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and not st.st_mode & 0o077,
                    "Expected a private regular task file.")
            try:
                obj=json.loads(path.read_text())
                records=obj["tasks"]
                require(obj["version"]==1 and isinstance(records,list) and
                        all(isinstance(r,dict) and isinstance(r["id"],str) and r["id"].isprintable()
                            and isinstance(r["updated"],int) and 0<=r["updated"]<10**19
                            and r["state"] in ("active","paused","finished") and isinstance(r["target"],dict)
                            for r in records),"Unexpected task format. Review tasks.json.")
            except (ValueError,TypeError,KeyError):
                raise SystemExit("Cannot read tasks.json. Original preserved.")
        before=json.dumps(records)
        previous={r["id"]:dict(r) for r in records}
        yield records
        # Keep dates and action labels only. Never copy notes or URLs into history.
        for r in records:
            old=previous.get(r["id"],{})
            events=list(r.get("activity",[]))
            now=int(time.time())
            for key in ("state","check","handoff"):
                if r.get(key) and r[key]!=old.get(key):
                    action=r[key] if key=="state" else key
                    if key=="check":
                        action="check passed" if "passed" in r[key] else "check recorded"
                    events.append([now,action])
            if events:
                r["activity"]=events[-256:]
        if before!=json.dumps(records):
            with tempfile.NamedTemporaryFile(mode="w",dir=ROOT,delete=False) as out:
                json.dump({"version":1,"tasks":records},out,indent=2)
                out.flush()
                os.fsync(out.fileno())
            os.replace(out.name,path)
    finally:
        os.close(fd)


def select(rows, key=None):
    if key:
        matches=[r for r in rows if r["id"]==key]
        if not matches:
            matches=[r for r in rows if r["id"].endswith("/"+key)]
        require(len(matches)==1,"Unknown or ambiguous task. Use its full ID from dev tasks.")
        return matches[0]
    for r in rows:
        if r["state"]!="finished":
            return r
    raise SystemExit("No unfinished tasks. Start one with dev start.")


def remember(key, target, note=None, url=None, state="active", expected=None):
    require(key and key.isprintable(),"Invalid task ID.")
    if note is not None:
        require(len(note)<=500 and (not note or note.isprintable()),"Use a short single-line note.")
    if url is not None and url:
        try:u=urlsplit(url)
        except ValueError:raise SystemExit("Invalid URL.")
        require(len(url)<=1024 and url.isprintable() and u.scheme=="https" and u.hostname and
                not ("@" in u.netloc or u.query or u.fragment) and not any(c.isspace() for c in url),
                "Use a plain HTTPS link without user information, query or fragment.")
    with locked() as rows:
        row=next((r for r in rows if r["id"]==key),None)
        if expected is not None:
            require(row==expected,"Task changed in another terminal. Review dev tasks.")
        if row:
            rows.remove(row)
        else:
            row={"id":key}
        if state=="active":
            for other in rows:
                if other["state"]=="active":
                    other["state"]="paused"
        if note is not None:row["note"]=note
        if url is not None:row["url"]=url
        if row.get("target")!=target:
            for field in ("check","brief","handoff","run","before_check","checked_ns","handoff_ns"):row.pop(field,None)
        elif note is not None and "brief" in row:
            row["brief"]["next"]=note
        row.update(target=target,state=state,updated=time.time_ns())
        if "--agent" in sys.argv and "--dry-run" not in sys.argv and state=="active":
            reliability["begin"](row)
        rows.insert(0,row)
        rows.sort(key=lambda r:r["state"]!="active")
    return row


def checked(key, result):
    with locked() as rows:
        for r in rows:
            if r["id"]==key:
                r["checked_ns"]=time.time_ns()
                r["check"]=result+" at "+time.strftime("%Y-%m-%d %H:%M")
                break


def show(row):
    print(row["state"].ljust(9),row["id"],time.strftime("%Y-%m-%d %H:%M",time.localtime(row["updated"]/1e9)))
    if row.get("links"):print("  Additional web links",len(row["links"]),"· dev web --list")
    if row.get("handoff"):
        print("  Saved handoff",repr(row["handoff"]),"· dev handoff",row["id"],"--show")
        for field in ("decision","blocker"):
            if row["brief"].get(field):print("  "+field,repr(row["brief"][field]))
    for field in ("note","url","check"):
        if row.get(field):
            print("  "+field,repr(row[field]))


def manage(args):
    op=args[0]
    require(op in ("pause","resume","tasks"),"Use dev finish ID --dry-run to review a task before archival.")
    parser=argparse.ArgumentParser(prog="dev "+op)
    parser.add_argument("id",nargs="?")
    if op=="tasks":parser.add_argument("--all",action="store_true",help="include finished tasks")
    if op=="resume":
        parser.add_argument("--web",action="store_true",help="also open task tabs in Zen")
        parser.add_argument("--dry-run",action="store_true",help="validate without launching or switching")
        parser.add_argument("-t","--terminal",action="store_true",help="skip Zed")
    if op=="pause":
        parser.add_argument("--note",help="short next step, stored locally")
        parser.add_argument("--url",help="reference link, stored locally")
    a=parser.parse_args(args[1:])
    with locked() as rows:
        if op=="tasks" and not a.id:
            selected=[r for r in rows if a.all or r["state"]!="finished"]
            if not selected:print("No tasks to show. Use dev start or dev tasks --all.")
            for row in selected:show(row)
            return
        row=select(rows,a.id)
    if op=="tasks":
        show(row)
        print(json.dumps(row["target"],indent=2))
    elif op=="resume":
        show(row)
        return a,row
    else:
        require(row["state"]!="finished","Task already finished.")
        if not a.id:
            require(row["state"]=="active","No active task. Specify a task ID.")
        show(remember(row["id"],row["target"],getattr(a,"note",None),getattr(a,"url",None),
                      "paused",expected=row))
        print("Bookmark updated. Processes and Git files left intact.")
