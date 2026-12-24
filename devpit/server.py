"""The one model server every app on the machine shares.

llama.cpp's server in router mode, run as a transient systemd user unit on
localhost. It speaks the OpenAI API, so any app can point at it. It loads a model
when something asks for it, keeps one at a time and drops it when idle.

The unit has a memory ceiling and is marked as the first thing to kill when the
machine runs out of memory, so a model that is too big takes down the server and
nothing else.

`enable` keeps the same server as a unit that starts at login, so other apps can
count on it. Idle, it holds about 0.1 GB of RAM and no graphics memory.
"""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config as cfg_mod
from . import models
from . import repomode

UNIT = "devpit-llm"
KEEP_FREE_GB = 6          # RAM the server may never take, for the desktop
MIN_FREE_GB = 4           # refuse to start with less than this available
IDLE_SECONDS = 900
# How long a model may think before it answers, for each speed setting.
THINKING = {"fast": ["reasoning = off"], "balanced": ["reasoning-budget = 2048"], "best": []}


class ServerError(Exception):
    """A request that cannot be satisfied, with a message fit to show the user."""


def url(cfg: dict) -> str:
    return f"http://127.0.0.1:{cfg['llm_port']}"


def _meminfo(key: str) -> float:
    """A /proc/meminfo value in GiB."""
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(key + ":"):
            return int(line.split()[1]) / 1048576
    return 0.0


def preset_path(cfg: dict) -> Path:
    return cfg_mod.data_dir(cfg) / "llm-models.ini"


def preset_text(found: list[dict], cfg: dict) -> str:
    """llama.cpp's model list. [*] applies to every model."""
    lines = ["version = 1", "", "[*]", f"ctx-size = {cfg['llm_context']}", "parallel = 1",
             "flash-attn = on", "cache-type-k = q8_0", "cache-type-v = q8_0", "jinja = true",
             *THINKING.get(cfg.get("speed"), []), ""]
    for m in found:
        lines += [f"[{m['name']}]", f"model = {m['path']}"]
        if m["mmproj"]:
            # Images are read on the CPU: GPU memory is better spent on the model.
            lines += [f"mmproj = {m['mmproj']}", "no-mmproj-offload = true"]
        lines.append("")
    return "\n".join(lines)


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=60)


def unit_active(unit: str) -> bool:
    return _systemctl("is-active", "--quiet", unit).returncode == 0


def running() -> bool:
    return unit_active(UNIT)


def limits() -> list[str]:
    """systemd-run options that keep a model server from taking the machine down:
    a ceiling below what the desktop needs, and first in line to be killed."""
    cap = max(int(_meminfo("MemTotal") - KEEP_FREE_GB), MIN_FREE_GB)
    return ["-p", f"MemoryMax={cap}G", "-p", "MemorySwapMax=1G", "-p", "OOMScoreAdjust=900"]


def _get(cfg: dict, path: str, body: dict | None = None, timeout: float = 5):
    req = urllib.request.Request(url(cfg) + path, json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def ask(cfg: dict, path: str, body: dict, timeout: float = 600) -> dict:
    """One request to the running server."""
    return _get(cfg, path, body, timeout)


def healthy(cfg: dict) -> bool:
    try:
        _get(cfg, "/health", timeout=2)
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def serve_command(cfg: dict) -> list[str]:
    return [shutil.which("llama-server") or "llama-server",
            "--models-preset", str(preset_path(cfg)), "--models-max", "1",
            "--sleep-idle-seconds", str(IDLE_SECONDS),
            "--host", "127.0.0.1", "--port", str(cfg["llm_port"])]


def command(cfg: dict) -> list[str]:
    """The systemd-run line that starts the server for this session."""
    return ["systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}", *limits(), *serve_command(cfg)]


def unit_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "systemd" / "user" / f"{UNIT}.service"


def unit_text(cfg: dict) -> str:
    def quoted(arg: str) -> str:            # systemd gives these characters meanings of their own
        for old, new in (("\\", "\\\\"), ('"', '\\"'), ("%", "%%"), ("$", "$$")):
            arg = arg.replace(old, new)
        return f'"{arg}"'

    exec_line = " ".join(quoted(a) for a in serve_command(cfg))
    settings = "\n".join(limits()[1::2])
    return ("# written by devpit; `devpit server disable` removes it\n"
            "[Unit]\nDescription=devpit local model server\n\n"
            f"[Service]\nExecStart={exec_line}\nRestart=on-failure\n{settings}\n\n"
            "[Install]\nWantedBy=default.target\n")


def enable(cfg: dict) -> dict:
    """Keep the server: start it now and at every login."""
    _require(cfg)
    stop()
    preset_path(cfg).write_text(preset_text(models.installed(cfg), cfg))
    path = unit_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(cfg))
    _systemctl("daemon-reload")
    r = _systemctl("enable", "--now", UNIT)
    if r.returncode:
        path.unlink()
        _systemctl("daemon-reload")
        raise ServerError(r.stderr.strip() or "systemctl enable failed")
    return {"enabled": True, "unit": str(path)}


def disable() -> dict:
    path = unit_file()
    if not path.is_file():
        return {"enabled": False, "was": False}
    _systemctl("disable", "--now", UNIT)
    path.unlink()
    _systemctl("daemon-reload")
    return {"enabled": False, "was": True}


def _require(cfg: dict) -> None:
    if not shutil.which("llama-server"):
        raise ServerError("llama-server is not installed (Arch: pacman -S llama-cpp ggml-cuda)")
    if not models.installed(cfg):
        raise ServerError("no models yet: devpit model add <owner/model-GGUF>")


def start(cfg: dict) -> dict:
    """Start the server, or restart it when the list of models changed."""
    _require(cfg)
    text = preset_text(models.installed(cfg), cfg)
    preset = preset_path(cfg)
    unchanged = preset.is_file() and preset.read_text() == text
    if running():
        if unchanged:
            return {"started": False, "url": url(cfg)}
        stop()
    free = _meminfo("MemAvailable")
    if free < MIN_FREE_GB:
        raise ServerError(f"only {free:.1f} GB of RAM is free; close something first")
    preset.write_text(text)
    if unit_file().is_file():
        r = _systemctl("start", UNIT)
    else:
        r = subprocess.run(command(cfg), capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise ServerError(r.stderr.strip() or "systemd-run failed")
    for _ in range(60):
        if healthy(cfg):
            return {"started": True, "url": url(cfg)}
        if not running():
            break
        time.sleep(0.5)
    raise ServerError(f"the server did not come up; see: journalctl --user -u {UNIT}")


def stop() -> dict:
    was = running()
    if was:
        _systemctl("stop", UNIT)
    return {"stopped": was}


def loaded(cfg: dict) -> list[str]:
    try:
        rows = _get(cfg, "/models")["data"]
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return []
    return [r["id"] for r in rows if (r.get("status") or {}).get("value") in ("loaded", "loading", "sleeping")]


def unload(cfg: dict) -> list[str]:
    """Free the GPU without stopping the server."""
    names = loaded(cfg)
    for name in names:
        try:
            _get(cfg, "/models/unload", {"model": name}, timeout=60)
        except (urllib.error.URLError, OSError, ValueError):
            pass
    # The server answers before the model is gone; wait so the caller sees it gone.
    deadline = time.monotonic() + 30
    while names and time.monotonic() < deadline and set(names) & set(loaded(cfg)):
        time.sleep(0.2)
    return names


def memory_gb() -> float:
    """RAM the server's processes hold now. The unit's own counter also includes
    the model file lingering in the disk cache, which the system takes back freely."""
    group = _systemctl("show", UNIT, "-p", "ControlGroup", "--value").stdout.strip()
    try:
        pids = [int(p) for p in Path(f"/sys/fs/cgroup{group}/cgroup.procs").read_text().split()]
    except (OSError, ValueError):
        return 0.0
    return repomode.ram_mb(pids) / 1024


def graphics_card() -> dict | None:
    """GPU memory and temperature, where nvidia-smi can say."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10)
        # this driver reports the temperature with decimals
        used, total, temp = (round(float(x)) for x in out.stdout.strip().splitlines()[0].split(","))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    return {"used_mib": used, "total_mib": total, "temp_c": temp}


def status(cfg: dict, gpu: bool = True) -> dict:
    """`gpu=False` skips the graphics card: asking wakes a sleeping laptop GPU, so
    a screen that keeps polling should only ask while it shows the answer."""
    up = running()
    return {"running": up, "at_login": unit_file().is_file(), "url": url(cfg), "loaded": loaded(cfg) if up else [],
            "memory_gb": round(memory_gb() if up else 0.0, 1),
            "ram_free_gb": round(_meminfo("MemAvailable"), 1), "ram_total_gb": round(_meminfo("MemTotal"), 1),
            "gpu": graphics_card() if gpu else None}
