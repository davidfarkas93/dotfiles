"""Login-local, data-only skill routing. No skill body is executed."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
GUIDE = ("Questions and reviews only need inspection. For implementation, resume a matching unfinished task or start a new one. "
         "Read required skills with dev skills read NAME. Inspect checkout, repository instructions and .zed/tasks.json before editing. "
         "Compare the checkout with dev context ID --root PATH. Make the requested edit. "
         "Inspect every checkout with --root before changing files. After the last edit run scoped verification with automatic baseline "
         "as documented in the login guide, then dev handoff ID --done ... --next ..., "
         "then dev context ID --guard. Repeat all four steps after further edits. "
         "Report gaps. No implicit publication, deployment or device operations.")


def norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", text.casefold())
                               .encode("ascii","ignore").decode()))


def matches(text, term):
    return bool(norm(term)) and " "+norm(term)+" " in " "+norm(text)+" "


def inventory(cfg, home, root):
    rows = []
    for base in cfg["locations"]:
        parent = home/base
        if not parent.resolve().is_relative_to(home):
            raise ValueError("Skill root outside login")
        if not parent.is_dir():
            continue
        for folder in sorted(parent.iterdir()):
            if folder.name.startswith(".") or not (folder.is_dir() or folder.is_symlink()):
                continue
            path = folder/"SKILL.md"
            row = dict(name=folder.name if NAME.fullmatch(folder.name) else "invalid-name",
                       location=base, managed=False, errors=[], warnings=[])
            rows.append(row)
            try:
                doc = path.resolve(strict=True)
                if not doc.is_relative_to(home) or not doc.is_file() or doc.stat().st_size>524288:
                    raise ValueError()
                row["managed"] = doc.is_relative_to(root)
                data = doc.read_text()
                header = data.split("---",2)
                if len(header)!=3 or header[0].strip():
                    raise ValueError()
                def field(key):
                    m = re.search("^"+key+r":[ \t]*(.*)$",header[1],re.M)
                    return m.group(1).strip().strip("\"'") if m else ""
                name, desc = field("name"), field("description")
                if not NAME.fullmatch(name) or not desc:
                    raise ValueError()
                row["name"] = name
                row["folder"] = folder.name
                if folder.name!=name:
                    row["warnings"].append("directory/name mismatch")
                if len(desc)<20 and desc[0] not in "|>":
                    row["warnings"].append("short description")
                row["manual"] = field("disable-model-invocation").lower()=="true"
                for link in re.findall(r"\]\(((?:references|scripts|assets)/[^)# ]+)",data):
                    p = (doc.parent/link).resolve()
                    if not p.is_relative_to(doc.parent) or not p.is_file():
                        row["errors"].append("broken reference")
                        break
            except (ValueError,OSError,RuntimeError):
                row["errors"].append("missing, unsafe or invalid SKILL.md")
    names = [r["name"] for r in rows]
    for r in rows:
        if names.count(r["name"])>1:
            r["errors"].append("duplicate")
    expected = set(cfg.get("managed",[])) | set(cfg["always"])
    for rule in cfg["rules"]:
        expected.update(rule.get("required",[]))
    for name in sorted(expected-set(names)):
        rows.append(dict(name=name, location="-",managed=False,errors=["missing"],warnings=[]))
    for r in rows:
        if r["name"] in cfg.get("managed",[]) and not r["managed"]:
            r["errors"].append("wrong source")
    return rows


def project_key(cfg, key):
    return cfg.get("aliases",{}).get(key.casefold(),key.casefold())


def route(cfg, rows, projects, intent=""):
    keys = list(dict.fromkeys(project_key(cfg,p) for p in projects))
    required = list(cfg["always"])
    optional = []
    for rule in cfg["rules"]:
        if rule.get("projects") and not set(keys).intersection(rule["projects"]):
            continue
        if rule.get("terms") and not any(matches(intent,t) for t in rule["terms"]):
            continue
        required.extend(rule.get("required",[]))
        optional.extend(rule.get("recommend",[]))
    required = list(dict.fromkeys(required))
    optional = [s for s in dict.fromkeys(optional) if s not in required]
    ready = {r["name"] for r in rows if not r["errors"] and not r.get("manual")}
    return dict(projects=keys,required=required,recommended=[s for s in optional if s in ready],
                unavailable=[s for s in required+optional if s not in ready],
                blocked=any(s not in ready for s in required))


def summary(plan):
    return " | ".join(k+" "+", ".join(plan[k]) for k in ("required","recommended","unavailable") if plan[k])


def continuation(data,book):
    """Only reuse a recent explicit agent run in this exact session."""
    import time
    sid=data.get("session_id")
    if not sid or not (book["ROOT"]/"tasks.json").is_file():return False
    cutoff=time.time_ns()-12*3600*10**9
    with book["locked"]() as rows:
        candidates=[r for r in rows if r["state"]=="active"
                    and r.get("run",{}).get("session")==reliability["digest"](sid)
                    and r["run"].get("started",0)>=cutoff]
        return len(candidates)==1


def hook(cfg, rows, data):
    event = data.get("hook_event_name")
    if event=="Stop":
        return reliability["stop"](data,session_book,stats["record"])
    if event=="SessionStart":
        message = "For software implementation only, use dev skills resolve PROJECT 'short intent' and dev tasks. "+GUIDE
    elif event=="UserPromptSubmit":
        prompt = data.get("prompt","")[:6000]
        text=" ".join(prompt.casefold().split())
        if re.search(r"\b(?:do not|don't|don’t|never) (?:change|edit|modify|implement|write)|\bread[- ]only\b",text):
            return {}
        if re.match(r"^(?:why|what|where|when|who|how (?:did|do|does|can|could|would)|review|explain|inspect|diagnose|check whether)\b",text):
            return {}
        follow=bool(re.fullmatch(r"(?:(?:yes|yep|ok|okay|sure)[, ]+)?(?:go (?:ahead|with that)|do that|continue|proceed)[.!]?",text))
        if follow:
            if not continuation(data,session_book):return {}
            message=("Check dev tasks and dev context for the unique active task in this session. "
                     "Confirm the prior request matches before continuing. This hint grants no permission. "+GUIDE)
            return {"hookSpecificOutput":{"hookEventName":event,"additionalContext":message}}
        if not any(matches(prompt,w) for w in cfg["verbs"]+["make","change","update","remove","sort it out","adjust","rename","reduce","increase","javíts","módosítsd"]):
            return {}
        names = set(cfg.get("aliases",{}))
        for rule in cfg["rules"]:
            names.update(rule.get("projects",[]))
        keys = sorted(k for k in names if matches(prompt,k))
        plan = route(cfg,rows,keys,prompt)
        message = ("For implementation only, confirm the exact project and task first. "
                   "Inspect these local skills before editing: "+summary(plan)+". "+GUIDE)
    else:
        return {}
    return {"hookSpecificOutput":{"hookEventName":event,"additionalContext":message}}


def evaluate(cfg,rows):
    results = {}
    for case in cfg["cases"]:
        plan = route(cfg,rows,case["projects"],case.get("intent",""))
        chosen = plan["required"]+plan["recommended"]
        results[case["name"]] = (not plan["blocked"] and all(n in chosen for n in case["expect"])
                                and not set(case.get("exclude",[])).intersection(chosen))
    results["missing mandatory skill stops routing"] = route(cfg,[],["fixture"])["blocked"]
    results["read-only prompt stays quiet"] = not hook(cfg,rows,dict(hook_event_name="UserPromptSubmit",prompt="what time is it"))
    results["implementation gets guidance"] = bool(hook(cfg,rows,dict(hook_event_name="UserPromptSubmit",prompt=cfg["verbs"][0])))
    for text,expected in [("why did we fix it?",False),("Do not change code, review how to fix it",False),
                          ("make the header smaller",True),("please sort it out",True),("yep, go with that",False)]:
        results["prompt "+text]=bool(hook(cfg,rows,dict(hook_event_name="UserPromptSubmit",prompt=text)))==expected
    return results


def hook_config(cfg, install=False):
    home = Path.home()
    rel = cfg["hooks"]
    if rel not in (".codex/hooks.json",".claude/settings.json"):
        raise ValueError("Invalid hook destination")
    dest = home/rel
    if dest.resolve()!=dest or dest.is_symlink() or not dest.parent.is_dir():
        raise SystemExit("Review hook destination")
    if dest.exists() and (not dest.is_file() or dest.stat().st_uid!=os.getuid() or dest.stat().st_mode & 0o022):
        raise SystemExit("Review hook file permissions")
    old = dest.read_bytes() if dest.exists() else None
    content = json.loads(old) if old is not None else {}
    hooks = content.setdefault("hooks",{})
    pending = []
    cmd = '"$HOME/.local/bin/dev" skills hook'
    for event in ("SessionStart","UserPromptSubmit","Stop"):
        entries = hooks.setdefault(event,[])
        entry = {"hooks":[{"type":"command","command":cmd,"timeout":15 if event=="Stop" else 5}]}
        if entry in entries:continue
        if any(cmd in str(x) for x in entries):
            raise SystemExit("Review existing dev skills hook before changing settings")
        entries.append(entry)
        pending.append(event)
    if pending and install:
        if old is not None:
            backup = dest.with_name(dest.name+".before-dev-skills")
            if backup.exists():backup=dest.with_name(dest.name+".before-agent-stop")
            with backup.open("xb") as f:
                os.fchmod(f.fileno(),0o600)
                f.write(old)
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as out:
            out.write((json.dumps(content,indent=2)+"\n").encode())
        try:
            if (dest.read_bytes() if dest.exists() else None)!=old or dest.is_symlink():
                raise SystemExit("Settings changed. Retry.")
            os.replace(out.name,dest)
        finally:
            Path(out.name).unlink(missing_ok=True)
    return dict(configured=not pending or install,added=pending if install else [],
                pending=[] if install else pending,trust="Review in the agent separately")


def command(args,cfg,rows):
    p = argparse.ArgumentParser(prog="dev skills",allow_abbrev=False)
    p.add_argument("action",nargs="?",default="list",choices=["list","doctor","resolve","coverage","test","hook","hooks","usage","read","gaps","suggest","eval","reliability"])
    p.add_argument("project",nargs="?")
    p.add_argument("intent",nargs="?",default="")
    p.add_argument("-p","--also",action="append",default=[])
    p.add_argument("--json",action="store_true")
    p.add_argument("--model",action="store_true",help="also run fictional scenarios with local Ollama (eval only)")
    a = p.parse_args(args)
    if a.model and a.action!="eval":p.error("--model requires eval")
    if a.action=="read":
        selected=[r for r in rows if r["name"]==a.project and not r["errors"]]
        if len(selected)!=1:p.error("Choose one installed name from dev skills doctor")
        r=selected[0]
        if r.get("manual"):p.error("Use the agent's explicit manual skill command")
        f=Path.home()/r["location"]/r["folder"]/"SKILL.md"
        if not f.resolve().is_relative_to(Path.home()):p.error("Invalid skill path")
        print("Source",f)
        print(f.read_text(),end="")
        stats["record"]([("read",a.project)])
        return
    if a.action=="hook":
        event=json.loads(sys.stdin.read(1000000))
        result=hook(cfg,rows,event)
        kind={"SessionStart":"session","UserPromptSubmit":"hint" if result else "quiet","Stop":"stop"}.get(event.get("hook_event_name"))
        if kind and event.get("session_id"):
            stats["record"]([("hook_"+kind,"@hooks")])
            try:stats["trace"](kind,event["session_id"])
            except (OSError,ValueError,TypeError,KeyError):pass
        print(json.dumps(result))
        return
    failed = False
    if a.action=="reliability":
        counts=stats["counters"]()
        data={"latest_runs":reliability["report"](session_book),
              "stop_events_30d":{k[1:]:v for k,v in counts.items() if k in ("@codex","@claude")}}
        data["hook_calls_30d"]=counts.get("@hooks",{})
        data["sessions_30d"]=stats["evidence_summary"](stats["trace"](None),session_book)
        lines=["Observed same-session evidence (30 days)  "+str(data["sessions_30d"]), "Hook calls (30 days)  "+str(data["hook_calls_30d"]), "Latest agent run per task  "+str({k:dict(v) for k,v in data["latest_runs"].items()}),
               "Observed stop events (30 days)  "+str(data["stop_events_30d"]),
               "Saved evidence only. Recheck current changes with dev context ID --guard."]
    elif a.action=="usage":
        data=stats["counters"]()
        lines=["Last 30 days · launcher events only"]
        lines.extend(k+"  "+"  ".join(f"{e}={n}" for e,n in sorted(v.items())) for k,v in sorted(data.items()))
        if not data:lines.append("No recorded events.")
    elif a.action=="suggest":
        data=stats["advice"](rows,stats["counters"]())
        lines=data or ["No action suggested by current counters."]
    elif a.action=="eval":
        data={"tasks":stats["evidence"](),"routing":evaluate(cfg,rows),"agent_runs":reliability["report"](session_book)}
        failed=not all(data["routing"].values())
        lines=["Saved evidence  "+str(data["tasks"]), "Offline routing  "+str(sum(data["routing"].values()))+"/"+str(len(data["routing"]))]
        lines.append("Agent runs  "+str({k:dict(v) for k,v in data["agent_runs"].items()}))
        if a.model:
            try:results=stats["benchmark"](GUIDE)
            except (OSError,ValueError,KeyError,TypeError):
                raise SystemExit("Local evaluation unavailable. Check Ollama and qwen3:14b. No cloud fallback.")
            data["model"]=results
            for case,r in results.items():
                failed |= not r["passed"]
                lines.append(case+(" PASS" if r["first_try"] else " RECOVERED" if r["passed"] else " FAIL  "+str(r["observed"]))+"  refused="+str(r["rejected"]))
            stats["record"]([("model_pass" if r["passed"] else "model_fail","@workflow") for r in results.values()])
    elif a.action=="hooks":
        if a.project not in (None,"install"):p.error("Use hooks or hooks install")
        data = hook_config(cfg,a.project=="install")
        lines = [str(data)]
    elif a.action=="resolve":
        if not a.project:p.error("provide PROJECT and optionally a quoted intent")
        data = route(cfg,rows,[a.project]+a.also,a.intent)
        stats["resolved"](cfg,data)
        failed = data["blocked"]
        lines = ["Projects  "+", ".join(data["projects"]),summary(data),GUIDE]
    elif a.action=="test":
        data = evaluate(cfg,rows)
        failed = not all(data.values())
        lines = [("PASS " if ok else "FAIL ")+k for k,ok in data.items()]
    elif a.action in ("coverage","gaps"):
        result = subprocess.run([str(Path.home()/".local/bin/dev"),"agents","--json"],
                                capture_output=True,text=True,timeout=100)
        if result.returncode not in (0,1) or not result.stdout.strip():
            raise SystemExit("Cannot read project audit. Check dev agents.")
        data = []
        for item in json.loads(result.stdout):
            name = item["name"]
            if name.startswith("skill/"):continue
            plan = route(cfg,rows,[name])
            data.append(dict(name=name,issues=item["issues"],route=plan))
        failed = not data or any(r["issues"] or r["route"]["blocked"] for r in data)
        if a.action=="gaps":
            data=[r for r in data if r["issues"] or r["route"]["unavailable"] or
                  (r["route"]["required"]==cfg["always"] and not r["route"]["recommended"])]
        lines = [r["name"]+"  "+summary(r["route"])+("  [review project]" if r["issues"] else "") for r in data]
    else:
        data = rows
        failed = a.action=="doctor" and any(r["errors"] for r in rows)
        lines = [r["name"]+"  "+("managed" if r["managed"] else "external")+"  "+r["location"]+
                 ("  manual" if r.get("manual") else "")+"  "+", ".join(r["errors"]+r["warnings"]) for r in rows]
        lines.append(f"{len(rows)} entries, {sum(bool(r['errors']) for r in rows)} errors, {sum(bool(r['warnings']) for r in rows)} warnings")
    print(json.dumps(data) if a.json else "\n".join(lines))
    if failed:raise SystemExit(1)


def dispatch(argv, root, original):
    agent = argv[:1] in (["start"],["resume"]) and "--agent" in argv
    if not agent and argv[:1] not in (["context"],["skills"]):
        return original()
    cfg = json.loads((root/"skill-routes.json").read_text())
    rows = inventory(cfg,Path.home().resolve(),root)
    if argv[0]=="skills":
        return command(argv[1:],cfg,rows)
    with contextlib.redirect_stdout(io.StringIO()) as buf:
        try:
            result = original()
        except SystemExit as exc:
            if exc.code not in (None,0):
                if argv[0]=="context" and "--guard" in argv:stats["record"]([("guard_fail","@workflow")])
                print(buf.getvalue(),file=sys.stderr,end="")
                raise
            result = None
    content = buf.getvalue()
    if agent and content.strip().startswith("{"):
        data = json.loads(content)
        def projects(d):
            if isinstance(d,dict):
                for k,v in d.items():
                    if k in ("project","name","repo") and isinstance(v,str):
                        yield v
                    elif k in ("projects","repos","roots","repositories") and isinstance(v,list):
                        yield from (x for x in v if isinstance(x,str))
                    yield from projects(v)
            elif isinstance(d,list):
                for v in d:yield from projects(v)
        data["skill_plan"] = route(cfg,rows,list(projects(data)))
        if "--dry-run" not in argv:stats["resolved"](cfg,data["skill_plan"])
        data["safeguards"] = GUIDE
        print(json.dumps(data))
    else:
        print(content,end="")
        if argv[0]=="context" and "## Workspace" in content:
            if "--guard" in argv:stats["record"]([("guard_pass","@workflow")])
            keys = re.findall(r"^    Project  (.+)$",content,re.M)
            print("\nSkill plan  "+summary(route(cfg,rows,keys))+"\n"+GUIDE)
    return result
