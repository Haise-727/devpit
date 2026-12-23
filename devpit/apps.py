"""A repo's own copies of Firefox and VS Code.

Each repo in repo mode gets a Firefox profile and a VS Code data folder of its
own, under <data dir>/repos/<key>/. That makes them separate programs: their
windows can be told apart, closing a repo cannot touch another one, and your
everyday Firefox and VS Code are left alone.

Both are set up once, from yours, so you stay signed in:

  Firefox   a copy of your profile without its session, caches and site
            storage (cookies, logins, bookmarks and extensions come along).
            It then keeps its own tabs; changes do not flow either way.
  VS Code   your settings, keybindings and snippets are linked, so they stay
            shared; sign-ins and extension state are copied once. Extensions
            are shared anyway (~/.vscode/extensions).

Set "own_instances": false in the config to use your everyday apps instead.
"""
from __future__ import annotations
import configparser
import os
import shutil
from pathlib import Path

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
# The repo's browser brings back its own tabs, like any browser you keep open.
FIREFOX_USER_JS = (
    "// devpit repo profile: restore this repo's tabs.\n"
    'user_pref("browser.startup.page", 3);\n'
    'user_pref("browser.shell.checkDefaultBrowser", false);\n'
)


def enabled(cfg: dict) -> bool:
    return cfg.get("own_instances", True)


# ------------------------------------------------------------------ Firefox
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


def ensure_firefox(folder: Path) -> Path:
    """The repo's Firefox profile in `folder`, copied from yours the first time."""
    prof = folder / "firefox"
    if not prof.exists():
        src = default_firefox_profile()
        tmp = prof.with_name("firefox.part")
        shutil.rmtree(tmp, ignore_errors=True)
        folder.mkdir(parents=True, exist_ok=True)
        if src:
            shutil.copytree(src, tmp, ignore=_firefox_ignore, symlinks=True,
                            ignore_dangling_symlinks=True)
        else:
            tmp.mkdir()
        os.replace(tmp, prof)
    (prof / "user.js").write_text(FIREFOX_USER_JS)
    return prof


def firefox_has_session(prof: Path) -> bool:
    """Whether this profile has tabs of its own to bring back."""
    return (prof / "sessionstore.jsonlz4").exists() or (prof / "sessionstore-backups").is_dir()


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
def ensure_vscode(folder: Path, binary: str) -> Path:
    """The repo's VS Code data folder: settings linked, sign-ins copied once."""
    d = folder / ("vscode" if binary == "code" else f"vscode-{binary}")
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
def own_instance(cmd: list[str], folder: Path) -> list[str]:
    """The same command, pointed at the repo's own copy of the app."""
    if not cmd:
        return cmd
    app = Path(cmd[0]).name
    if app == "firefox" and "--profile" not in cmd and "-P" not in cmd:
        return [cmd[0], "--profile", str(ensure_firefox(folder))] + cmd[1:]
    if app in VSCODE_CONFIG and "--user-data-dir" not in cmd:
        return [cmd[0], "--user-data-dir", str(ensure_vscode(folder, app))] + cmd[1:]
    return cmd
