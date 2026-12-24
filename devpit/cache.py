"""The ways to put a repo away, and to bring it back.

  session cache  The apps stay loaded. Everything except the processes that own
                 the windows is paused, and the repo's memory is pushed into
                 compressed swap. Coming back takes a moment.
  deep cache     What was open (which apps, which desks, which folders the
                 terminals were in) is written to disk and the repo is closed.
                 No RAM is used. Coming back starts the apps again.
  forget         The repo is closed and devpit's own copies for it are deleted.
                 The repo's code is never touched.

While a repo is open its window list is also saved every minute, so a power cut
or a shutdown leaves it in the deep cache.

The process holding a window is never paused: a paused program stops answering
the compositor, which would report it as hung and can drop its connection.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import apps
from . import cockpit
from . import config as cfg_mod
from . import repomode as repo_mod

SNAPSHOT = "snapshot.json"      # what was open (deep cache)
RESTING = "resting.json"        # what was paused (session cache)
# Paused, these would hang something outside the repo: they hold the clipboard.
NEVER_PAUSE = {"wl-copy", "wl-paste", "xclip", "xsel"}
SHELLS = {"bash", "sh", "zsh", "fish", "dash", "nu"}
# How long the list of a half finished deep cache is kept as it is, while a
# window that asked a question waits for your answer.
PENDING_SECONDS = 900
SWAP_SPARE_MB = 256             # left free in swap for the rest of the system
CGROUP_ROOT = Path("/sys/fs/cgroup")


# ------------------------------------------------------------------ small files
def _path(key: str, name: str, cfg: dict) -> Path:
    return repo_mod.folder(key, cfg) / name


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".cache.", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def _load(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def saved(key: str, cfg: dict) -> dict | None:
    return _load(_path(key, SNAPSHOT, cfg))


def drop(key: str, cfg: dict) -> None:
    for name in (SNAPSHOT, RESTING):
        _path(key, name, cfg).unlink(missing_ok=True)


# ------------------------------------------------------------------ processes
def _stat(pid: int) -> list[str]:
    """The fields of /proc/<pid>/stat from the state letter on."""
    try:
        return repo_mod._read(pid, "stat").rsplit(")", 1)[1].split()
    except IndexError:
        return []


def _state(pid: int) -> str:
    s = _stat(pid)
    return s[0] if s else ""


def _started(pid: int) -> str:
    """When the process started: with the pid, names one process for certain."""
    s = _stat(pid)
    return s[19] if len(s) > 19 else ""


def _argv(pid: int) -> list[str]:
    parts = repo_mod._read(pid, "cmdline").split("\0")
    while parts and not parts[-1]:
        parts.pop()
    return parts


def _cwd(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return ""


def _children(pid: int) -> list[int]:
    found = []
    for entry in os.listdir("/proc"):
        if entry.isdigit():
            s = _stat(int(entry))
            if len(s) > 1 and s[1] == str(pid):
                found.append(int(entry))
    return sorted(found)


def swapped_mb(pids: list[int]) -> int:
    total = 0
    for pid in pids:
        m = re.search(r"^SwapPss:\s+(\d+)", repo_mod._read(pid, "smaps_rollup"), re.M)
        total += int(m.group(1)) if m else 0
    return total // 1024


def swap_free_mb() -> int:
    try:
        m = re.search(r"^SwapFree:\s+(\d+)", Path("/proc/meminfo").read_text(), re.M)
    except OSError:
        return 0
    return int(m.group(1)) // 1024 if m else 0


# ------------------------------------------------------------------ windows
def _ashura_state() -> dict:
    return _load(Path.home() / ".local/state/ashura/cockpit.json") or {}


def windows_of(repo: dict, cfg: dict) -> list[dict]:
    """The repo's windows: the ones its processes own, plus any you opened on its
    desks (Ashura marks those) even though they are not its processes."""
    key = repo_mod.key_of(repo["id"])
    on_stage = _ashura_state().get("current") == repo["id"]
    found = []
    for w in repo_mod.windows():
        if not w.get("pid"):
            continue
        ws = (w.get("workspace") or {}).get("id", 0)
        tags = [t.rstrip("*") for t in w.get("tags") or []]
        if (repo_mod.owner(w["pid"], cfg) == key or f"cockpit:{repo['id']}" in tags
                or (on_stage and 101 <= ws <= 110)):
            found.append(w)
    return found


def _slot(w: dict) -> int | None:
    """Which of the ten desks a window is on."""
    for t in w.get("tags") or []:
        m = re.match(r"cpslot(\d+)", t)
        ws = w.get("workspace") or {}
        if m and str(ws.get("name", "")).startswith("special:"):
            return int(m.group(1))
    ws = (w.get("workspace") or {}).get("id", 0)
    return ws - 100 if 101 <= ws <= 110 else None


def _running_in(shell: int) -> str:
    """The program in the foreground of a terminal, if it is not the shell."""
    s = _stat(shell)
    if len(s) < 6 or not s[5].lstrip("-").isdigit():
        return ""
    front = int(s[5])
    if front <= 0 or front == shell:
        return ""
    return " ".join(_argv(front))[:200]


def _terminals(pid: int, repo: dict) -> list[dict]:
    """One entry per shell open in a kitty."""
    found = []
    for child in _children(pid):
        args = _argv(child)
        if not args:
            continue
        name = Path(args[0].lstrip("-")).name
        if name == "kitten":
            continue
        entry = {"app": "terminal", "cwd": _cwd(child) or repo["path"]}
        if name in SHELLS:
            running = _running_in(child)
            if running:
                entry["running"] = running
        else:
            entry["argv"] = args      # a terminal started to run one program
        found.append(entry)
    return found


def describe(repo: dict, wins: list[dict]) -> list[dict]:
    """What has to be started again to get these windows back."""
    items: list[dict] = []
    seen: dict[str, dict] = {}
    done: set[int] = set()
    for w in sorted(wins, key=lambda w: (_slot(w) or 99, w.get("pid", 0))):
        pid, cls, slot = w["pid"], str(w.get("class", "")).lower(), _slot(w)
        program = Path((_argv(pid) or [""])[0].split(" ")[0]).name
        app = ("code" if cls in ("code", "code-oss", "codium", "code-insiders", "code-url-handler")
               else "firefox" if cls.startswith("firefox") else None)
        if app:
            if app not in seen:
                seen[app] = {"app": app, "class": cls, "desks": [], "windows": 0}
                items.append(seen[app])
            seen[app]["windows"] += 1
            seen[app]["desks"].append(slot)     # one program, a desk per window
            continue
        if pid in done:
            continue
        done.add(pid)
        if program == "kitty":
            shells = _terminals(pid, repo) or [{"app": "terminal", "cwd": repo["path"]}]
            items += [dict(t, slot=slot, **{"class": cockpit.KITTY_CLASS}) for t in shells]
            continue
        args = [a for a in _argv(pid) if a != "--gapplication-service"]
        if args:
            items.append({"app": "other", "class": cls, "slot": slot, "argv": args,
                          "cwd": _cwd(pid) or repo["path"]})
    return items


def _terminal_entries(repo: dict, pids: list[int]) -> list[dict]:
    """The shells of every kitty among these processes."""
    kittys = {p for p in pids if repo_mod._read(p, "comm").strip() == "kitty"}
    found = []
    for pid in sorted(kittys):
        stat = _stat(pid)
        if len(stat) > 1 and stat[1].isdigit() and int(stat[1]) in kittys:
            continue
        found += _terminals(pid, repo) or [{"app": "terminal", "cwd": repo["path"]}]
    return found


def busy_terminals(repo: dict, pids: list[int]) -> list[str]:
    """What closing the repo's terminals would cut off."""
    return [t.get("running") or " ".join(t["argv"])
            for t in _terminal_entries(repo, pids) if t.get("running") or t.get("argv")]


def describe_processes(repo: dict, pids: list[int]) -> list[dict]:
    """The same list worked out from processes, where windows cannot be listed."""
    key = repo_mod.key_of(repo["id"])
    lines = [repo_mod._read(p, "cmdline") for p in pids]
    items = [{"app": app, "windows": 0}                 # 0: how many is not known
             for app, own in (("code", "vscode"), ("firefox", "firefox"))
             if any(f"/{key}/{own}" in line for line in lines)]
    return items + _terminal_entries(repo, pids)


# ------------------------------------------------------------------ deep cache
def snapshot(repo: dict, cfg: dict, kind: str = "deep") -> list[dict]:
    """Write down what a repo has open. Nothing open: nothing is written."""
    data = saved(repo_mod.key_of(repo["id"]), cfg)
    if data and data.get("pending", 0) > time.time():
        return data.get("items", [])            # half closed: the full list stands
    if repo_mod.on_hyprland():
        wins = windows_of(repo, cfg)
        items = describe(repo, wins) if wins else []
    else:
        items = describe_processes(repo, repo_mod.processes(cfg).get(repo_mod.key_of(repo["id"]), []))
    if items:
        _write(_path(repo_mod.key_of(repo["id"]), SNAPSHOT, cfg),
               {"kind": kind, "saved_at": int(time.time()), "items": items, "missed": 0})
    return items


def launch_items(repo: dict, cfg: dict) -> list[dict] | None:
    """The commands that bring a deep cached repo back, or None to use the usual ones."""
    data = saved(repo_mod.key_of(repo["id"]), cfg)
    if not data or not data.get("items"):
        return None
    out = []
    for item in data["items"]:
        app = item.get("app")
        if app == "code":
            # Given a folder, VS Code opens only that; given none, all it had.
            cmd = ["code", repo["path"]] if item.get("windows", 1) == 1 else ["code"]
        elif app == "firefox":
            cmd = ["firefox"]
        elif app == "terminal":
            cwd = item.get("cwd") or repo["path"]
            cmd = cockpit.app_command("kitty", Path(cwd if Path(cwd).is_dir() else repo["path"]))
            cmd += item.get("argv", [])
        elif app == "other" and item.get("argv"):
            cwd = item.get("cwd") or repo["path"]
            cmd = list(item["argv"])
            if Path(cwd).is_dir() and Path(cmd[0]).name not in {"firefox", *apps.VSCODE_CONFIG}:
                cmd = ["env", "-C", cwd, *cmd]
        else:
            continue
        out.append({"app": app, "cmd": cmd, "class": item.get("class"),
                    "desks": [d for d in item.get("desks", [item.get("slot")]) if d]})
    return out or None


def deep(ref: str, cfg: dict, force: bool = False) -> dict:
    """Remember what is open, then close it."""
    repo = repo_mod.entry(ref, cfg)
    key = repo_mod.key_of(repo["id"])
    if repo_mod.owner(os.getpid(), cfg) == key:
        return _hand_off(repo, ["--deep"] + (["--force"] if force else []))
    resume(repo["id"], cfg)
    items = snapshot(repo, cfg)
    if not items and not repo_mod.processes(cfg).get(key):
        raise cockpit.CockpitError(f"{repo['name']} is not open")
    # A browser or an editor with several windows only remembers all of them
    # when the whole program quits, not when its windows close one at a time.
    several = {i["app"] for i in items if i.get("windows", 1) > 1}
    for w in repo_mod.windows_of(key, cfg):
        cls = str(w.get("class", "")).lower()
        if any(cls.startswith(app) for app in several):
            _signal([w["pid"]], signal.SIGTERM)
    result = repo_mod.close_repo(repo["id"], cfg, force=force)
    data = saved(key, cfg)
    if data:
        data.pop("pending", None)
        if result["closed"] is not True:
            data["pending"] = int(time.time()) + PENDING_SECONDS
        _write(_path(key, SNAPSHOT, cfg), data)
    result["cache"] = "deep"
    result["kept"] = items
    return result


def save_open(cfg: dict, auto: bool = False) -> dict:
    """Put every open repo's window list on disk. Run before a shutdown, and
    every minute while something is open."""
    procs = repo_mod.processes(cfg)
    done, still_open = [], False
    for repo in cockpit.load(cfg)["cockpits"]:
        key = repo_mod.key_of(repo["id"])
        if not auto:
            resume(repo["id"], cfg)
        is_open = repo_mod.is_open(procs.get(key, []))
        if is_open:
            still_open = True
            if snapshot(repo, cfg, kind="auto" if auto else "deep"):
                done.append(repo["name"])
                continue
        data = saved(key, cfg)
        if auto and data and data.get("kind") == "auto" and not is_open:
            # Closed by hand: forget the list, after seeing it closed twice so
            # that a shutdown half way through does not count.
            data["missed"] = data.get("missed", 0) + 1
            if data["missed"] >= 2:
                _path(key, SNAPSHOT, cfg).unlink(missing_ok=True)
            else:
                _write(_path(key, SNAPSHOT, cfg), data)
                still_open = True
    return {"saved": done, "open": still_open}


def autosave_unit(cfg: dict) -> str:
    """One timer per data folder, so two setups never stand in for each other."""
    return "devpit-autosave-" + hashlib.sha1(str(cfg_mod.data_dir(cfg)).encode()).hexdigest()[:8]


def autosave_start(cfg: dict) -> None:
    """Have the window lists saved every minute while anything is open."""
    if not cfg.get("autosave", True) or not shutil.which("systemd-run"):
        return
    unit = autosave_unit(cfg)
    r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", unit + ".timer"],
                       timeout=20)
    if r.returncode == 0:
        return
    keep = {k: os.environ[k] for k in ("HOME", "PATH", "DEVPIT_CONFIG", "XDG_CONFIG_HOME",
                                       "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE")
            if k in os.environ}
    keep["PYTHONPATH"] = str(Path(__file__).resolve().parent.parent)
    subprocess.run(["systemd-run", "--user", "--quiet", "--collect", f"--unit={unit}",
                    "--on-active=45", "--on-unit-active=60",
                    *[f"--setenv={k}={v}" for k, v in keep.items()],
                    sys.executable, "-m", "devpit", "save", "--auto"],
                   capture_output=True, timeout=20)


def autosave_stop(cfg: dict) -> None:
    subprocess.run(["systemctl", "--user", "stop", autosave_unit(cfg) + ".timer"],
                   capture_output=True, timeout=20)


# ------------------------------------------------------------------ session cache
def _signal(pids: list[int], sig: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _move(w: dict, workspace: str) -> None:
    lua = (f'hl.dsp.window.move({{ workspace = "{workspace}", follow = false, '
           f'window = "address:{w["address"]}" }})')
    for args in ([lua], ["movetoworkspacesilent", f"{workspace},address:{w['address']}"]):
        r = subprocess.run(["hyprctl", "dispatch", *args], capture_output=True, text=True, timeout=10)
        if r.stdout.strip() == "ok":
            return


def _hide(repo: dict, wins: list[dict]) -> None:
    """Move the repo's windows out of sight."""
    if not wins or not shutil.which("hyprctl"):
        return
    r = subprocess.run(["hyprctl", "eval", f'ashura_cockpit.park("{repo["id"]}")'],
                       capture_output=True, text=True, timeout=10)
    if r.stdout.strip() == "ok":
        return
    for w in wins:
        _move(w, f"special:cp-{repo['id']}")


def reclaim(pids: list[int]) -> None:
    """Ask the kernel to move these processes' memory out of RAM. Only groups
    holding nothing but these processes are touched."""
    mine = set(pids)
    groups = {}
    for pid in pids:
        m = re.search(r"^0::(/.+)$", repo_mod._read(pid, "cgroup"), re.M)
        if m:
            groups[CGROUP_ROOT / m.group(1).lstrip("/")] = True
    for group in groups:
        try:
            members = {int(p) for p in (group / "cgroup.procs").read_text().split()}
            if not members or members - mine:
                continue
            amount = (group / "memory.current").read_text().strip()
        except (OSError, ValueError):
            continue
        # First what may go to swap, keeping some of it free, then the pages that
        # can simply be dropped and read again (program code, file caches).
        movable = max(0, swap_free_mb() - SWAP_SPARE_MB) * 1024 * 1024
        if movable:
            _ask(group, f"{min(int(amount), movable)} swappiness=200")
        _ask(group, f"{amount} swappiness=0")


def _ask(group: Path, request: str) -> None:
    try:
        with open(group / "memory.reclaim", "w") as f:
            f.write(request)
    except OSError:
        pass                                    # EAGAIN: it moved what it could


def resting(key: str, cfg: dict) -> dict | None:
    """The session cache record of a repo, if its paused processes still exist."""
    data = _load(_path(key, RESTING, cfg))
    if not data:
        return None
    alive = [[p, s] for p, s in data.get("paused", []) if _started(p) == s]
    if not alive:
        _path(key, RESTING, cfg).unlink(missing_ok=True)
        return None
    return dict(data, paused=alive)


def rest(ref: str, cfg: dict) -> dict:
    """Session cache: pause what can be paused and push the memory out of RAM."""
    repo = repo_mod.entry(ref, cfg)
    key = repo_mod.key_of(repo["id"])
    if not repo_mod.can_list_windows():
        raise cockpit.CockpitError("session cache needs Hyprland. Without it devpit cannot tell which "
                                   "programs hold a window, and pausing one would freeze it. "
                                   "Use the deep cache here (--deep).")
    if repo_mod.owner(os.getpid(), cfg) == key:
        return _hand_off(repo, ["--session"])
    pids = repo_mod.processes(cfg).get(key, [])
    if not pids:
        raise cockpit.CockpitError(f"{repo['name']} is not open")
    snapshot(repo, cfg, kind="auto")            # in case the machine goes down
    before = repo_mod.ram_mb(pids)
    wins = windows_of(repo, cfg)
    _hide(repo, wins)
    time.sleep(1.0)                              # let the apps see they are hidden
    holders = {w["pid"] for w in repo_mod.windows()}
    paused = []
    # parents before children, so a shell is not told its job stopped
    for _ in range(2):                           # the second pass catches newcomers
        pids = repo_mod.processes(cfg).get(key, [])
        for pid in sorted(pids, key=lambda p: len(repo_mod._ancestors(p))):
            if (pid in holders or _state(pid) in ("T", "t", "Z", "")
                    or repo_mod._read(pid, "comm").strip() in NEVER_PAUSE):
                continue
            paused.append([pid, _started(pid)])
            _signal([pid], signal.SIGSTOP)
    old = resting(key, cfg)
    _write(_path(key, RESTING, cfg), {"since": int(time.time()),
                                      "paused": (old or {}).get("paused", []) + paused})
    reclaim(pids)
    time.sleep(0.5)
    return {"repo": repo["name"], "cache": "session", "paused": len(paused),
            "ram_before_mb": before, "ram_mb": repo_mod.ram_mb(pids),
            "swap_mb": swapped_mb(pids), "swap_free_mb": swap_free_mb()}


def _show(repo: dict, wins: list[dict]) -> None:
    """Bring a resting repo's windows back into sight."""
    if not shutil.which("hyprctl"):
        return
    r = subprocess.run(["hyprctl", "eval",
                        f'ashura_cockpit.open("{repo["id"]}", "{_lua(repo["name"])}", {{}})'],
                       capture_output=True, text=True, timeout=10)
    if r.stdout.strip() == "ok":
        return
    ws = subprocess.run(["hyprctl", "activeworkspace", "-j"], capture_output=True, text=True, timeout=10)
    try:
        here = json.loads(ws.stdout)["id"]
    except (ValueError, KeyError):
        return
    for w in wins:
        if str((w.get("workspace") or {}).get("name", "")).startswith("special:cp-"):
            _move(w, str(here))


def show(repo: dict, cfg: dict) -> None:
    """Bring an open repo's windows into sight."""
    _show(repo, windows_of(repo, cfg))


def _lua(text: str) -> str:
    """Text made safe to put between the quotes of a Lua string."""
    return "".join(c if c not in '"\\' and c.isprintable() else f"\\{ord(c) % 256:03d}" for c in text)


def resume(ref: str, cfg: dict, show: bool = False) -> dict:
    """Wake a session cached repo. Nothing paused is not an error."""
    repo = repo_mod.entry(ref, cfg)
    key = repo_mod.key_of(repo["id"])
    data = resting(key, cfg)
    if not data:
        return {"repo": repo["name"], "resumed": 0}
    for pid, _ in reversed(data["paused"]):      # children before parents
        _signal([pid], signal.SIGCONT)
    _path(key, RESTING, cfg).unlink(missing_ok=True)
    if show:
        _show(repo, windows_of(repo, cfg))
    return {"repo": repo["name"], "resumed": len(data["paused"])}


# ------------------------------------------------------------------ forget
def forget(ref: str, cfg: dict, force: bool = False) -> dict:
    """Close a repo and delete everything devpit keeps for it. Never the code."""
    repo = repo_mod.entry(ref, cfg)
    key = repo_mod.key_of(repo["id"])
    if repo_mod.owner(os.getpid(), cfg) == key:
        return _hand_off(repo, ["--forget"] + (["--force"] if force else []))
    resume(repo["id"], cfg)
    if repo_mod.processes(cfg).get(key):
        result = repo_mod.close_repo(repo["id"], cfg, force=force)
        if not result["closed"]:
            return dict(result, cache="forget")
    folder = repo_mod.folder(key, cfg)
    freed = 0
    if re.fullmatch(r"[0-9a-f]{10}", key) and folder.is_dir() and not folder.is_symlink():
        for root, _, files in os.walk(folder):          # links are not followed
            for name in files:
                try:
                    freed += os.lstat(os.path.join(root, name)).st_size
                except OSError:
                    pass
        shutil.rmtree(folder)                           # removes links, not their targets
    cockpit.remove(repo["id"], cfg)
    return {"repo": repo["name"], "closed": True, "left": [], "cache": "forget",
            "freed_mb": freed // (1024 * 1024)}


def _hand_off(repo: dict, flags: list[str]) -> dict:
    repo_mod.hand_off(["close", repo["id"], *flags])
    return {"repo": repo["name"], "closed": "handed off", "left": []}


def state_of(key: str, is_open: bool, cfg: dict) -> str:
    if is_open:
        return "session" if resting(key, cfg) else "open"
    return "deep" if saved(key, cfg) else "closed"
