"""The coding agent (opencode) on the shared model server, and its chats.

opencode already keeps chats per project. devpit adds what it lacks: every
installed model is offered to it, and a chat is copied into another repo only
when you ask for it. "User space" is your home folder: chats that belong to no
repo.
"""
from __future__ import annotations
import base64
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import models
from . import server

PROVIDER = "devpit"


class AgentError(Exception):
    """A request that cannot be satisfied, with a message fit to show the user."""


# -------------------------------------------------------------------- config
def config_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "opencode" / "opencode.json"


def provider(cfg: dict, found: list[dict]) -> dict:
    return {
        "name": "devpit (local)",
        "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": server.url(cfg) + "/v1", "apiKey": "local"},
        "models": {m["name"]: {"name": m["name"]} for m in found},
    }


def default_model(found: list[dict], current: str | None, wanted: str | None) -> str | None:
    """Which model the agent starts on. A choice of yours that is not ours stays."""
    names = [m["name"] for m in found]
    if wanted:
        if wanted not in names:
            raise AgentError(f"no model called {wanted}; installed: {', '.join(names) or 'none'}")
        return f"{PROVIDER}/{wanted}"
    if current and not current.startswith(PROVIDER + "/"):
        return current
    if current and current.split("/", 1)[1] in names:
        return current
    # The largest installed model is the one meant for agent work.
    return f"{PROVIDER}/{max(found, key=lambda m: m['gb'])['name']}" if found else None


def sync_config(cfg: dict, model: str | None = None) -> dict:
    """Offer the installed models to opencode. Everything else in its config stays."""
    path = config_path()
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        data = {"$schema": "https://opencode.ai/config.json"}
    except ValueError as e:
        raise AgentError(f"{path} is not plain JSON ({e}); devpit will not overwrite it")
    before = json.dumps(data, sort_keys=True)
    found = models.installed(cfg)
    data.setdefault("providers", {})[PROVIDER] = provider(cfg, found)
    chosen = default_model(found, data.get("model"), model)
    if chosen:
        data["model"] = chosen
    elif str(data.get("model", "")).startswith(PROVIDER + "/"):
        del data["model"]                  # the last local model is gone
    changed = json.dumps(data, sort_keys=True) != before
    if changed:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and not path.with_name("opencode.json.before-devpit").exists():
            shutil.copy2(path, path.with_name("opencode.json.before-devpit"))
        path.write_text(json.dumps(data, indent=2) + "\n")
    return {"changed": changed, "path": str(path), "model": data.get("model")}


def current_model() -> str | None:
    """The installed model the agent starts on, if it is one of devpit's."""
    try:
        chosen = str(json.loads(config_path().read_text()).get("model", ""))
    except (OSError, ValueError, AttributeError):
        return None
    return chosen[len(PROVIDER) + 1:] if chosen.startswith(PROVIDER + "/") else None


def models_changed(cfg: dict) -> None:
    """After a model is added or removed, tell the server and the agent."""
    if server.running():
        if models.installed(cfg):
            server.start(cfg)              # restarts, so the list is current
        else:
            server.stop()
    if shutil.which("opencode"):
        sync_config(cfg)


def _opencode() -> str:
    exe = shutil.which("opencode")
    if not exe:
        raise AgentError("opencode is not installed (Arch: pacman -S opencode)")
    return exe


def start(folder: Path, cfg: dict, model: str | None = None, extra: list[str] | None = None) -> None:
    """Replace this process with the agent, working in `folder`."""
    exe = _opencode()
    server.start(cfg)
    result = sync_config(cfg, model)
    if result["changed"]:
        subprocess.run([exe, "reload"], capture_output=True, timeout=60, cwd=folder)
    os.chdir(folder)
    os.execv(exe, ["opencode", *(extra or [])])


# --------------------------------------------------------------------- chats
def _run(args: list[str], folder: Path, timeout: float = 90) -> str:
    r = subprocess.run([_opencode(), *args, "--standalone"], cwd=folder, capture_output=True,
                       text=True, timeout=timeout)
    if r.returncode:
        raise AgentError((r.stderr or r.stdout).strip()[-400:] or "opencode failed")
    return r.stdout


def chats(folder: Path) -> list[dict]:
    """The chats belonging to one folder's project, newest first."""
    out = _run(["session", "list", "--format", "json"], folder).strip()
    return json.loads(out) if out else []


def export(folder: Path, chat_id: str) -> dict:
    return json.loads(_run(["session", "export", chat_id], folder, timeout=180))


def prepare_import(data: dict, folder: Path) -> dict:
    """An export, rewritten as a new chat that belongs to `folder`."""
    if not isinstance(data.get("info"), dict) or not isinstance(data.get("messages"), list):
        raise AgentError("that is not a chat export")

    def fresh(old: str) -> str:
        return f"{old.split('_')[0]}_{secrets.token_hex(13)}"

    info = dict(data["info"], id=fresh(data["info"]["id"]), location={"directory": str(folder)})
    info.pop("parentID", None)
    info.pop("fork", None)
    messages = [dict(m, id=fresh(m["id"])) for m in data["messages"]]
    return {"info": info, "messages": messages, "location": {"directory": str(folder)}}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def import_chat(data: dict, folder: Path) -> str:
    """Copy a chat into `folder`. Returns the new chat's id.

    A long chat does not fit on a command line, so this goes over a private
    opencode server that lives only for the one request.
    """
    body = json.dumps(prepare_import(data, folder)).encode()
    port, password = _free_port(), secrets.token_urlsafe(24)
    env = dict(os.environ, OPENCODE_PASSWORD=password, OPENCODE_SERVER_PASSWORD=password)
    proc = subprocess.Popen([_opencode(), "serve", "--port", str(port)], cwd=folder, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    auth = "Basic " + base64.b64encode(f"opencode:{password}".encode()).decode()
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/experimental/session/import", body,
                                 {"Content-Type": "application/json", "Authorization": auth})
    try:
        deadline = time.time() + 30
        while True:
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.load(r)["data"]["id"]
            except urllib.error.HTTPError as e:
                raise AgentError(f"opencode refused the import: {e.code} {e.read()[:200].decode(errors='replace')}")
            except (urllib.error.URLError, ConnectionError):
                if time.time() > deadline or proc.poll() is not None:
                    raise AgentError("opencode's server did not come up")
                time.sleep(0.3)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)    # our own group, nothing else
            proc.wait(timeout=10)
