"""Firefox and VS Code of their own for cockpits.

A cockpit's windows stay open while you work elsewhere (the window manager
parks them). If they were windows of your everyday Firefox and VS Code, they
would keep those apps running after you close your own windows. Your own
windows would then count as closed rather than saved: opening the app again
gives a blank window, and after a reboot only the cockpit's windows come back.

So cockpits run their own copies: Firefox with a profile of its own and VS
Code with a data folder of its own, both under the data dir. Each is set up
once, from yours, so you stay signed in:

  Firefox   a copy of your profile without its session, caches and site
            storage (cookies, logins, bookmarks and extensions come along).
            It then lives its own life; changes do not flow either way.
  VS Code   your settings, keybindings and snippets are linked, so they stay
            shared; sign-ins and extension state are copied once. Extensions
            are shared anyway (~/.vscode/extensions).

Set "own_instances": false in the config to launch them as before.
"""
from __future__ import annotations
import configparser
import os
import shutil
from pathlib import Path

from . import config as cfg_mod

# VS Code builds and the folder under ~/.config each keeps its data in.
VSCODE_CONFIG = {"code": "Code", "code-oss": "Code - OSS", "codium": "VSCodium",
                 "code-insiders": "Code - Insiders"}
# Linked into the cockpit's VS Code, so a change on either side shows on both.
VSCODE_SHARED = ["settings.json", "keybindings.json", "snippets", "tasks.json", "mcp.json"]

# Left out of the Firefox copy: the session (the whole point), caches, crash
# data, and site storage (gigabytes; extension storage is kept, below).
FIREFOX_SKIP = {
    "sessionstore.jsonlz4", "sessionstore-backups", "sessionstore-logs", "sessionCheckpoints.json",
    "lock", ".parentlock", "cache2", "startupCache", "shader-cache", "thumbnails",
    "crashes", "minidumps", "datareporting", "saved-telemetry-pings",
    "Telemetry.FailedProfileLocks.txt",
    # caches that hold the old profile's absolute paths; Firefox rebuilds them
    "addonStartup.json.lz4",
}
# Opens the cockpit's pages, not whatever that profile showed last time.
FIREFOX_USER_JS = (
    "// devpit cockpit profile: start on the pages the cockpit opens, not the last session.\n"
    'user_pref("browser.startup.page", 1);\n'
)


def enabled(cfg: dict) -> bool:
    return cfg.get("own_instances", True)


# ------------------------------------------------------------------ Firefox
def firefox_profile(cfg: dict) -> Path:
    return cfg_mod.data_dir(cfg) / "firefox"


def default_firefox_profile() -> Path | None:
    """The profile your plain `firefox` starts with, or None."""
    for base in (Path.home() / ".mozilla/firefox", Path.home() / ".config/mozilla/firefox"):
        ini = base / "profiles.ini"
        if not ini.is_file():
            continue
        p = configparser.ConfigParser()
        try:
            p.read(ini)
        except configparser.Error:
            continue
        # The install's own default wins; older files only mark Default=1.
        picks = [p[s]["Default"] for s in p.sections() if s.startswith("Install") and "Default" in p[s]]
        for s in p.sections():
            if s.startswith("Profile") and p[s].get("Default") == "1" and "Path" in p[s]:
                picks.append(p[s]["Path"])
        for path in picks:
            d = Path(path) if os.path.isabs(path) else base / path
            if (d / "prefs.js").is_file():
                return d
    return None


def _firefox_ignore(src_dir: str, names: list[str]) -> set[str]:
    here = Path(src_dir)
    skip = {n for n in names if n in FIREFOX_SKIP}
    if here.name == "storage":
        # Only what extensions and Firefox itself keep; not every site's data.
        skip |= {n for n in names if n not in ("default", "permanent")}
    if here.name == "default" and here.parent.name == "storage":
        skip |= {n for n in names if not n.startswith("moz-extension")}
    return skip


def ensure_firefox(cfg: dict) -> Path:
    """The cockpit's Firefox profile, copied from yours the first time."""
    prof = firefox_profile(cfg)
    if not prof.exists():
        src = default_firefox_profile()
        tmp = prof.with_name(prof.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        if src:
            shutil.copytree(src, tmp, ignore=_firefox_ignore, symlinks=True,
                            ignore_dangling_symlinks=True)
        else:
            tmp.mkdir(parents=True)
        os.replace(tmp, prof)
    (prof / "user.js").write_text(FIREFOX_USER_JS)
    return prof


def firefox_running(prof: Path) -> bool:
    """Whether a Firefox has this profile open: its lock names the process."""
    try:
        target = os.readlink(prof / "lock")         # "host:+PID"
        pid = int(target.rsplit("+", 1)[1])
        os.kill(pid, 0)
        return True
    except (OSError, ValueError, IndexError):
        return False


# ------------------------------------------------------------------ VS Code
def vscode_dir(cfg: dict, binary: str) -> Path:
    suffix = "" if binary == "code" else "-" + binary
    return cfg_mod.data_dir(cfg) / f"vscode{suffix}"


def ensure_vscode(cfg: dict, binary: str) -> Path:
    """The cockpit's VS Code data folder: settings linked, sign-ins copied once."""
    d = vscode_dir(cfg, binary)
    user = d / "User"
    user.mkdir(parents=True, exist_ok=True)
    mine = Path.home() / ".config" / VSCODE_CONFIG.get(binary, "Code") / "User"
    for name in VSCODE_SHARED:
        src, dst = mine / name, user / name
        if src.exists() and not dst.exists() and not dst.is_symlink():
            dst.symlink_to(src)
    # Sign-ins and extensions' saved state (not the window list, which is
    # storage.json): copied once, then each side keeps its own.
    state = mine / "globalStorage" / "state.vscdb"
    if state.is_file() and not (user / "globalStorage" / "state.vscdb").exists():
        (user / "globalStorage").mkdir(exist_ok=True)
        shutil.copy2(state, user / "globalStorage" / "state.vscdb")
    return d


# ------------------------------------------------------------------ commands
def own_instance(cmd: list[str], cfg: dict) -> list[str]:
    """The same command, pointed at the cockpit's own copy of the app."""
    if not cmd or not enabled(cfg):
        return cmd
    app = cmd[0]
    if app == "firefox" and "--profile" not in cmd and "-P" not in cmd:
        return [app, "--profile", str(ensure_firefox(cfg))] + cmd[1:]
    if app in VSCODE_CONFIG and "--user-data-dir" not in cmd:
        return [app, "--user-data-dir", str(ensure_vscode(cfg, app))] + cmd[1:]
    return cmd
