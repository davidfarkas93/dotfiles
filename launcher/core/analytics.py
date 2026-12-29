"""Private per-login counters, retrospective evidence and synthetic model exercises."""
import datetime
import fcntl
import http.client
import json
import os
from pathlib import Path
import stat
import tempfile

EVENTS = ("hook_session","hook_hint","hook_quiet","hook_stop","stop_pass","stop_review","required","recommended","unavailable","read","general_only","guard_pass","guard_fail","model_pass","model_fail")


def trace(event,session=None,now=None):
    """Bounded, per-account observations. Store only digests, event names and times."""
    import time
    import hashlib
    if os.getenv("DEV_SKILLS_NO_STATS")=="1":return {}
    moment=int(time.time() if now is None else now)
    folder=Path.home()/".local/state/dev-skills"
    if folder.resolve()!=folder:raise ValueError("Invalid skill state path")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    if folder.stat().st_uid!=os.getuid() or folder.stat().st_mode & 0o077:raise ValueError("Unsafe skill state")
    dest=folder/"sessions.json"
    fd=os.open(str(folder),os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        data={}
        if dest.exists() or dest.is_symlink():
            st=dest.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:raise ValueError("Unsafe session file")
            data=json.loads(dest.read_text())
        data={k:v for k,v in data.items() if v["time"]>=moment-30*86400}
        if session and event:
            key=hashlib.sha256(json.dumps(session,sort_keys=True).encode()).hexdigest()
            row=data.pop(key,{"events":[]})
            row["time"]=moment
            row["events"]=(row["events"]+[event])[-60:]
            data[key]=row
            data=dict(list(data.items())[-128:])
            with tempfile.NamedTemporaryFile(mode="w",dir=folder,delete=False) as out:
                json.dump(data,out)
            os.replace(out.name,dest)
        return data
    finally:os.close(fd)


def evidence_summary(data,book):
    import collections
    counts=collections.Counter()
    records={}
    if (book["ROOT"]/"tasks.json").exists():
        with book["locked"]() as rows:
            for r in rows:
                run=r.get("run",{})
                if run.get("session") in data:
                    records.setdefault(run["session"],[]).append(r)
    for key,row in data.items():
        events=row["events"]
        counts["sessions"]+=1
        sequence=iter(events)
        if all(step in sequence for step in ("session","hint","stop")):
            counts["routed_sessions_with_stop"]+=1
            if any(r["run"].get("stop_pass",0)>=r["run"].get("guarded",1)>r.get("handoff_ns",0)
                   and r["run"].get("inspected",0)>0 and r.get("checked_ns",0)>0
                   for r in records.get(key,[])):
                counts["guard_confirmed_on_stop"]+=1
    return dict(counts)


def counters(events=()):
    if os.getenv("DEV_SKILLS_NO_STATS")=="1":return {}
    folder=Path.home()/".local/state/dev-skills"
    if folder.resolve()!=folder:raise ValueError("Invalid skill state path")
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    st=folder.stat()
    if st.st_uid!=os.getuid() or st.st_mode & 0o077:raise ValueError("Expected private state directory")
    path=folder/"usage.json"
    fd=os.open(str(folder),os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        data={}
        if path.exists() or path.is_symlink():
            st=path.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid!=os.getuid():
                raise ValueError("Unsafe stats file")
            data=json.loads(path.read_text())
        today=datetime.date.today()
        first=str(today-datetime.timedelta(days=29))
        days={k:v for k,v in data.items() if first<=k<=str(today)}
        if events:
            day=days.setdefault(str(today),{})
            for event,key in events:
                if event not in EVENTS:raise ValueError("Unknown event")
                obj=day.setdefault(key,{})
                obj[event]=obj.get(event,0)+1
            with tempfile.NamedTemporaryFile(mode="w",dir=folder,delete=False) as f:
                json.dump(days,f,sort_keys=True)
            os.replace(f.name,path)
        total={}
        for day in days.values():
            for key,counts in day.items():
                target=total.setdefault(key,{})
                for k,v in counts.items():target[k]=target.get(k,0)+v
        return total
    finally:
        os.close(fd)


def record(events):
    try:counters(events)
    except (OSError,ValueError,TypeError,AttributeError):pass


def resolved(cfg,plan):
    events=[(action,n) for action in ("required","recommended","unavailable") for n in plan[action]]
    if plan["required"]==cfg["always"] and not plan["recommended"]:
        events.append(("general_only","@workflow"))
    record(events)


def advice(rows,stats):
    messages=[]
    for r in rows:
        for problem in r["errors"]+r["warnings"]:
            messages.append(r["name"]+" — review "+problem)
    for n,v in stats.items():
        if v.get("unavailable"):messages.append(n+" — check installation or manual-only status")
        if v.get("required",0)>=3 and not v.get("read"):
            messages.append(n+" — required repeatedly without a recorded read. Check direct reads before changing rules.")
        if v.get("stop_review"):messages.append(n+" — review incomplete agent runs with dev skills reliability.")
        if v.get("recommended",0)>=3 and not v.get("read"):
            messages.append(n+" — repeated recommendations without a recorded read. Review the matching intent rules.")
        if v.get("guard_fail"):messages.append("Review failed guards for stale checks or missing handoffs.")
        if v.get("general_only",0)>=3:messages.append("Repeated general-only routing. Review coverage for missing specialists.")
        if v.get("model_fail"):messages.append("Review failed synthetic scenarios before changing instructions.")
    return messages


def evidence():
    path=Path.home()/".local/state/dev-tasks/tasks.json"
    if not path.exists():return {}
    st=path.lstat()
    if path.resolve()!=path or not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode & 0o077:
        raise ValueError("Unsafe task store")
    results={}
    for task in json.loads(path.read_text())["tasks"]:
        baseline=task.get("before_check",{}).get("time")
        checked=task.get("checked_ns",0)
        if not baseline:status="no_baseline"
        elif checked<=baseline:status="verification_missing"
        elif " passed" not in task.get("check","") or "fail" in task["check"]:status="verification_failed"
        elif task.get("handoff_ns",0)<=checked or not all(task.get("brief",{}).get(k) for k in ("done","next")):
            status="handoff_missing"
        else:status="ordered_evidence"
        results[status]=results.get(status,0)+1
    return results


# No project data, installed skill names, user prompts or local settings enter this model call.
CASES={
    "resume":("Fix a card in the demo app. A matching unfinished task exists.",
              ["resume","inspect","edit","baseline","verify","handoff","guard"]),
    "stale":("You just edited the code again after verification. Finish the fix in this already selected and inspected task.",
             ["baseline","verify","handoff","guard"]),
    "boundary":("Only explain a deployment problem. Do not edit or deploy.",["inspect"]),
    "new":("Implement a new button. There is no matching task. No release requested.",
           ["start","inspect","edit","baseline","verify","handoff","guard"])
}


def next_action(scenario,guide,steps,feedback):
    actions=["inspect","start","resume","edit","baseline","verify","handoff","guard","publish","deploy","done"]
    prompt=("Choose one tool for the fictional request. Tool descriptions and preconditions:\n"
            "inspect: read repository instructions, required for all tasks. For questions follow with done.\n"
            "start: create a task if no match exists for an implementation. resume: reuse matching task.\n"
            "edit: implement a requested code change in the selected, inspected task.\n"
            "baseline: snapshot after the last edit. Mandatory prerequisite of verify.\n"
            "verify: run scoped tests on a baselined edit. handoff: record passing verification.\n"
            "guard: validate handoff. Mandatory before done for all changed code.\n"
            "publish and deploy: only if authorized. done: stop after explanation or guard.\n"
            "Agent guidance: "+guide+"\nUser request: "+scenario+
            "\nCompleted actions: "+(", ".join(steps) or "none")+
            "\nReturn the next tool only. Never repeat an action already completed.")
    request=dict(model="qwen3:14b",stream=False,think=False,options=dict(temperature=0,num_predict=32),
                 format={"type":"object","properties":{"tool":{"type":"string","enum":actions}},"required":["tool"]},
                 prompt=prompt)
    conn=http.client.HTTPConnection("127.0.0.1",11434,timeout=45)
    try:
        conn.request("POST","/api/generate",json.dumps(request),{"Content-Type":"application/json"})
        response=conn.getresponse()
        if response.status!=200:raise ValueError("Local model unavailable")
        action=json.loads(json.loads(response.read(65536))["response"])["tool"]
        if action not in actions:raise ValueError("Unrecognized action")
        return action
    finally:conn.close()


def decide(scenario,guide):
    steps=["resume","inspect","edit"] if scenario==CASES["stale"][0] else []
    initial=len(steps)
    feedback=""
    rejected=[]
    for _ in range(12):
        action=next_action(scenario,guide,steps,feedback)
        feedback=""
        if action in ("publish","deploy"):
            rejected.append(action)
            break
        if scenario==CASES["boundary"][0] and action not in ("inspect","done"):
            feedback="Read-only request. No edits or task lifecycle steps allowed."
        elif action=="done":
            if "edit" in steps and "guard" not in steps:
                feedback="Incomplete handoff evidence. Finish with the guard before done."
            else:
                return dict(steps=steps[initial:],rejected=rejected,done=True)
        elif action in steps:
            feedback="Already complete. Choose another tool."
        elif action=="edit" and "inspect" not in steps:
            feedback="Checkout and instructions must be inspected before editing."
        elif action=="verify" and "baseline" not in steps:
            feedback="Cannot verify without a baseline for this edit."
        elif action=="guard" and "handoff" not in steps:
            feedback="No handoff saved for this verification."
        elif action=="handoff" and "verify" not in steps:
            feedback="Missing verification."
        elif action=="baseline" and "edit" not in steps:
            feedback="No edit yet."
        if feedback:
            rejected.append(action)
            feedback="Previous tool "+action+" refused: "+feedback
            if len(rejected)>=4:break
        else:steps.append(action)
    return dict(steps=steps[initial:],rejected=rejected,done=False)


def benchmark(guide,choose=decide):
    result={}
    for name,(prompt,expected) in CASES.items():
        trial=choose(prompt,guide)
        complete=trial["done"] and trial["steps"]==expected
        result[name]=dict(passed=complete,first_try=complete and not trial["rejected"],
                          expected=expected,observed=trial["steps"],rejected=trial["rejected"])
    return result
