"""Repo mode: every repo gets its own apps, kept apart for real.

A process (and so a window) belongs to a repo for one of three reasons, never
because of a title or a window class:

  1. it sits in the repo's systemd slice, devpit-<key>.slice
  2. its command line names the repo's private folder (VS Code moves itself
     into a group of its own, but keeps the folder in its arguments)
  3. its environment carries DEVPIT_REPO=<key> (a program started from the
     repo's terminal that was moved elsewhere)

Closing a repo signals exactly those processes. devpit never stops a system
group it did not create, because that group may hold other things.

Putting windows on workspaces stays the window manager's job.
"""
from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import apps
from . import cache
from . import cockpit
from . import config as cfg_mod

ENV_KEY = "DEVPIT_REPO"
# Set by a program devpit may be started from; not to be handed on. Other
# ELECTRON_ settings, such as the Wayland one, are yours and stay.
STARTER_VARS = {"ELECTRON_RUN_AS_NODE", "ELECTRON_NO_ATTACH_CONSOLE", "CLAUDECODE", "TERM_PROGRAM"}
# Services that serve the whole session. If one happens to be started from a
# repo's terminal it inherits the repo's mark, and must still survive a close.
SHARED = {"systemd", "Hyprland", "qs", "dbus-daemon", "dbus-broker", "pipewire", "wireplumber",
          "gpg-agent", "ssh-agent", "dirmngr", "keyboxd", "scdaemon", "gnome-keyring-d",
          "tmux: server", "dockerd", "podman"}
# Browsers and editors leave these behind after their windows are gone. They
# belong to the repo, but on their own they do not make it open.
HELPERS = {"chrome_crashpad", "crashhelper", "dconf", "dconf worker"}


def key_of(cockpit_id: str) -> str:
    """The short id used in slice and folder names: the path hash of a cockpit id."""
    return cockpit_id.rsplit("-", 1)[-1]


def repos_dir(cfg: dict) -> Path:
    return cfg_mod.data_dir(cfg) / "repos"


def folder(key: str, cfg: dict) -> Path:
    return repos_dir(cfg) / key


def slice_name(key: str) -> str:
    return f"devpit-{key}.slice"


# ------------------------------------------------------------------ ownership
def _read(pid: int, name: str) -> str:
    try:
        return Path(f"/proc/{pid}/{name}").read_bytes().decode(errors="replace")
    except OSError:
        return ""


def owner(pid: int, cfg: dict) -> str | None:
    """The key of the repo this process belongs to, or None."""
    m = re.search(r"/devpit-([0-9a-f]{10})\.slice", _read(pid, "cgroup"))
    if m:
        return m.group(1)
    # Some programs rewrite their command line into one space separated string,
    # so match inside it rather than splitting it.
    base = re.escape(str(repos_dir(cfg)))
    m = re.search(base + r"/([0-9a-f]{10})/(?:vscode[\w-]*|firefox)(?=[\s\0/]|$)", _read(pid, "cmdline"))
    if m:
        return m.group(1)
    m = re.search(rf"(?:^|\0){ENV_KEY}=([0-9a-f]{{10}})(?:\0|$)", _read(pid, "environ"))
    return m.group(1) if m else None


def _ancestors(pid: int) -> set[int]:
    seen = set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        try:
            pid = int(_read(pid, "stat").rsplit(")", 1)[1].split()[1])
        except (IndexError, ValueError):
            break
    return seen


def processes(cfg: dict) -> dict[str, list[int]]:
    """Every repo's processes, shared services left out."""
    found: dict[str, list[int]] = {}
    me = os.getpid()
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == me:
            continue
        pid = int(entry)
        key = owner(pid, cfg)
        if key and _read(pid, "comm").strip() not in SHARED:
            found.setdefault(key, []).append(pid)
    return found


def is_open(pids: list[int]) -> bool:
    return any(_read(p, "comm").strip() not in HELPERS for p in pids)


def running_programs(key: str, cfg: dict) -> list[str]:
    """What a repo's terminals are running: what a forced close would cut off."""
    quiet = {"kitty", "bash", "sh", "zsh", "fish", "code", "firefox", "chrome_crashpad",
             "crashhelper", "forkserver", "Web Content", "Isolated Web Co", "WebExtensions",
             "Privileged Cont", "RDD Process", "Utility Process", "glycin-svg", "bwrap",
             "kitten", "dconf", "dconf worker", "gmain", "gdbus"}
    names = []
    for pid in processes(cfg).get(key, []):
        comm = _read(pid, "comm").strip()
        if comm not in quiet and "/proc/self/exe" not in comm and comm not in names:
            names.append(comm)
    return names


def ram_mb(pids: list[int]) -> int:
    """Proportional memory: shared pages are divided among those sharing them."""
    total = 0
    for pid in pids:
        m = re.search(r"^Pss:\s+(\d+)", _read(pid, "smaps_rollup"), re.M)
        total += int(m.group(1)) if m else 0
    return total // 1024


# -------------------------------------------------------------------- windows
def windows() -> list[dict]:
    """Open windows, when the compositor can say. Hyprland only, for now."""
    if not shutil.which("hyprctl"):
        return []
    try:
        r = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=10)
        return json.loads(r.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def on_hyprland() -> bool:
    return bool(shutil.which("hyprctl") and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"))


def can_list_windows() -> bool:
    """Whether the compositor can say which programs hold windows. Without that,
    none may be paused and a close cannot wait for a window that is asking."""
    if not shutil.which("hyprctl"):
        return False
    try:
        r = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=10)
        return isinstance(json.loads(r.stdout), list)
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


def _close_window(address: str) -> None:
    """Ask a window to close, the way its own close button would."""
    for args in (["hl.dsp.window.close({ window = \"address:%s\" })" % address],
                 ["closewindow", f"address:{address}"]):
        r = subprocess.run(["hyprctl", "dispatch", *args], capture_output=True, text=True, timeout=10)
        if r.stdout.strip() == "ok":
            return


def windows_of(key: str, cfg: dict) -> list[dict]:
    return [w for w in windows() if w.get("pid") and owner(w["pid"], cfg) == key]


# --------------------------------------------------------------------- shims
def _real(program: str, shim_dir: Path) -> str | None:
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if p and Path(p) != shim_dir)
    return shutil.which(program, path=path)


def write_shims(key: str, cfg: dict) -> Path:
    """Small stand-ins put first on the PATH of everything a repo runs, so that
    `code .` or a clicked link stays inside the repo."""
    home = folder(key, cfg)
    bin_dir = home / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    scripts = {}
    for name in apps.VSCODE_CONFIG:
        real = _real(name, bin_dir)
        if real:
            data = home / ("vscode" if name == "code" else f"vscode-{name}")
            scripts[name] = (f'case " $* " in *" --user-data-dir"*) exec {shlex.quote(real)} "$@";; esac\n'
                             f'exec {shlex.quote(real)} --user-data-dir {shlex.quote(str(data))} "$@"\n')
    real = _real("firefox", bin_dir)
    if real:
        scripts["firefox"] = (f'case " $* " in *" --profile "*|*" -P "*) exec {shlex.quote(real)} "$@";; esac\n'
                              f'exec {shlex.quote(real)} --profile {shlex.quote(str(home / "firefox"))} "$@"\n')
    real = _real("xdg-open", bin_dir)
    if real and "firefox" in scripts:
        scripts["xdg-open"] = (f'case "$1" in http://*|https://*) exec {shlex.quote(str(bin_dir / "firefox"))} "$1";; esac\n'
                               f'exec {shlex.quote(real)} "$@"\n')
    for name, body in scripts.items():
        p = bin_dir / name
        text = f"#!/bin/sh\n# written by devpit: this repo's own {name}\n{body}"
        if not p.is_file() or p.read_text() != text:
            p.write_text(text)
        p.chmod(0o755)
    return bin_dir


# ----------------------------------------------------------------------- run
def entry(ref: str, cfg: dict) -> dict:
    """The opted-in repo a name, id or path refers to."""
    data = cockpit.load(cfg)
    target = os.path.realpath(os.path.expanduser(ref))
    hits = [c for c in data["cockpits"] if ref in (c["name"], c["id"]) or c["path"] == target]
    if len(hits) != 1:
        raise cockpit.CockpitError(f"{ref} has no cockpit" if not hits else
                                   f"{ref} matches {len(hits)} cockpits; use the path")
    return hits[0]


def launch_command(repo: dict, cmd: list[str], cfg: dict) -> tuple[list[str], dict]:
    """The full command and environment that run `cmd` as part of a repo."""
    key = key_of(repo["id"])
    home = folder(key, cfg)
    bin_dir = write_shims(key, cfg)
    program = Path(cmd[0]).name
    if program == "firefox":
        prof = apps.ensure_firefox(home)
        # Saved pages open in a new browser; after that it restores its own tabs.
        if apps.firefox_has_session(prof):
            cmd = [a for a in cmd if "://" not in a]
    cmd = apps.own_instance(cmd, home)
    path = os.environ.get("PATH", "")
    env = dict(os.environ, **{ENV_KEY: key, "DEVPIT_PATH": repo["path"],
                              "PATH": os.pathsep.join([str(bin_dir)] + [p for p in path.split(os.pathsep)
                                                                        if p and Path(p) != bin_dir])})
    if (bin_dir / "firefox").exists():
        env["BROWSER"] = str(bin_dir / "firefox")
    # Variables of a VS Code or agent we were started from would tie the new
    # program back to that one.
    for name in list(env):
        if name.startswith("VSCODE_") or name in STARTER_VARS:
            del env[name]
    wrapped = ["systemd-run", "--user", "--scope", "--quiet", "--collect",
               f"--slice={slice_name(key)}", "--", *cmd]
    return wrapped, env


def run(ref: str, cmd: list[str], cfg: dict) -> None:
    """Replace this process with `cmd`, inside the repo."""
    if not cmd:
        raise cockpit.CockpitError("say what to run")
    repo = entry(ref, cfg)
    if not cfg.get("own_instances", True):
        os.execvp(cmd[0], cmd)
    wrapped, env = launch_command(repo, cmd, cfg)
    cache.autosave_start(cfg)
    os.chdir(repo["path"] if Path(repo["path"]).is_dir() else str(Path.home()))
    os.execvpe(wrapped[0], wrapped, env)


# ----------------------------------------------------------------- open/close
def hand_off(args: list[str]) -> None:
    """Run a devpit command in a unit of its own, outside the repo it closes."""
    # The new unit starts with a bare environment: hand over what it needs to
    # find the same config and talk to the same compositor.
    keep = {k: os.environ[k] for k in ("HOME", "PATH", "DEVPIT_CONFIG", "WAYLAND_DISPLAY",
                                       "HYPRLAND_INSTANCE_SIGNATURE", "XDG_CONFIG_HOME")
            if k in os.environ}
    keep["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect",
                    *[f"--setenv={k}={v}" for k, v in keep.items()],
                    sys.executable, "-m", "devpit", *args], check=False, timeout=30)


def open_repo(ref: str | None, cfg: dict) -> dict:
    """Start a repo's apps (opting it in first if needed)."""
    try:
        repo = entry(ref, cfg) if ref else cockpit.add(None, cfg)["cockpit"]
    except cockpit.CockpitError:
        repo = cockpit.add(ref, cfg)["cockpit"]
    if not Path(repo["path"]).is_dir():
        raise cockpit.CockpitError(f"{repo['path']} is gone; remove its cockpit")
    key = key_of(repo["id"])
    if is_open(processes(cfg).get(key, [])):
        woke = cache.resume(repo["id"], cfg, show=True)["resumed"]
        if not woke:
            cache.show(repo, cfg)          # asked for again: bring its windows forward
        return {"repo": repo["name"], "started": [], "already_open": True, "resumed": woke}
    started = []
    log = folder(key, cfg)
    log.mkdir(parents=True, exist_ok=True)
    for item in cockpit.spec(repo["id"], cfg)["launch"]:
        with open(log / "apps.log", "ab") as out:
            subprocess.Popen(item["cmd"], stdin=subprocess.DEVNULL, stdout=out, stderr=out,
                             start_new_session=True)
        started.append(item["app"])
    return {"repo": repo["name"], "started": started, "already_open": False}


def close_repo(ref: str, cfg: dict, force: bool = False, wait: float = 12) -> dict:
    """Close a repo's windows, then stop everything else it left running.

    A window that will not close (unsaved work) keeps its program alive unless
    `force` is given.
    """
    repo = entry(ref, cfg)
    key = key_of(repo["id"])

    # Run from the repo's own terminal, this would cut off its own branch: hand
    # the job to a unit outside the repo.
    if owner(os.getpid(), cfg) == key:
        hand_off(["close", repo["id"]] + (["--force"] if force else []))
        return {"repo": repo["name"], "closed": "handed off", "left": []}

    # A session cached repo has to run again to close properly.
    cache.resume(repo["id"], cfg)
    if not force and not can_list_windows():
        # No window can speak up about unsaved work here, so look in the terminals.
        busy = cache.busy_terminals(repo, processes(cfg).get(key, []))
        if busy:
            return {"repo": repo["name"], "closed": False, "running": busy,
                    "left": [f"a terminal is running {b[:60]}" for b in busy]}
    for w in windows_of(key, cfg):
        _close_window(w["address"])
    deadline = time.time() + wait
    while time.time() < deadline and windows_of(key, cfg):
        time.sleep(0.3)
    stuck = windows_of(key, cfg)
    if stuck and not force:
        return {"repo": repo["name"], "closed": False,
                "left": [f"{w.get('class', '?')} is asking about \"{w.get('title', '')[:40]}\"" for w in stuck],
                "running": running_programs(key, cfg)}

    def signal_all(sig):
        for pid in processes(cfg).get(key, []):
            try:
                os.kill(pid, sig)
            except (ProcessLookupError, PermissionError):
                pass

    signal_all(signal.SIGTERM)
    deadline = time.time() + wait
    while time.time() < deadline and processes(cfg).get(key):
        time.sleep(0.3)
    signal_all(signal.SIGKILL)
    subprocess.run(["systemctl", "--user", "stop", slice_name(key)], capture_output=True, timeout=60)
    time.sleep(0.3)
    left = processes(cfg).get(key, [])
    return {"repo": repo["name"], "closed": not left, "left": [_read(p, "comm").strip() for p in left]}


def status(cfg: dict) -> dict:
    """What each opted-in repo has running."""
    procs = processes(cfg)
    wins: dict[str, int] = {}
    for w in windows():
        key = owner(w["pid"], cfg) if w.get("pid") else None
        if key:
            wins[key] = wins.get(key, 0) + 1
    rows = []
    for c in cockpit.load(cfg)["cockpits"]:
        key = key_of(c["id"])
        pids = procs.get(key, [])
        opened = is_open(pids)
        rows.append({"id": c["id"], "key": key, "name": c["name"], "path": c["path"],
                     "open": opened, "processes": len(pids), "windows": wins.get(key, 0),
                     "ram_mb": ram_mb(pids), "state": cache.state_of(key, opened, cfg)})
    return {"repos": rows, "session_cache": can_list_windows()}


def doctor(cfg: dict) -> dict:
    """Every window with the repo that owns it. Nothing is guessed: a window with
    no owner inside a repo space is reported as a stray."""
    names = {key_of(c["id"]): c["name"] for c in cockpit.load(cfg)["cockpits"]}
    rows = []
    for w in windows():
        ws = w.get("workspace") or {}
        in_repo_space = 101 <= ws.get("id", 0) <= 110 or str(ws.get("name", "")).startswith("special:cp-")
        key = owner(w["pid"], cfg) if w.get("pid") else None
        rows.append({"class": w.get("class", ""), "title": w.get("title", ""), "pid": w.get("pid"),
                     "workspace": ws.get("id"), "repo": names.get(key, key),
                     "stray": key is None and in_repo_space})
    return {"windows": rows}
