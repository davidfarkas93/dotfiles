"""Read local Git evidence and task bookmarks. No fetch, editor or hook invocation."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess as sp


def clean(text):
    return "".join(c if c.isprintable() else " " for c in str(text))[:240]


def git(path, *args, optional=False):
    env = {k:v for k,v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    result = sp.run(["git","-c","core.fsmonitor=false","-c","core.hooksPath=/dev/null",
                     "--no-pager","-C",str(path),*args], env=env, capture_output=True,
                    timeout=15, text=True, errors="replace")
    if result.returncode:
        if optional:
            return ""
        raise ValueError("Git inspection failed")
    return result.stdout.rstrip("\n")


def integration(path,ref,remaining):
    # Evidence for review, never a substitute for ancestry.
    if not remaining:return "merged"
    if remaining>200:return "review"
    try:
        base=git(path,"merge-base",ref,"HEAD")
        files=git(path,"diff","--no-ext-diff","--no-textconv","--no-renames","--name-only","-z",base,"HEAD","--")
        paths=[p for p in files.split("\0") if p]
        if paths and len(paths)<=200 and len(files)<24000 and "\ufffd" not in files:
            changed=git(path,"--literal-pathspecs","diff","--no-ext-diff","--no-textconv","--name-only",
                        "--no-renames",ref,"HEAD","--",*paths)
            if not changed:return "matching files upstream (possible squash)"
        patches=git(path,"cherry",ref,"HEAD").splitlines()
        if patches and all(line.startswith("- ") for line in patches):
            return "equivalent patches upstream (review merges and later edits)"
    except (ValueError,OSError,sp.SubprocessError):pass
    return "review"


def inspect(path, name, bounds=None, base=None):
    if path.resolve()!=path or not name.isprintable() or git(path,"rev-parse","--show-toplevel")!=str(path):
        raise ValueError("Unexpected checkout")
    branch=git(path,"branch","--show-current")
    status=git(path,"status","--porcelain=v1","-z","--untracked-files=normal","--no-renames")
    item=dict(name=name, branch=clean(branch), changes=status.count("\0"), commits=[])
    upstream=git(path,"rev-parse","--symbolic-full-name","@{upstream}",optional=True)
    item["upstream"]=clean(upstream.removeprefix("refs/remotes/"))
    if upstream:
        item["ahead"],item["behind"]=map(int,git(path,"rev-list","--left-right","--count","HEAD..."+upstream).split())
    if base:
        ref="refs/remotes/origin/"+base
        git(path,"rev-parse","--verify",ref+"^{commit}")
        item.update(base="origin/"+base, remaining=int(git(path,"rev-list","--count",ref+"..HEAD")))
        item["integration"]=integration(path,ref,item["remaining"])
        item["head"]=git(path,"rev-parse","HEAD")
    if bounds:
        start,end=bounds
        identity=git(path,"config","--get","user.email",optional=True).casefold()
        item["identity"]=bool(identity)
        if identity:
            log=git(path,"log","--branches","HEAD","--no-merges","--since=@"+str(start),
                    "--until=@"+str(end),"--format=%H%x00%ct%x00%ae%x00%s","--")
            for line in log.splitlines():
                sha,stamp,email,subject=line.split("\0",3)
                if start<=int(stamp)<end and email.casefold()==identity:
                    item["commits"].append(dict(id=sha,subject=clean(subject),time=int(stamp)))
    return item


def scan(projects,bounds):
    items=[]
    for name,path in sorted(projects.items()):
        try:
            items.append(inspect(path,name,bounds))
        except (ValueError,OSError,sp.SubprocessError):
            items.append(dict(name=clean(name),error="unavailable",commits=[]))
    return items


def bounds_for(day):
    def midnight(d):
        return int(dt.datetime.combine(d,dt.time()).timestamp())
    return midnight(day),midnight(day+dt.timedelta(days=1))


def activity(rows,bounds):
    start,end=bounds
    entries=[]
    for r in rows:
        events=list(r.get("activity",[]))
        events.append([r["updated"]//10**9,r["state"]])
        if r.get("handoff"):
            events.append([int(dt.datetime.fromisoformat(r["handoff"]).timestamp()),"handoff"])
        check=r.get("check","")
        match=re.search(r" at (\d{4}-\d\d-\d\d \d\d:\d\d)$",check)
        if match:
            events.append([int(dt.datetime.strptime(match[1],"%Y-%m-%d %H:%M").timestamp()),check[:match.start()]])
        actions=list(dict.fromkeys(clean(action) for stamp,action in sorted(events) if start<=stamp<end))
        if actions:
            entries.append(dict(id=clean(r["id"]),events=actions))
    return entries


def overview(row):
    return dict(id=clean(row["id"]),state=row["state"],check=clean(row.get("check","unchecked")),
                next=clean(row.get("note") or row.get("brief",{}).get("next","")))


def reason(item):
    if "error" in item:
        return item["error"]
    parts=[]
    if item["changes"]:
        parts.append(str(item["changes"])+" changed")
    for key in ("ahead","behind"):
        if item.get(key):
            parts.append(str(item[key])+" "+key)
    if not item["upstream"]:
        parts.append("no upstream")
    return ", ".join(parts)


def render(data,report):
    if report:
        print("# Daily report ·",data["date"])
        print("\n## Authored commits")
        groups={}
        for repo in data["repositories"]:
            for c in repo["commits"]:
                groups.setdefault(c["subject"],[]).append(repo["name"]+" ("+c["id"][:8]+")")
        for subject,names in groups.items():
            print("-",subject,"—",", ".join(names))
        if not groups:
            print("- No matching commits found")
        print("\n## Task activity")
        for task in data["activity"]:
            print("-",task["id"],"·",", ".join(task["events"]))
        if not data["activity"]:
            print("- No recorded activity")
        print("\nLocal branches, configured author email, commit time in this login’s calendar day. Merges excluded.")
    else:
        print("Today ·",data["date"],"·",data["count"],"authored commits")
        for line in data.get("resources",[]):
            print(line)
        print("\nOpen tasks")
        for task in data["tasks"]:
            print(" ",task["state"],task["id"],"·",task["check"])
            if task["next"]:
                print("   ",task["next"])
        if not data["tasks"]:
            print("  None")
        print("\nReview · cached Git references")
        flags=[(r["name"],reason(r)) for r in data["repositories"] if reason(r)]
        for name,detail in flags:
            print(" ",name,"·",detail)
        if not flags:
            print("  No pending changes detected")
        print("\ndev report · dev resume ID · dev finish ID --dry-run")
    for warning in data["warnings"]:
        print("Warning ·",clean(warning))


def dashboard(args,book,collect,summary=None):
    report=args[0]=="report"
    parser=argparse.ArgumentParser(prog="dev "+args[0])
    if report:
        parser.add_argument("--date",default="today",help="today, yesterday or YYYY-MM-DD")
        if summary:
            style=parser.add_mutually_exclusive_group()
            style.add_argument("--summary",action="store_true",help="on-device AI highlights")
            style.add_argument("--standup",action="store_true",help="on-device standup bullets")
            parser.add_argument("--weekly",action="store_true",help="seven days ending on the selected date, with AI highlights")
    parser.add_argument("--json",action="store_true")
    a=parser.parse_args(args[1:])
    today=dt.date.today()
    value=getattr(a,"date","today")
    try:
        day=today if value=="today" else today-dt.timedelta(days=1) if value=="yesterday" else dt.date.fromisoformat(value)
    except ValueError:
        parser.error("Use YYYY-MM-DD, today or yesterday")
    start=day-dt.timedelta(days=6) if getattr(a,"weekly",False) else day
    bounds=(bounds_for(start)[0],bounds_for(day)[1])
    with book["locked"]() as rows:
        tasks=[overview(r) for r in rows if r["state"]!="finished"]
        events=activity(rows,bounds)
    items,resources,warnings=collect(bounds)
    seen=set()
    for item in items:
        if "error" in item or item.get("identity") is False:
            warnings.append(item["name"]+" · incomplete Git coverage")
        unique=[]
        for c in item["commits"]:
            if c["id"] not in seen:
                unique.append(c)
                seen.add(c["id"])
        item["commits"]=unique
    data=dict(date=day.isoformat(),activity=events,count=len(seen),warnings=warnings)
    if report:
        data["repositories"]=[dict(name=i["name"],commits=i["commits"]) for i in items if i["commits"]]
    else:
        data.update(repositories=items,tasks=tasks,resources=resources)
    if start!=day:
        data["date"]=start.isoformat()+" through "+day.isoformat()
    if report and summary and (a.summary or a.weekly or a.standup):
        data["summary"]=summary(data,"standup" if a.standup else "summary")
    if a.json:
        print(json.dumps(data,ensure_ascii=False))
    elif data.get("summary",{}).get("text"):
        answer=data["summary"]
        print("#", "Standup" if a.standup else "Activity summary", "·",data["date"])
        print(answer["text"])
        if answer["generated"]:
            print("\nOn-device AI draft ·",len(seen),"commits ·",len(events),"tasks",
                  "· sampled evidence" if answer.get("sampled") else "")
        for warning in warnings:
            print("Warning ·",clean(warning))
    else:
        render(data,report)
    if warnings:
        raise SystemExit(1)


def finish(args,book,probe):
    parser=argparse.ArgumentParser(prog="dev finish")
    parser.add_argument("--json",action="store_true",help="structured preview")
    parser.add_argument("id")
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true")
    mode.add_argument("--archive-merged",action="store_true")
    a=parser.parse_args(args)
    with book["locked"]() as rows:
        row=book["select"](rows,a.id)
    if row["state"]=="finished":
        raise SystemExit("Already finished")
    if a.json and a.archive_merged:parser.error("--json is preview only")
    items,flags=probe(row)
    baseline=row.get("before_check",{})
    check=row.get("check","")
    passed=" passed" in check.lower() and "fail" not in check.lower()
    current=sorted([[i.get("project",i["name"]),i.get("snapshot")] for i in items])
    status="unchecked"
    if not passed and check:status="failed"
    elif passed:
        status="unbound"
        if baseline.get("repos") and row.get("checked_ns",0)>baseline.get("time",0):
            status="current" if (current==sorted(baseline["repos"]) and all(s for _,s in current)) else "stale"
    ready=bool(items) and status=="current" and all(i["changes"]==0 and i["remaining"]==0 for i in items)
    if row.get("run"):
        run=row["run"]
        receipt=evidence(row)
        if run.get("inspected",0)<run["started"]:receipt="missing_inspection"
        if receipt!="guard_passed_at_last_probe":
            if status=="current":status=receipt
            ready=False
            flags.append("Agent evidence incomplete. Inspect, verify, save the handoff and run the guard.")
    if row.get("brief",{}).get("blocker","").strip():
        ready=False
        flags.append("Unresolved blocker. Review the saved handoff before archival.")
    if a.json:
        print(json.dumps(dict(id=row["id"],ready=ready,verification=status,flags=flags,
            repositories=[{k:i.get(k) for k in ("name","branch","base","remaining","changes","integration")} for i in items])))
        return
    print(clean(row["id"]),"· verification",status,"·",clean(check or "unknown"))
    for item in items:
        print(" ",item["name"],"·",item["branch"],"·",item["changes"],"changes ·",
              item["remaining"],"commits outside cached",item["base"],"·",item.get("integration","review"))
    for line in flags:
        print(clean(line))
    if not ready:
        print("Review required. Need clean checkouts, merged history and a passing check on the current checkout.")
        if a.archive_merged:
            raise SystemExit(1)
    elif a.archive_merged:
        book["remember"](row["id"],row["target"],state="finished",expected=row)
        print("Archived",row["id"])
    else:
        print("Eligible for bookmark archive with --archive-merged")
    print("Worktrees, branches, sessions and previews are preserved.")


def default_base(path):
    ref=git(path,"symbolic-ref","--quiet","refs/remotes/origin/HEAD",optional=True)
    if ref.startswith("refs/remotes/origin/"):
        return ref[len("refs/remotes/origin/"):]
    candidates=[name for name in ("main","master") if
                git(path,"rev-parse","--verify","refs/remotes/origin/"+name,optional=True)]
    if len(candidates)!=1:
        raise SystemExit("Cannot determine integration branch. Review origin/HEAD.")
    return candidates[0]


def local_probe(roots):
    items=[]
    for name,path,expected in roots:
        item=inspect(path,name,base=default_base(path))
        if not expected or item["branch"]!=expected or item["branch"]==item["base"][7:]:
            raise SystemExit("Review branch mapping or integration branch before finishing.")
        proof=checkout_probe(path)
        if proof["branch"]!=expected or not item["head"].startswith(proof["head"]):
            raise SystemExit("Checkout changed while inspecting. Retry.")
        item["snapshot"]=proof["snapshot"]
        items.append(item)
    return items,[]
