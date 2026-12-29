"""Local task picker. Command arguments always come from validated data, never picker text."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import time

CLI=str(Path.home()/".local/bin/dev")
SAFE=re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*")
KEYS={"ctrl-o":"open","ctrl-n":"new","ctrl-f":"finish","ctrl-r":"review","ctrl-d":"doctor"}


def clean(value):
    return "".join(ch if ch.isprintable() else " " for ch in str(value))[:160]


def choose(title,options,multi=False,shortcuts=False):
    if not options:return []
    lines=[str(i)+"\t"+clean(text) for i,(text,_) in enumerate(options,1)]
    fzf=shutil.which("fzf")
    if fzf:
        args=[fzf,"--reverse","--height=85%","--layout=reverse","--no-sort","--cycle",
              "--delimiter=\\t","--with-nth=2..","--prompt="+title+" › ",
              "--multi" if multi else "--no-multi"]
        if shortcuts:
            args+=["--expect="+",".join(KEYS),"--header=Ctrl-O projects   Ctrl-N new   Ctrl-F finish   Ctrl-R review   Ctrl-D doctor"]
        elif multi:args+=["--header=Tab selects multiple projects   Enter confirms"]
        env={k:v for k,v in os.environ.items() if not k.startswith("FZF_")}
        result=sp.run(args,input="\n".join(lines)+"\n",stdout=sp.PIPE,text=True,env=env)
        if result.returncode:return []
        answer=result.stdout.splitlines()
        if shortcuts and answer:
            key=answer.pop(0)
            if key in KEYS:return [(KEYS[key],None)]
        if any(line not in lines for line in answer):return []
        ids=[int(line.split("\t",1)[0]) for line in answer]
    else:
        print("\n"+title)
        for line in lines:print(line)
        value=input("Numbers separated by spaces: " if multi else "Number or Enter to cancel: ")
        if not re.fullmatch(r"[0-9 ]*",value):return []
        ids=[int(i) for i in value.split()]
    if not multi and len(ids)>1:return []
    if not all(1<=n<=len(options) for n in ids):return []
    return [options[n-1][1] for n in dict.fromkeys(ids)]


def local():
    if not (book["ROOT"]/"tasks.json").exists():return []
    with book["locked"]() as rows:
        return [r for r in rows if r["state"]!="finished" and SAFE.fullmatch(r["id"])]


def describe(row,now):
    brief=row.get("brief",{})
    check=row.get("check","").lower()
    status="unchecked"
    if "fail" in check:status="failed"
    elif "passed" in check:status="recorded pass" if row.get("before_check") else "unbound pass"
    if row.get("run"):status=evidence(row).replace("_"," ")
    stamp=row.get("handoff_ns") or row["updated"]
    age=max(0,(now-stamp)//86_400_000_000_000)
    alerts=[]
    if brief.get("blocker"):alerts.append("blocked")
    if age>=7:alerts.append(("handoff" if row.get("handoff_ns") else "task")+" "+str(age)+"d old")
    if row.get("checked_ns",0)>row.get("handoff_ns",0):alerts.append("handoff due")
    if "fail" in status or "unbound" in status:alerts.append("recheck")
    return dict(id=row["id"],state=row["state"],next=clean(brief.get("next") or row.get("note","")),
                status=status,attention=alerts)


def read(args,timeout):
    r=sp.run([CLI,*args],text=True,stdin=sp.DEVNULL,capture_output=True,timeout=timeout)
    if r.returncode:raise ValueError("Command unavailable")
    return r.stdout


def review(key,timeout=22):
    try:
        data=json.loads(read(["finish",key,"--dry-run","--json"],timeout))
        if not isinstance(data,dict) or data.get("id")!=key or not data.get("repositories"):raise ValueError()
        return data
    except (ValueError,OSError,sp.SubprocessError):
        return dict(id=key,ready=False,verification="unavailable",flags=["Inspect with dev finish "+key+" --dry-run"],repositories=[])


def detail(result):
    tags=[result["verification"]]
    if result["ready"]:tags.append("ready to archive")
    elif result["verification"] in ("missing_inspection","missing_baseline","needs_guard","missing_handoff"):
        tags.append({"missing_inspection":"inspect checkout","missing_baseline":"verify again",
                     "needs_guard":"run guard","missing_handoff":"save handoff"}[result["verification"]])
    elif result["verification"] in ("stale","unbound","failed","unchecked"):tags.append("verify again")
    for item in result["repositories"]:
        text=item.get("integration") or "review"
        if item["changes"]:text+=" · "+str(item["changes"])+" changed"
        if text not in tags:tags.append(text)
    tags+=result["flags"]
    return " · ".join(clean(t) for t in tags)


def dashboard(live=False):
    now=time.time_ns()
    rows=[describe(r,now) for r in local()]
    if live:
        deadline=time.monotonic()+40
        for row in rows:
            budget=deadline-time.monotonic()
            if budget<=0:row["attention"].append("time limit, not scanned")
            else:
                row["review"]=review(row["id"],min(22,budget))
                if row["state"]=="paused" and any("session running" in f for f in row["review"]["flags"]):
                    row["attention"].append("paused session running")
    return rows


def phase(row):
    """Separate bookmark state from verified progress and external blockers."""
    review=row.get("review",{})
    if row["state"]=="finished":return "archived"
    if row["state"]=="planned":return "planned"
    if review.get("ready"):return "merged"
    if review.get("verification")=="current":
        repos=review.get("repositories",[])
        if repos and all(r.get("changes")==0 for r in repos):
            if all(r.get("remaining")==0 for r in repos):return "merged"
            return "ready for review"
        return "verified"
    return row["state"]


def cleanup(row):
    result=[]
    review=row.get("review",{})
    flags=review.get("flags",[])
    if any("Preview window present" in f for f in flags):result.append("review managed preview")
    if any("session running" in f for f in flags):result.append("inspect running session")
    if review.get("ready") and "blocked" not in row["attention"]:result.append("archive bookmark only")
    if row["state"]=="finished":result.append("inspect retained checkout before manual cleanup")
    return result


def preferred(rows,profile):
    """Use a unique checkout or a recent session. Never guess based on list order."""
    current=Path.cwd().resolve()
    found=set()
    bound=set()
    sid=book["reliability"]["identity"]()[1]
    by_id={row["id"]:row for row in rows}
    for r in local():
        if r["id"] not in by_id:continue
        run=r.get("run",{})
        if sid and r["state"]=="active" and run.get("session")==sid and run.get("started",0)>time.time_ns()-43200*10**9:
            bound.add(r["id"])
        base=profile.get("workspace")
        if base:
            for name in r["target"].get("roots",{}):
                p=base/name
                if p.resolve()==p and p.is_relative_to(base) and current.is_relative_to(p) and (p/".git").exists():
                    found.add(r["id"])
    hits=found|bound
    return next(iter(hits)) if len(hits)==1 else None


def plans(key=None,drop=False):
    """IDs only. Never create or reserve a branch while planning."""
    import tempfile
    dest=book["ROOT"]/"plans.json"
    if key and (not SAFE.fullmatch(key) or len(key)>160):raise SystemExit("Use a short task ID.")
    if not key and not dest.exists():return []
    with book["locked"]() as history:
        if dest.is_symlink():raise SystemExit("Unexpected plan file")
        values=json.loads(dest.read_text()) if dest.exists() else []
        if not isinstance(values,list) or not all(isinstance(s,str) and SAFE.fullmatch(s) for s in values):
            raise SystemExit("Review saved plans")
        taken={r["id"] for r in history}
        if key:
            if key in taken and not drop:raise SystemExit("Already in task history.")
            values=[s for s in values if s!=key and s not in taken]
            if not drop:values.append(key)
            with tempfile.NamedTemporaryFile(mode="w",dir=book["ROOT"],delete=False) as out:
                json.dump(values,out)
            os.replace(out.name,dest)
        return [s for s in values if s not in taken]


def lifecycle(archived,refresh):
    rows=dashboard(refresh)
    if archived and (book["ROOT"]/"tasks.json").exists():
        with book["locked"]() as history:
            rows.extend(describe(r,time.time_ns()) for r in history if r["state"]=="finished" and SAFE.fullmatch(r["id"]))
    if archived:
        rows.extend(dict(id=s,state="planned",next="",status="no checkout",attention=[]) for s in plans())
    for r in rows:
        r.update(phase=phase(r),blocked="blocked" in r["attention"],cleanup=cleanup(r))
    return rows


def project_cache(profile,refresh=False):
    """Cache only validated names in this account. Never launch from cached paths."""
    import tempfile
    root=book["ROOT"]
    dest=root/"picker-projects.json"
    if not refresh:
        try:
            if dest.resolve()!=dest or dest.stat().st_mode & 0o077 or dest.stat().st_uid!=os.getuid() or dest.stat().st_size>131072:return []
            names=json.loads(dest.read_text())
            return [n for n in names if isinstance(n,str) and SAFE.fullmatch(n)] if isinstance(names,list) else []
        except (OSError,ValueError):return []
    names=list(dict.fromkeys(n for n in profile["projects"]() if SAFE.fullmatch(n)))
    if not names:raise ValueError("No matching projects")
    with book["locked"]():
        with tempfile.NamedTemporaryFile(mode="w",dir=root,delete=False) as out:
            json.dump(names,out)
        os.replace(out.name,dest)
    return names


def next_step(row):
    if row["state"]=="finished":return "retained files only"
    if row["state"]=="planned":return "start explicitly"
    state=row.get("review",{})
    check=state.get("verification",row["status"].replace(" ","_"))
    if "blocked" in row["attention"]:return "resolve blocker"
    if state.get("ready"):return "review archive"
    if check in ("unavailable","missing_inspection"):return "inspect checkout"
    if check=="needs_guard":return "run guard"
    if check=="missing_handoff" or ("handoff due" in row["attention"] and check=="current"):return "save handoff"
    if row["state"]=="paused":return "resume when needed"
    if check=="current":return "review changes"
    if check in ("recorded_pass","guard_passed_at_last_probe"):return "refresh evidence"
    return "verify checkout"


def metrics(rows):
    from collections import Counter
    return dict(open=len(rows),paused=sum(r["state"]=="paused" for r in rows),
                blocked=sum("blocked" in r["attention"] for r in rows),
                actions=dict(Counter(next_step(r) for r in rows)),
                evidence=dict(Counter(r.get("review",{}).get("verification",r["status"]) for r in rows)))


def diagnostics(work, machine=False):
    """Fixed probes only. Never return project, path, process or command output."""
    probes={"doctor":["doctor","--json"]+([] if work else ["--local"]),
            "core":["core","--json"],"guides":["guides","check"] if work else ["agents","--json"],
            "routing":["skills","test"],"hooks":["skills","hooks","--json"],
            "reliability":["skills","reliability","--json"]}
    summary={"tasks":metrics(dashboard()),"probes":{}}
    for key,args in probes.items():
        start=time.monotonic()
        result={"state":"unknown"}
        try:
            r=sp.run([CLI,*args],text=True,stdin=sp.DEVNULL,capture_output=True,timeout=40 if key=="doctor" else 15)
            result["state"]="ok" if not r.returncode else "review"
            if key=="doctor":
                checks=json.loads(r.stdout)["checks"]
                result["findings"]=sum(c["status"]=="check" for c in checks)
                if result["findings"]:result["state"]="review"
            elif key=="hooks":
                if json.loads(r.stdout)["configured"] is not True:result["state"]="review"
            elif key=="reliability":
                data=json.loads(r.stdout)
                result["runs"]=sum(sum(int(n) for n in values.values()) for values in data["latest_runs"].values())
                result["stop_calls"]=int(data.get("hook_calls_30d",{}).get("hook_stop",0))
        except (ValueError,TypeError,KeyError,AttributeError,OSError,sp.SubprocessError):
            result["state"]="unknown"
        result["ms"]=round(1000*(time.monotonic()-start))
        summary["probes"][key]=result
    if machine:print(json.dumps(summary))
    else:
        print("Saved task counts",summary["tasks"])
        for key,result in summary["probes"].items():print(key,result)
        print("Run dev doctor for local detail. Hook registration alone cannot prove use.")
    if any(p["state"]!="ok" for p in summary["probes"].values()):raise SystemExit(1)


def shortcut(action,profile):
    rows=dashboard()
    if not rows:raise SystemExit("No unfinished tasks. Try dev start --help.")
    if not sys.stdin.isatty():raise SystemExit("Choose an explicit task or run dev in a terminal.")
    match=preferred(rows,profile)
    if match and action in ("review","check"):
        print("Current task ·",match,flush=True)
        selection=[match]
    else:
        selection=choose("Choose task to "+action,[(task_text(r),r["id"]) for r in rows])
    if not selection:return
    key=selection[0]
    if action=="finish":return finish(key)
    if action=="check":return profile["verify"](key)
    if action=="review":return run(["context",key])
    if action=="pause":
        note=input("Next step (empty cancels): ").strip()
        if note:return run(["pause",key,"--note",note])
        return
    return run([action,key])


def task_text(row):
    tags=row["attention"][:]
    tags.append(detail(row["review"]) if "review" in row else row["status"])
    tags.append("Next · "+next_step(row))
    return phase(row).upper().ljust(8)+" "+row["id"]+"  ·  "+" · ".join(tags)+("  → "+row["next"] if row["next"] else "")


def home(rows,profile):
    opts=[(task_text(row),("resume",row["id"])) for row in rows]
    try:
        names=profile.get("quick_projects",profile.get("projects",lambda:[]))()
        opts.extend(("Project · "+name,("project",name)) for name in dict.fromkeys(names) if SAFE.fullmatch(name))
    except (ValueError,OSError,SystemExit,sp.SubprocessError):
        opts.append(("Retry project discovery",("open",None)))
    opts.extend([("Open project"+("s" if profile["multi"] else ""),("open",None)),
                 ("Start a new "+("ticket" if profile["multi"] else "task"),("new",None)),
                 ("Task actions · inspect, verify, handoff, pause",("actions",None)),
                 ("Finish · review and archive",("finish",None)),
                 ("Review all · Git, checks and cleanup candidates",("review",None)),
                 ("Today · pending changes and activity",("today",None)),
                 ("Daily report",("report",None)),("Agent reliability",("reliability",None)),
                 ("Health summary · counts and timings",("summary",None)),
                 ("Environment doctor",("doctor",None))])
    if profile.get("add"):opts.insert(len(rows)+1,("Add projects to current Zed window",("add",None)))
    if profile.get("resources"):opts.append(("Review idle resources · preview only",("resources",None)))
    return opts


def project_picker(profile):
    try:names=profile["projects"]()
    except (ValueError,OSError,SystemExit,sp.SubprocessError):
        raise SystemExit("Project discovery unavailable. Check dev list and the connection.")
    options=[(name,name) for name in dict.fromkeys(names) if SAFE.fullmatch(name)]
    if not options:raise SystemExit("No selectable projects. Check dev list.")
    return choose("Projects",options,multi=profile["multi"])


def run(args):
    os.execv(CLI,[CLI,*args])


def finish(key):
    result=review(key)
    print(key,"·",detail(result))
    print("Cached Git references. No edits to branches, files, sessions or previews.")
    for item in result["repositories"]:
        print(clean(item["name"]), "·", clean(item["branch"]), "·",item["changes"],"changes ·",
              item["remaining"],"commits outside",clean(item["base"]))
    if not result["ready"]:return
    if input("Archive this bookmark only? [y/N] ").strip().lower()=="y":
        run(["finish",key,"--archive-merged"])


def actions(key,profile):
    options=[("Resume",["resume",key]),("Inspect checkout and next steps",["context",key]),
             ("Verify scoped work",None),("Show saved handoff",["handoff",key,"--show"]),
             ("Recheck completion evidence",["context",key,"--guard"]),
             ("Pause and save next step","pause"),("Review for finish","finish")]
    if profile.get("pr"):options.append(("Review branch locally",["pr",key]))
    selected=choose(key,options)
    if not selected:return
    act=selected[0]
    if act=="pause":
        note=input("Next step (empty cancels): ").strip()
        if note:run(["pause",key,"--note",note])
    elif act=="finish":finish(key)
    elif act is None:profile["verify"](key)
    else:run(act)


def verify_local(key):
    try:
        roots=json.loads(read(["context",key,"--choices"],20))
    except (ValueError,OSError,sp.SubprocessError):
        raise SystemExit("Cannot read the ticket checkouts. Review dev context and the Zed catalogs.")
    if not roots:raise SystemExit("No saved checkout roots.")
    args=["context",key]
    for root in roots:
        if not root["labels"]:raise SystemExit("No supported verification task for "+clean(root["name"]))
        choice=choose(clean(root["name"]),[(s,s) for s in root["labels"]])
        if not choice:return
        args+=["--task",root["path"],choice[0]]
    preview=sp.run([CLI,*args])
    if not preview.returncode and input("Run all reviewed commands above? [y/N] ").strip().lower()=="y":
        run([*args,"--run"])


def main(argv,profile):
    p=argparse.ArgumentParser(prog="dev menu",description="Browse tasks locally. Review checks cached Git references on demand.")
    p.add_argument("--json",action="store_true")
    p.add_argument("--review",action="store_true")
    p.add_argument("--metrics",action="store_true",help="aggregate actions and evidence, no task names")
    p.add_argument("--all",action="store_true",help="include archived bookmarks in the read-only list")
    p.add_argument("--cleanup",action="store_true",help="review retained resources and archival, never remove files")
    p.add_argument("--refresh",action="store_true",help="refresh project names in this login")
    changes=p.add_mutually_exclusive_group()
    changes.add_argument("--plan",metavar="ID",help="save a proposed ID without opening anything")
    changes.add_argument("--unplan",metavar="ID",help="forget a proposal only")
    opts=p.parse_args(argv)
    if opts.plan is not None or opts.unplan is not None:
        key=opts.plan if opts.plan is not None else opts.unplan
        if not key or opts.cleanup or opts.review or opts.all or opts.metrics or opts.refresh:
            p.error("Supply only --plan ID or --unplan ID")
        values=plans(key,opts.unplan is not None)
        print(json.dumps(values) if opts.json else "Pending plans · "+", ".join(values))
        return
    if opts.refresh:
        names=project_cache(profile,True)
        print(json.dumps(names) if opts.json else f"{len(names)} project names refreshed")
        return
    if opts.cleanup or opts.all:
        rows=lifecycle(True,opts.review or opts.cleanup)
        if opts.json:print(json.dumps(rows,ensure_ascii=False))
        else:
            for row in rows:print(task_text(row), " · ".join(row["cleanup"]))
            print("Preview only. Use dev finish ID for archival eligibility. Review resources separately.")
        return
    if opts.metrics:
        data=metrics(dashboard(live=opts.review))
        if opts.json:print(json.dumps(data))
        else:
            for k,v in data.items():print(k,v)
        return
    interactive=sys.stdin.isatty() and sys.stdout.isatty() and not opts.json
    live=opts.review
    if interactive:
        profile=dict(profile,quick_projects=lambda:project_cache(profile))
    while True:
        if live and interactive:print("Reviewing saved work · 40 second limit",flush=True)
        rows=lifecycle(False,live)
        if opts.json:
            print(json.dumps(rows,ensure_ascii=False))
            return
        if not interactive:
            for row in rows:print(task_text(row))
            print("dev menu · dev today · dev list · dev start --help")
            return
        match=preferred(rows,profile)
        rows.sort(key=lambda row:(row["id"]!=match,row["state"]!="active"))
        options=home(rows,profile)
        for key in plans():
            options.append(("PLANNED · "+key+" · review start command",("planned",key)))
        options.insert(len(rows),("Refresh project names",("refresh",None)))
        options.append(("Cleanup · read-only preview",("cleanup",None)))
        title="Review · cached refs" if live else "Saved · "+str(len(rows))+" open · "+str(sum(r["blocked"] for r in rows))+" blocked"
        selected=choose(title,options,shortcuts=True)
        if not selected:return
        action,key=selected[0]
        if action=="planned":
            print("Start with dev start",key if profile["multi"] else key.replace("/"," ",1))
            print("Forget the proposal with dev menu --unplan",key)
            return
        if action=="refresh":
            try:project_cache(profile,True)
            except (OSError,ValueError,SystemExit,sp.SubprocessError):print("Discovery unavailable. Saved list retained.")
            continue
        if action=="cleanup":return run(["menu","--cleanup"])
        if action=="project":return profile["open"]([key])
        if action=="review":
            live=True
            continue
        if action in ("actions","finish"):
            if not rows:
                print("No unfinished tasks.")
                return
            selection=choose("Select task",[(task_text(r),r["id"]) for r in rows])
            if not selection:return
            return finish(selection[0]) if action=="finish" else actions(selection[0],profile)
        if action in ("open","new","add"):
            projects=project_picker(profile)
            if not projects:return
            return profile[action](projects)
        if action=="resume":
            return run(["resume",key])
        if action=="summary":return diagnostics(profile["multi"])
        if action=="resources":return run(profile["resources"])
        if action=="reliability":return run(["skills","reliability"])
        return run([action])
