"""devpit command line.

Every side effect lives here or below - the GUI is a renderer and never shells out
itself. That keeps actions auditable, testable without a compositor, usable over
SSH, and drivable by an agent.
"""
from __future__ import annotations
import argparse
import json
import shutil
import sys
from pathlib import Path

from . import config as cfg_mod
from . import cockpit as cockpit_mod
from . import notes as notes_mod
from . import repos as repos_mod
from . import actions as actions_mod
from . import monitor as monitor_mod
from . import sizes as sizes_mod
from . import agents as agents_mod
from . import ai as ai_mod
from . import models as models_mod
from . import repomode as repo_mod
from . import server as server_mod

C = {"reset": "\033[0m", "dim": "\033[2m", "bold": "\033[1m",
     "red": "\033[31m", "green": "\033[32m", "yellow": "\033[33m",
     "blue": "\033[34m", "cyan": "\033[36m"}


def paint(s: str, colour: str) -> str:
    if not sys.stdout.isatty():
        return s
    return f"{C.get(colour, '')}{s}{C['reset']}"


FLAG_COLOUR = {
    "unpushed-stale": "yellow", "dirty-stale": "yellow", "stash-pile": "yellow",
    "detached": "red", "conflicted": "red", "no-remote": "dim",
}


def cmd_repos(args) -> int:
    cfg = cfg_mod.load()
    data = repos_mod.scan(cfg)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    for r in data["repos"]:
        if r.get("error"):
            print(f"  {paint(r['name'], 'red'):<28} {r['error']}")
            continue
        dirty = r["dirty"] + r["staged"] + r["untracked"]
        bits = []
        if dirty:
            bits.append(paint(f"{dirty}~", "yellow"))
        if r["ahead"]:
            bits.append(paint(f"{r['ahead']}^", "cyan"))
        if r["behind"]:
            bits.append(paint(f"{r['behind']}v", "blue"))
        if r["stashes"]:
            bits.append(paint(f"{r['stashes']}s", "dim"))
        flags = " ".join(paint(f, FLAG_COLOUR.get(f, "dim")) for f in r["flags"])
        print(f"  {paint(r['name'], 'bold'):<26} {(r.get('branch') or '?')[:26]:<28}"
              f"{' '.join(bits):<26} {flags}")
    print(f"\n  {len(data['repos'])} repos, {data['duration_ms']} ms")
    return 0


def _mb(n: int) -> str:
    return f"{n/1024:.1f}G" if n >= 1024 else f"{n}M"


def cmd_size(args) -> int:
    cfg = cfg_mod.load()
    paths = repos_mod.discover(cfg)
    if args.repo:
        paths = [p for p in paths if p.name == args.repo or str(p) == args.repo]
        if not paths:
            print(f"devpit: no repo named {args.repo}", file=sys.stderr)
            return 1
    data = sizes_mod.scan(paths, cfg, rescan=args.rescan)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0

    rows = sorted(data["sizes"].values(), key=lambda v: v["total_mb"], reverse=True)
    for v in rows:
        name = Path(v.get("path", "?")).name
        eaters = "  ".join(
            paint(f"{e['name']} {_mb(e['mb'])}", "yellow" if e["known"] else "dim")
            for e in v["eaters"][:3])
        recl = paint(f"  {_mb(v['reclaimable_mb'])} reclaimable", "cyan") if v["reclaimable_mb"] else ""
        print(f"  {paint(name, 'bold'):<26} {_mb(v['total_mb']):>8}   {eaters}{recl}")
    total = sum(v["total_mb"] for v in rows)
    recl = sum(v["reclaimable_mb"] for v in rows)
    print(f"\n  {len(rows)} repos, {_mb(total)} total, {paint(_mb(recl) + ' reclaimable', 'cyan')}"
          f"  ({data['measured']} measured, {data['from_cache']} cached, {data['duration_ms']} ms)")
    return 0


def cmd_monitor(args) -> int:
    cfg = cfg_mod.load()
    data = monitor_mod.scan(cfg)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0

    d = data["docker"]
    print(paint("  containers", "bold"))
    if not d.get("available"):
        print(paint(f"    unavailable: {d.get('reason', 'docker not usable')}", "red"))
    elif not d["containers"]:
        print(paint("    none", "dim"))
    else:
        for c in d["containers"]:
            colour = "green" if c["state"] == "running" else "dim"
            tag = paint("reclaimable", "cyan") if c["reclaimable"] else ""
            print(f"    {paint(c['state'][:7], colour):<16} {c['name'][:24]:<26}"
                  f"{c['image'][:30]:<32} {tag}")

    if d.get("available"):
        dang = [i for i in d["images"] if i["dangling"]]
        print(paint(f"\n  images ({len(d['images'])})", "bold"))
        for i in d["images"][:8]:
            name = "<dangling>" if i["dangling"] else f"{i['repo']}:{i['tag']}"
            print(f"    {name[:44]:<46} {i['size']:>10}"
                  f" {paint('reclaimable', 'cyan') if i['reclaimable'] else ''}")
        print(paint(f"\n  volumes ({len(d['volumes'])})", "bold"))
        for v in d["volumes"][:8]:
            print(f"    {v['name'][:30]:<32} {paint(v['path'], 'dim')}")
        if d.get("usage"):
            bits = "  ".join(f"{k.replace('_',' ')} {v['size']}"
                             f"{paint(' (' + v['reclaimable'] + ' free-able)', 'cyan') if v.get('reclaimable') else ''}"
                             for k, v in d["usage"].items())
            print(f"\n  {paint('docker disk', 'bold')}  {bits}")

    print(paint("\n  virtualenvs", "bold"))
    if not data["venvs"]:
        print(paint("    none", "dim"))
    for v in data["venvs"]:
        flags = []
        if v["orphaned"]:
            flags.append(paint("orphaned", "red"))
        if v["stale"]:
            flags.append(paint("stale", "yellow"))
        print(f"    {v['project'][:20]:<22} python {v['python']:<9} {_mb(v['mb']):>7}"
              f"  {v['stale_days']}d  {' '.join(flags)}")
        print(f"      {paint(v['path'], 'dim')}")

    if data["units_failed"]:
        print(paint("\n  failed units", "bold"))
        for u in data["units_failed"]:
            print(f"    {paint(u['unit'], 'red')}  {u['description']}")

    interesting = [p for p in data["ports"] if p["interesting"]]
    hidden = len(data["ports"]) - len(interesting)
    print(paint("\n  listening ports", "bold"))
    shown = data["ports"] if args.all_ports else interesting
    if not shown:
        print(paint("    none worth showing", "dim"))
    for p in shown:
        print(f"    {p['port']:<8} {p['addr'][:22]:<24} {p['proc'][:18]:<20}"
              f" {paint('noise', 'dim') if p['noise'] else ''}")
    if hidden and not args.all_ports:
        print(paint(f"    … {hidden} loopback/editor sockets hidden (--all-ports)", "dim"))

    for e in data["errors"]:
        print(paint(f"\n  {e['source']}: {e['message']}", "red"))
    print(f"\n  {data['duration_ms']} ms")
    return 0


def cmd_do(args) -> int:
    cfg = cfg_mod.load()
    if args.action == "list":
        for name, desc in actions_mod.ACTIONS.items():
            print(f"  {paint(name, 'bold'):<28} {desc}")
        return 0
    try:
        plan = actions_mod.plan_for(args.action, args.target or "", cfg)
    except actions_mod.ActionError as e:
        print(paint(f"  {e}", "red"), file=sys.stderr)
        return 1

    if args.json:
        # JSON output is only JSON: the preview without --yes, else the result.
        if not args.yes:
            print(json.dumps(plan, indent=2))
            return 0
        try:
            print(json.dumps(actions_mod.execute(plan, cfg), indent=2))
        except actions_mod.ActionError as e:
            print(json.dumps({"ok": False, "error": str(e)}))
            return 1
        return 0

    # Preview. Nothing has happened yet.
    print(f"  {paint(plan['action'], 'bold')}  {plan['target']}")
    print(f"    {plan['detail']}")
    for w in plan["warnings"]:
        print(paint(f"    ! {w}", "yellow"))

    if not args.yes:
        if plan["destructive"]:
            print(paint("\n  nothing done. re-run with --yes to go ahead.", "cyan"))
        else:
            print(paint("\n  nothing done. re-run with --yes.", "cyan"))
        return 0

    try:
        result = actions_mod.execute(plan, cfg)
    except actions_mod.ActionError as e:
        print(paint(f"    failed: {e}", "red"), file=sys.stderr)
        return 1
    print(paint(f"    {result['message']}", "green"))
    return 0


def cmd_note(args) -> int:
    cfg = cfg_mod.load()
    found = notes_mod.resolve(args.repo, cfg)
    if not found:
        target = args.repo or "the current directory"
        print(f"devpit: no repo found for {target}", file=sys.stderr)
        return 1
    path, rid = found

    if args.action == "add":
        p = notes_mod.add(rid, " ".join(args.message), path.name, cfg)
        if not args.json:
            print(f"  noted in {path.name}  ({p})")
        return 0

    if args.action == "edit":
        return notes_mod.edit(rid, path.name, cfg)

    if args.action == "pin":
        notes_mod.set_pinned(rid, " ".join(args.message), path.name, cfg)
        if not args.json:
            print(f"  pinned context updated for {path.name}")
        return 0

    text = notes_mod.read(rid, path.name, cfg)
    if args.json:
        print(json.dumps({"repo": path.name, "id": rid,
                          "path": str(notes_mod.path_for(rid, cfg)),
                          "raw": text, **notes_mod.parse(text)}, indent=2))
        return 0
    parsed = notes_mod.parse(text)
    print(f"  {paint(path.name, 'bold')}  {paint(str(notes_mod.path_for(rid, cfg)), 'dim')}")
    if parsed["pinned"]:
        print(f"\n  {paint('pinned', 'cyan')}")
        for line in parsed["pinned"].splitlines():
            print(f"    {line}")
    if parsed["entries"]:
        print(f"\n  {paint('log', 'cyan')}")
        for e in parsed["entries"][: args.limit]:
            print(f"    {e}")
        if len(parsed["entries"]) > args.limit:
            print(paint(f"    … {len(parsed['entries']) - args.limit} older", "dim"))
    if not parsed["pinned"] and not parsed["entries"]:
        print(paint("\n  no notes yet - devpit note add \"…\"", "dim"))
    return 0


def cmd_cockpit(args) -> int:
    cfg = cfg_mod.load()
    try:
        if args.action == "list":
            data = cockpit_mod.listing(cfg)
        elif args.action == "candidates":
            data = cockpit_mod.candidates(cfg)
        elif args.action == "add":
            data = cockpit_mod.add(args.repo, cfg)
        elif args.action == "remove":
            if not args.repo:
                raise cockpit_mod.CockpitError("name the repo whose cockpit to remove")
            data = cockpit_mod.remove(args.repo, cfg)
        elif args.action == "spec":
            if not args.repo:
                raise cockpit_mod.CockpitError("name the repo")
            data = cockpit_mod.spec(args.repo, cfg)
        else:  # urls
            if not args.repo:
                raise cockpit_mod.CockpitError("name the repo")
            data = cockpit_mod.set_urls(args.repo, args.urls, cfg)
    except cockpit_mod.CockpitError as e:
        if args.json:
            print(json.dumps({"error": str(e)}))
        else:
            print(paint(f"  {e}", "red"), file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    if args.action == "list":
        if not data["cockpits"]:
            print(paint("  no cockpits yet - devpit cockpit add <repo>", "dim"))
        for c in data["cockpits"]:
            if not c["exists"]:
                print(f"  {paint(c['name'], 'red'):<26} missing  {paint(c['path'], 'dim')}")
                continue
            g = c["git"]
            dirty = (g["dirty"] or 0) + (g["staged"] or 0) + (g["untracked"] or 0)
            state = paint(f"{dirty}~", "yellow") if dirty else paint("clean", "green")
            print(f"  {paint(c['name'], 'bold'):<26} {(g['branch'] or '?')[:24]:<26} {state}")
    elif args.action == "candidates":
        for c in data["candidates"]:
            print(f"  {paint(c['name'], 'bold'):<26} {paint(c['path'], 'dim')}")
    elif args.action == "add":
        c = data["cockpit"]
        print(f"  {'added' if data['added'] else 'already has a cockpit:'} {c['name']}")
    elif args.action == "remove":
        print(f"  removed the cockpit for {data['removed']['name']} (the repo itself is untouched)")
    elif args.action == "spec":
        for item in data["launch"]:
            print("  " + " ".join(item["cmd"]))
    else:
        print(f"  {len(data['cockpit']['urls'])} urls for {data['cockpit']['name']}")
    return 0


def _fail(args, message: str) -> int:
    if getattr(args, "json", False):
        print(json.dumps({"error": message}))
    else:
        print(paint(f"  {message}", "red"), file=sys.stderr)
    return 1


def _progress(name: str, have: int, size: int) -> None:
    if sys.stderr.isatty():
        print(f"\r  {name}  {have / 1e9:5.1f} of {size / 1e9:.1f} GB", end="", file=sys.stderr, flush=True)


def cmd_model(args) -> int:
    cfg = cfg_mod.load()
    try:
        if args.action == "list":
            data = {"models": models_mod.installed(cfg), "store": str(models_mod.llm_dir(cfg)),
                    "budget_gb": models_mod.budget_gb()}
            if args.json:
                print(json.dumps(data, indent=2))
                return 0
            for m in data["models"]:
                print(f"  {paint(m['name'], 'bold'):<40} {m['gb']:>5} GB{'  images' if m['mmproj'] else ''}")
            if not data["models"]:
                print(paint("  none yet - devpit model add <owner/model-GGUF>", "dim"))
            print(paint(f"\n  {data['store']}  (this machine runs files up to about {data['budget_gb']} GB)", "dim"))
            return 0
        if not args.target:
            return _fail(args, "name a model" if args.action == "remove" else "name a repo: owner/model-GGUF")
        if args.action == "add":
            todo = models_mod.plan(args.target, cfg, args.quant, args.name)
            if not args.json:
                print(f"  {paint(todo['name'], 'bold')}  {todo['gb']} GB into {todo['folder']}")
            done = models_mod.add(todo, None if args.json else _progress)
            ai_mod.models_changed(cfg)
            print(json.dumps(done) if args.json else paint(f"\n  ready: {done['name']}", "green"))
            return 0
        # remove
        hit = next((m for m in models_mod.installed(cfg) if m["name"] == args.target), None)
        if not hit:
            return _fail(args, f"no model called {args.target}")
        if not args.yes:
            print(json.dumps(hit) if args.json else
                  f"  would delete {hit['name']} ({hit['gb']} GB). re-run with --yes.")
            return 0
        done = models_mod.remove(args.target, cfg)
        ai_mod.models_changed(cfg)
        print(json.dumps(done) if args.json else paint(f"  removed {done['removed']}", "green"))
        return 0
    except (models_mod.ModelError, server_mod.ServerError, ai_mod.AgentError) as e:
        return _fail(args, str(e))


def cmd_server(args) -> int:
    cfg = cfg_mod.load()
    try:
        if args.action == "start":
            server_mod.start(cfg)
        elif args.action == "stop":
            server_mod.stop()
        elif args.action == "unload":
            server_mod.unload(cfg)
    except server_mod.ServerError as e:
        return _fail(args, str(e))
    data = server_mod.status(cfg)
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    state = paint("running", "green") if data["running"] else paint("stopped", "dim")
    print(f"  server   {state}  {data['url'] if data['running'] else ''}")
    if data["running"]:
        print(f"  loaded   {', '.join(data['loaded']) or 'nothing'}  ({data['memory_gb']} GB)")
    gpu = data["gpu"]
    if gpu:
        print(f"  GPU      {gpu['used_mib']} of {gpu['total_mib']} MiB, {gpu['temp_c']} C")
    print(f"  RAM      {data['ram_free_gb']} GB free")
    return 0


def cmd_ui(args) -> int:
    from . import tui                      # curses is only needed here
    return tui.main()


def cmd_run(args) -> int:
    cfg = cfg_mod.load()
    try:
        repo_mod.run(args.repo, args.command, cfg)
    except (cockpit_mod.CockpitError, OSError) as e:
        return _fail(args, str(e))
    return 0


def cmd_open(args) -> int:
    cfg = cfg_mod.load()
    try:
        data = repo_mod.open_repo(args.repo, cfg)
    except (cockpit_mod.CockpitError, OSError) as e:
        return _fail(args, str(e))
    if args.json:
        print(json.dumps(data))
    elif data["already_open"]:
        print(f"  {data['repo']} is already open")
    else:
        print(f"  {paint(data['repo'], 'bold')}  started {', '.join(data['started'])}")
    return 0


def cmd_close(args) -> int:
    cfg = cfg_mod.load()
    try:
        data = repo_mod.close_repo(args.repo, cfg, force=args.force)
    except (cockpit_mod.CockpitError, OSError) as e:
        return _fail(args, str(e))
    if args.json:
        print(json.dumps(data))
    elif data["closed"] == "handed off":
        print(f"  closing {data['repo']}")
    elif data["closed"]:
        print(paint(f"  closed {data['repo']}", "green"))
    else:
        print(paint(f"  {data['repo']} is still open: {'; '.join(data['left'][:4])}", "yellow"))
        if data.get("running"):
            print(f"  still running there: {', '.join(data['running'][:8])}")
        print(paint("  answer the window, or re-run with --force", "dim"))
    return 0 if data["closed"] else 1


def cmd_status(args) -> int:
    cfg = cfg_mod.load()
    try:
        data = repo_mod.status(cfg)
        data["server"] = server_mod.status(cfg)
    except cockpit_mod.CockpitError as e:
        return _fail(args, str(e))
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    for r in data["repos"]:
        state = paint(f"open  {r['windows']} windows  {_mb(r['ram_mb'])}", "green") if r["open"] else paint("closed", "dim")
        print(f"  {paint(r['name'], 'bold'):<28} {state}")
    if not data["repos"]:
        print(paint("  no repos in repo mode yet - devpit open <repo>", "dim"))
    srv = data["server"]
    print(f"\n  models    {', '.join(srv['loaded']) or ('server idle' if srv['running'] else 'server off')}")
    print(f"  RAM free  {srv['ram_free_gb']} GB")
    return 0


def cmd_apps(args) -> int:
    cfg = cfg_mod.load()
    try:
        if args.apps:
            entry = cockpit_mod.set_apps(args.repo, args.apps, cfg)["cockpit"]
        else:
            entry = repo_mod.entry(args.repo, cfg)
    except cockpit_mod.CockpitError as e:
        return _fail(args, str(e))
    if args.json:
        print(json.dumps(entry))
    else:
        for item in entry["launch"]:
            print("  " + " ".join(item["cmd"]))
    return 0


def cmd_doctor(args) -> int:
    cfg = cfg_mod.load()
    try:
        data = repo_mod.doctor(cfg)
    except cockpit_mod.CockpitError as e:
        return _fail(args, str(e))
    if args.json:
        print(json.dumps(data, indent=2))
        return 0
    for w in data["windows"]:
        who = paint(w["repo"], "green") if w["repo"] else paint("stray", "red") if w["stray"] else paint("-", "dim")
        print(f"  {who:<28} {w['class'][:16]:<18} {w['title'][:44]}")
    if not data["windows"]:
        print(paint("  no windows to check (needs Hyprland)", "dim"))
    return 0


def _folder(args, cfg):
    """The folder a chat command works on: --user is your home, else a repo."""
    if args.user:
        return Path.home()
    return cockpit_mod.resolve_repo(args.repo, cfg)


def cmd_chat(args) -> int:
    cfg = cfg_mod.load()
    try:
        folder = _folder(args, cfg)
        if args.action == "list":
            rows = ai_mod.chats(folder)
            if args.json:
                print(json.dumps({"folder": str(folder), "chats": rows}, indent=2))
                return 0
            for c in rows:
                print(f"  {paint(c['id'], 'dim')}  {c.get('title', '')[:60]}")
            if not rows:
                print(paint("  no chats here yet - devpit agent start", "dim"))
            return 0
        if not args.id:
            return _fail(args, "give a chat id (devpit chat list), or an export file for import")
        if args.action == "export":
            data = ai_mod.export(folder, args.id)
            print(json.dumps(data))
            return 0
        # import: a file, or a chat id of another repo (--from)
        source = Path(args.id)
        if source.is_file():
            data = json.loads(source.read_text())
        else:
            if not args.source:
                return _fail(args, "say where the chat is: --from <repo> (or 'user')")
            src = Path.home() if args.source == "user" else cockpit_mod.resolve_repo(args.source, cfg)
            data = ai_mod.export(src, args.id)
        new = ai_mod.import_chat(data, folder)
        print(json.dumps({"id": new, "folder": str(folder)}) if args.json
              else paint(f"  imported into {folder.name} as {new}", "green"))
        return 0
    except (ai_mod.AgentError, cockpit_mod.CockpitError, ValueError, OSError) as e:
        return _fail(args, str(e))


def cmd_agent(args) -> int:
    if args.action == "start":
        cfg = cfg_mod.load()
        try:
            if args.user:
                folder = Path.home()
            else:
                folder = cockpit_mod.resolve_repo(args.names[0] if args.names else None, cfg)
            ai_mod.start(folder, cfg, args.model, ["--session", args.session] if args.session else None)
        except (ai_mod.AgentError, server_mod.ServerError, cockpit_mod.CockpitError) as e:
            return _fail(args, str(e))
    if args.action == "hook":
        agents_mod.hook()
        return 0
    if args.action == "prune":
        agents_mod.prune()
        return 0
    if args.action == "path":
        print(agents_mod.state_path())
        return 0
    if args.action == "setup":
        try:
            result = agents_mod.setup(remove=args.remove)
        except ValueError as e:
            print(paint(f"  {e}", "red"), file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(result, indent=2))
        elif result["changed"]:
            if result["copy"]:
                print(f"  kept a copy: {result['copy']}")
            print(f"  hooks {'removed from' if args.remove else 'added to'} {result['settings']}")
        else:
            print("  nothing to change")
        return 0
    if args.action == "usage":
        data = agents_mod.usage()
        if args.json:
            print(json.dumps(data))
            return 0
        for row in data["limits"]:
            resets = f"resets {row['resets']}" if row["resets"] else ""
            print(f"  {row['label']:<18} {row['used']:>3}%  {paint(resets, 'dim')}")
        for name in ("today", "week"):
            t = data["tokens"][name]
            print(f"  {name:<18} {t['input'] + t['output']:,} tokens in {t['replies']} replies")
        return 0

    found = agents_mod.running(args.names or None)
    if args.json:
        print(json.dumps({"running": found}))
        return 0
    if not found:
        print(paint("  no agents running", "dim"))
    for a in found:
        colour = {"needs": "red", "working": "green"}.get(a["state"], "dim")
        print(f"  {paint(a['command'], 'bold'):<22} {paint(a['state'], colour):<18} {a['cwd']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="devpit",
                                 description="a developer cockpit for your repos and clutter")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("ui", help="the terminal interface (also what plain `devpit` opens)")
    p.set_defaults(func=cmd_ui)

    p = sub.add_parser("repos", help="every repo, with git state")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_repos)

    p = sub.add_parser("size", help="disk used per repo, and what is eating it")
    p.add_argument("--repo", help="a single repo")
    p.add_argument("--rescan", action="store_true", help="ignore cached measurements")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_size)

    p = sub.add_parser("monitor", help="containers, images, volumes, venvs, units, ports")
    p.add_argument("--all-ports", action="store_true", help="include loopback/editor sockets")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_monitor)

    p = sub.add_parser("do", help="act on something the monitor showed")
    p.add_argument("action", help="an action name, or 'list'")
    p.add_argument("target", nargs="?", help="container name, port, or path")
    p.add_argument("--yes", action="store_true",
                   help="actually do it (without this you only get the preview)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_do)

    p = sub.add_parser("note", help="per-repo notes (defaults to the current repo)")
    p.add_argument("action", nargs="?", default="show",
                   choices=["show", "add", "edit", "pin"])
    p.add_argument("message", nargs="*", help="text for add/pin")
    p.add_argument("--repo", help="repo name, instead of using the current directory")
    p.add_argument("--limit", type=int, default=20, help="log entries to show")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_note)

    p = sub.add_parser("cockpit", help="the repos you opted in to, and what opening one launches")
    p.add_argument("action", nargs="?", default="list",
                   choices=["list", "candidates", "add", "remove", "spec", "urls"])
    p.add_argument("repo", nargs="?", help="repo name, id or path (add defaults to the current repo)")
    p.add_argument("urls", nargs="*", help="for `urls`: the full list of URLs to open (empty clears)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_cockpit)

    p = sub.add_parser("open", help="repo mode: start a repo's own apps")
    p.add_argument("repo", nargs="?", help="default: the repo you are in")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("close", help="repo mode: close everything a repo started")
    p.add_argument("repo")
    p.add_argument("--force", action="store_true", help="close even with unsaved work")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("status", help="what is open, and the RAM it uses")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("apps", help="what opening a repo launches")
    p.add_argument("repo")
    p.add_argument("apps", nargs="*", help="code, kitty, firefox or any command; none shows the list")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_apps)

    p = sub.add_parser("doctor", help="which repo owns each window")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("run", help="run one program as part of a repo")
    p.add_argument("repo")
    p.add_argument("command", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("model", help="local models, shared by every app")
    p.add_argument("action", nargs="?", default="list", choices=["list", "add", "remove"])
    p.add_argument("target", nargs="?", help="add: owner/model-GGUF on Hugging Face; remove: a name")
    p.add_argument("--quant", help="for add: this exact size, such as Q4_K_M")
    p.add_argument("--name", help="for add: what to call it")
    p.add_argument("--yes", action="store_true", help="for remove: really delete")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_model)

    p = sub.add_parser("server", help="the model server every app can use")
    p.add_argument("action", nargs="?", default="status", choices=["status", "start", "stop", "unload"])
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_server)

    p = sub.add_parser("chat", help="agent chats: per repo, copied only when you ask")
    p.add_argument("action", nargs="?", default="list", choices=["list", "export", "import"])
    p.add_argument("id", nargs="?", help="a chat id; for import also an export file")
    p.add_argument("--repo", help="the repo (default: the one you are in)")
    p.add_argument("--user", action="store_true", help="your own space, outside any repo")
    p.add_argument("--from", dest="source", help="for import: the repo holding the chat, or 'user'")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_chat)

    p = sub.add_parser("agent", help="start a coding agent; which agents are running; usage")
    p.add_argument("action", nargs="?", default="list",
                   choices=["list", "start", "usage", "setup", "path", "hook", "prune"],
                   help="list running ones (default); start opens opencode on a local model")
    p.add_argument("names", nargs="*", help="for `start`: a repo; for `list`: only these commands")
    p.add_argument("--model", help="for `start`: which installed model")
    p.add_argument("--session", help="for `start`: continue this chat (devpit chat list)")
    p.add_argument("--user", action="store_true", help="for `start`: your own space, outside any repo")
    p.add_argument("--remove", action="store_true", help="for `setup`: take the hooks out")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_agent)

    args = ap.parse_args(argv)
    if args.cmd is None:
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            ap.print_help()
            return 2
        return cmd_ui(args)
    return args.func(args)
