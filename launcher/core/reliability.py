"""Session-scoped receipts for the shared task store. Never persist prompts or session IDs."""
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()


def identity():
    for agent,var in (("claude","CLAUDE_CODE_SESSION_ID"),("codex","CODEX_THREAD_ID"),("codex","CODEX_SESSION_ID")):
        if os.getenv(var):return agent,digest(os.environ[var])
    return "manual",""


def begin(row):
    agent,session=identity()
    row["run"]={"agent":agent,"session":session,"started":time.time_ns(),"pending":bool(session)}


def lock_to_session(row):
    run=row.get("run")
    if run and run["session"] and identity()[1] and run["session"]!=identity()[1]:
        raise SystemExit("Another session owns this task. Resume the intended ID with --agent first.")


def observe(row,items,roots,require_complete):
    lock_to_session(row)
    run=row.get("run")
    if not run:return
    paths={item["root"] for _,item in items}
    stamp=digest(sorted((key,item["root"],item["branch"]) for key,item in items))
    if roots:
        if run.get("scope")!=stamp:
            run.update(scope=stamp,seen=[],inspected=0)
        run["seen"]=sorted(set(run["seen"])|{digest(path) for path in roots})
        if set(run["seen"])=={digest(p) for p in paths} and not run.get("inspected"):
            run["inspected"]=time.time_ns()
        if run["session"]:run["pending"]=True
    if require_complete and (run.get("scope")!=stamp or not run.get("inspected")):
        raise SystemExit("Missing checkout inspection. Run dev context ID --root PATH for every saved root.")


def check_order(row):
    run=row.get("run")
    if run and not (run["started"]<=run.get("inspected",0)<row.get("before_check",{}).get("time",0)):
        raise SystemExit("Inspection must precede the current verification baseline.")


def receipt(row):
    run=row["run"]
    if not run.get("inspected"):return "missing_inspection"
    if row.get("before_check",{}).get("time",0)<=run["inspected"]:return "missing_baseline"
    if row.get("checked_ns",0)<=row["before_check"]["time"]:return "no_result"
    if " passed" not in row.get("check","") or "fail" in row["check"]:return "failed_check"
    if row.get("handoff_ns",0)<=row["checked_ns"] or not all(row.get("brief",{}).get(k) for k in ("done","next")):
        return "missing_handoff"
    if run.get("guarded",0)<=row["handoff_ns"]:return "needs_guard"
    return "guard_passed_at_last_probe"


def report(book):
    results={}
    if not (book["ROOT"]/"tasks.json").exists():return results
    with book["locked"]() as rows:
        for row in rows:
            if "run" not in row:continue
            run=row["run"]
            counts=results.setdefault(run["agent"],collections.Counter())
            counts[receipt(row)]+=1
    return results


def stop(data,book,record):
    sid=data.get("session_id")
    if not sid or data.get("stop_hook_active") or data.get("agent_id"):return {}
    if not (book["ROOT"]/"tasks.json").is_file():return {}
    cutoff=time.time_ns()-12*3600*10**9
    selected=[]
    with book["locked"]() as rows:
        for row in rows:
            run=row.get("run",{})
            if (run.get("session")==digest(sid) and run.get("pending") and
                    run["started"]>=cutoff and row["state"]=="active"):
                selected.append((row["id"],run["agent"],receipt(row)))
                run["pending"]=False
    if not selected:return {}
    key,agent,status=selected[0]
    ok=False
    if len(selected)==1 and status in ("needs_guard","guard_passed_at_last_probe"):
        try:
            result=subprocess.run([str(Path.home()/".local/bin/dev"),"context","--guard","--",key],
                                  stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
            ok=result.returncode==0
        except (OSError,subprocess.TimeoutExpired):pass
    if not ok:
        with book["locked"]() as rows:
            for row in rows:
                run=row.get("run",{})
                if row["id"]==key and run.get("session")==digest(sid) and not run.get("pending"):
                    run.pop("guarded",None)
    if ok:
        with book["locked"]() as rows:
            for row in rows:
                run=row.get("run",{})
                if (row["id"]==key and run.get("session")==digest(sid) and not run.get("pending")
                        and receipt(row)=="guard_passed_at_last_probe"):
                    run["stop_pass"]=time.time_ns()
    record([("stop_pass" if ok else "stop_review","@"+agent)])
    if ok:return {}
    return {"decision":"block","reason":
            "The active agent task has incomplete or stale verification evidence. Review dev skills reliability and dev tasks. "
            "Recheck the exact task only if appropriate. Otherwise report the blocker or unfinished state. "
            "Do not claim verified completion, publish, or perform live actions to clear this reminder."}


def plan(items,pairs):
    """Only explicit plain Zed shell tasks at exact local checkout roots."""
    paths={item["root"] for _,item in items}
    if not paths or {p for p,label in pairs}!=paths or len(pairs)!=len(paths):
        raise SystemExit("Select one reviewed --task PATH LABEL for every checkout.")
    jobs=[]
    for path,label in pairs:
        root=Path(path)
        catalog=root/".zed/tasks.json"
        if not root.is_absolute() or not root.is_relative_to(Path.home()) or catalog.resolve()!=catalog or not catalog.is_file():
            raise SystemExit("Check local task catalog and checkout path.")
        entries=json.loads(catalog.read_text())
        matches=[e for e in entries if isinstance(e,dict) and e.get("label")==label]
        if len(matches)!=1:raise SystemExit("Expected one exact task label per root.")
        t=matches[0]
        cmd=t.get("command")
        import re
        if (not re.search(r"\b(verify|check|test|tests|lint|typecheck|build)\b",label,re.I)
                or re.search(r"deploy|publish|release|flash|upload|whitespace|dry.run",label,re.I)
                or not isinstance(cmd,str) or not cmd.strip() or "$ZED_" in cmd or "\n" in cmd
                or t.get("cwd")!="$ZED_WORKTREE_ROOT" or any(t.get(k) for k in ("args","env","shell"))
                or re.fullmatch(r"git diff --check( && git diff --cached --check)?",cmd.strip())):
            raise SystemExit("Select a reviewed, plain verification task. Unsupported tasks require separate verification.")
        jobs.append((root,label,cmd))
    return jobs


def execute(book,items,row,jobs,collect,probe):
    key=row["id"]
    try:
        for folder,label,cmd in jobs:
            print("Running",label,flush=True)
            result=subprocess.run(["/bin/sh","-c",cmd],cwd=folder)
            if result.returncode:raise SystemExit("Task verification failed.")
        after=collect(row,None,probe)
        if [(k,i["root"],i["snapshot"]) for k,i in after]!=[(k,i["root"],i["snapshot"]) for k,i in items]:
            raise SystemExit("Checkout changed during verification. Inspect and rerun.")
    except BaseException:
        finish(book,row,False)
        raise
    finish(book,row,True)


def finish(book,row,ok):
    with book["locked"]() as rows:
        live=book["select"](rows,row["id"])
        if live.get("before_check")!=row["before_check"] or live.get("target")!=row["target"] or live.get("run")!=row.get("run"):
            raise SystemExit("Concurrent task change. Result not recorded.")
        live["checked_ns"]=time.time_ns()
        live["check"]=("Scoped checks passed" if ok else "Scoped checks failed")+time.strftime(" at %Y-%m-%d %H:%M")
