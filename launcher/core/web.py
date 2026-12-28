"""Open reviewed project references via macOS and the current login's Zen."""
import argparse
from pathlib import Path
import plistlib
import re
import subprocess as sp
from urllib.parse import unquote, urlsplit

APP = Path("/Applications/Zen.app")


def installed():
    try:
        with (APP/"Contents/Info.plist").open("rb") as f:
            return plistlib.load(f).get("CFBundleIdentifier") == "app.zen-browser.zen"
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def validate(url):
    try:
        if not isinstance(url,str) or not url or len(url)>1024:
            raise ValueError()
        parsed=urlsplit(url)
        if (parsed.scheme!="https" or not parsed.hostname or parsed.port not in (443,None)
                or not re.fullmatch(r"[a-zA-Z0-9._-]+(?::443)?",parsed.netloc)
                or any(c.isspace() or not c.isprintable() for c in url)
                or any(c in url for c in "?#\\")
                or not unquote(url).isprintable()):
            raise ValueError()
        return url
    except ValueError:
        raise SystemExit("Use plain HTTPS links without sign-in data, query strings or fragments.")


def links(row):
    saved=row.get("links",[])
    if not isinstance(saved,list):
        raise SystemExit("Check the saved task link list.")
    return list(dict.fromkeys(([row["url"]] if row.get("url") else [])+saved))


def plan(row, entries, preview=None, only=None):
    urls={}
    for kind,url in [*entries,*(("links",url) for url in links(row))]:
        if only in (None,kind):
            urls.setdefault(validate(url),kind)
    if preview is not None and only in (None,"preview"):
        if type(preview) is not int or not 1024<=preview<=65535:
            raise SystemExit("Unexpected preview port.")
        urls[f"http://localhost:{preview}/"]="preview"
    return urls


def launch(urls,dry=False):
    for url,kind in urls.items():
        print("Zen",kind,url,flush=True)
    if not urls:
        print("No matching tabs. Save a task link with dev web --add URL.")
        return
    if dry:return
    if not installed():raise SystemExit("Zen is missing from /Applications or has an unexpected app ID.")
    try:
        sp.run(["/usr/bin/open","-g","-a",str(APP),*urls],check=True,capture_output=True,timeout=15)
    except (OSError,sp.SubprocessError):
        raise SystemExit("Zen could not open the links. Check this login's desktop session.")


def optional(row, entries, preview=None, dry=False):
    try:
        launch(plan(row,entries,preview),dry)
    except SystemExit as exc:
        if dry:raise
        print("Skipped browser step.",exc,flush=True)


def command(args, book, resolve, sensitive):
    p=argparse.ArgumentParser(prog="dev web",description="Open task tabs in Zen. Use --dry-run to inspect destinations.")
    p.add_argument("id",nargs="?",help="task ID (default latest unfinished)")
    p.add_argument("-p","--project",action="append",help="project without a task, repeatable")
    p.add_argument("--dry-run","--list",action="store_true",help="preview without opening or saving")
    p.add_argument("--only",choices=("repo","links","ticket"))
    edits=p.add_mutually_exclusive_group()
    edits.add_argument("--add",action="append",metavar="URL")
    edits.add_argument("--remove",metavar="URL")
    a=p.parse_args(args)
    if a.project and (a.id or a.add or a.remove):p.error("Use a saved task for link edits.")
    if a.only and (a.add or a.remove):p.error("Use --only when opening links.")
    if a.project:
        row={}
    else:
        with book["locked"]() as rows:
            row=book["select"](rows,a.id)
            if a.add or a.remove:
                saved=links(row)
                for url in a.add or []:
                    validate(url)
                    if sensitive(unquote(url)):p.error("Review this link for private values.")
                    if url not in saved:saved.append(url)
                if a.remove:
                    if a.remove not in saved:p.error("Link not found in the selected task.")
                    saved.remove(a.remove)
                if len(saved)>12:p.error("Limit each task to 12 references.")
                if not a.dry_run:
                    if a.remove==row.get("url"):row.pop("url",None)
                    row["links"]=[url for url in saved if url!=row.get("url")]
                print(row["id"],len(saved),"links", "(preview)" if a.dry_run else "saved")
                return
    entries=[] if a.only=="links" else resolve(row,a.project)
    launch(plan(row,entries,only=a.only),a.dry_run)
