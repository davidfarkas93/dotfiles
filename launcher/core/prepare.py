"""Prepare locked dependencies in a private per-checkout cache. No repository code is run."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess as sp
import tempfile

LOCKS={"npm":("package-lock.json","package.json"),"uv":("uv.lock","pyproject.toml"),
       "cargo":("Cargo.lock","Cargo.toml"),"poetry":("poetry.lock","pyproject.toml")}


def private(p):
    if p.resolve()!=p or p.is_symlink():raise SystemExit("Unexpected cache link")
    p.mkdir(parents=True,mode=0o700,exist_ok=True)
    if p.stat().st_uid!=os.getuid() or p.stat().st_mode & 0o077:raise SystemExit("Check cache permissions")
    return p


def checked(p):
    if p.resolve()!=p or not p.is_file() or p.stat().st_size>16*1024*1024:
        raise SystemExit("Review linked, missing or oversized dependency inputs")
    return p.read_bytes()


def fingerprint(root,kind,version):
    data=hashlib.sha256()
    for name in (*LOCKS[kind],".python-version",".node-version","mise.toml",".mise.toml"):
        f=root/name
        if name in LOCKS[kind] or f.exists() or f.is_symlink():
            data.update(name.encode()+b"\0"+checked(f)+b"\0")
    data.update(repr((kind,version,platform.machine(),platform.system())).encode())
    return data.hexdigest()


def build(root,kind,folder,online):
    inputs=private(folder/"inputs")
    for n in LOCKS[kind]:(inputs/n).write_bytes(checked(root/n))
    if kind=="npm":
        package=json.loads((inputs/"package.json").read_bytes())
        if package.get("workspaces"):raise SystemExit("Review npm workspace setup manually")
        lock=json.loads((inputs/"package-lock.json").read_bytes())
        if "packages" not in lock:raise SystemExit("Use a modern npm lockfile")
        for entry in lock["packages"].values():
            if entry.get("link") or (entry.get("resolved") and not entry["resolved"].startswith("https://")):
                raise SystemExit("Review linked or non-registry dependencies")
        cmd=["npm","ci","--ignore-scripts","--no-audit","--no-fund"]+([] if online else ["--offline"])
        target=inputs/"node_modules"
    else:
        cmd=["uv","sync","--locked","--no-install-project","--no-build","--no-config","--no-python-downloads"]
        if not online:cmd.append("--offline")
        target=inputs/".venv"
    env=dict(os.environ)
    for k in ("VIRTUAL_ENV","UV_PROJECT_ENVIRONMENT","UV_PROJECT","UV_WORKING_DIRECTORY","PYTHONPATH","NODE_OPTIONS","npm_config_prefix"):
        env.pop(k,None)
    sp.run(cmd,cwd=inputs,env=env,check=True,timeout=240,stdin=sp.DEVNULL,stdout=sp.DEVNULL)
    if kind=="npm" and not target.exists():target.mkdir()
    if not target.is_dir() or target.resolve()!=target:raise SystemExit("Environment build incomplete")
    if kind=="uv" and not os.access(target/"bin/python",os.X_OK):raise SystemExit("No usable Python interpreter")
    return target


def prepare(root,action="plan",online=False):
    root=Path(root)
    if root.resolve()!=root or not root.is_relative_to(Path.home()) or root.stat().st_uid!=os.getuid():
        raise SystemExit("Unexpected checkout")
    if action not in ("plan","apply","enable","disable","auto"):raise SystemExit("Unknown preparation action")
    state=Path.home()/".local/state/dev-environments"/hashlib.sha256(str(root).encode()).hexdigest()
    marker=state/"auto"
    if state.resolve()!=state or marker.is_symlink():raise SystemExit("Unsafe preparation state")
    if action=="auto" and not marker.exists():return "manual"
    kinds=[k for k,files in LOCKS.items() if (root/files[0]).exists()]
    if action=="disable":
        if marker.is_file():marker.unlink()
        return "automatic preparation disabled · retained cache"
    if len(kinds)!=1 or kinds[0] not in ("uv","npm"):
        if action=="plan":return "manual · "+(", ".join(kinds) or "no supported lockfile")
        raise SystemExit("Manual setup required for this lockfile set")
    kind=kinds[0]
    name="node_modules" if kind=="npm" else ".venv"
    live=root/name
    if live.is_symlink():
        prior=live.resolve()
        if not prior.is_relative_to(state) or prior.name!=name or prior.parent.name!="inputs":
            raise SystemExit("Unmanaged link preserved")
    elif live.exists():
        if action=="plan":return kind+" · existing unmanaged directory preserved"
        raise SystemExit("Existing directory preserved. Review it before enrolling.")
    if action=="plan":return kind+" · "+("automatic offline" if marker.is_file() else "manual")+" · "+name
    if sp.run(["git","-C",str(root),"check-ignore","-q","--",name]).returncode:
        raise SystemExit("Generated path must be Git ignored before preparation")
    if sp.check_output(["git","-C",str(root),"ls-files","--",name]).strip():
        raise SystemExit("Tracked dependency path preserved")
    private(state)
    fd=os.open(state,os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        start=os.readlink(live) if live.is_symlink() else None
        version=[sp.check_output([exe,"--version"],cwd=state,timeout=10).strip()
                 for exe in (("node","npm") if kind=="npm" else ("uv","python3"))]
        key=fingerprint(root,kind,version)
        pointer=state/key
        reused=pointer.is_file()
        if reused:
            folder=state/checked(pointer).decode()
            if folder.parent!=state or folder.resolve()!=folder:raise SystemExit("Review cache entry")
            target=folder/"inputs"/name
            if target.resolve()!=target or not target.is_dir():raise SystemExit("Incomplete cache entry")
            if kind=="uv" and not os.access(target/"bin/python",os.X_OK):raise SystemExit("Cached interpreter missing")
        else:
            folder=Path(tempfile.mkdtemp(dir=state,prefix="build-"))
            try:
                target=build(root,kind,folder,online and action!="auto")
                if fingerprint(root,kind,version)!=key:raise SystemExit("Inputs changed during preparation")
                with pointer.open("x") as f:f.write(folder.name)
            except BaseException:
                shutil.rmtree(folder)
                raise
        if fingerprint(root,kind,version)!=key:raise SystemExit("Lockfile changed. Retry.")
        if start is None:
            live.symlink_to(target,target_is_directory=True)
        elif live.is_symlink() and os.readlink(live)==start and live.resolve().is_relative_to(state):
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                link=Path(tmp)/name
                link.symlink_to(target,target_is_directory=True)
                os.replace(link,live)
        else:raise SystemExit("Checkout changed during preparation")
        if action=="enable":marker.touch(mode=0o600)
        return ("reused" if reused else "prepared")+" · "+kind+" · "+key[:12]
    finally:os.close(fd)


def invoke(root,action,online=False):
    try:
        result=prepare(root,action,online)
        if action!="auto" or result!="manual":print(result)
    except (OSError,ValueError,TypeError,KeyError,sp.SubprocessError,SystemExit) as exc:
        reason=str(exc) if isinstance(exc,SystemExit) else type(exc).__name__+" · check runtime, lock and local package cache"
        if action=="auto":
            import sys
            print("Automatic preparation deferred · "+reason,file=sys.stderr)
        else:raise SystemExit(reason)
