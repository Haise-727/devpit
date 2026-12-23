"""The one model server every app on the machine shares.

llama.cpp's server in router mode, run as a transient systemd user unit on
localhost. It speaks the OpenAI API, so any app can point at it. It loads a model
when something asks for it, keeps one at a time and drops it when idle.

The unit has a memory ceiling and is marked as the first thing to kill when the
machine runs out of memory, so a model that is too big takes down the server and
nothing else.
"""
from __future__ import annotations
import json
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
             "flash-attn = on", "cache-type-k = q8_0", "cache-type-v = q8_0", "jinja = true", ""]
    for m in found:
        lines += [f"[{m['name']}]", f"model = {m['path']}"]
        if m["mmproj"]:
            # Images are read on the CPU: GPU memory is better spent on the model.
            lines += [f"mmproj = {m['mmproj']}", "no-mmproj-offload = true"]
        lines.append("")
    return "\n".join(lines)


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True, timeout=60)


def running() -> bool:
    return _systemctl("is-active", "--quiet", UNIT).returncode == 0


def _get(cfg: dict, path: str, body: dict | None = None, timeout: float = 5):
    req = urllib.request.Request(url(cfg) + path, json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def healthy(cfg: dict) -> bool:
    try:
        _get(cfg, "/health", timeout=2)
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False


def command(cfg: dict) -> list[str]:
    """The systemd-run line that starts the server."""
    cap = max(int(_meminfo("MemTotal") - KEEP_FREE_GB), MIN_FREE_GB)
    return ["systemd-run", "--user", "--quiet", "--collect", f"--unit={UNIT}",
            "-p", f"MemoryMax={cap}G", "-p", "MemorySwapMax=1G", "-p", "OOMScoreAdjust=900",
            shutil.which("llama-server") or "llama-server",
            "--models-preset", str(preset_path(cfg)), "--models-max", "1",
            "--sleep-idle-seconds", str(IDLE_SECONDS),
            "--host", "127.0.0.1", "--port", str(cfg["llm_port"])]


def start(cfg: dict) -> dict:
    """Start the server, or restart it when the list of models changed."""
    if not shutil.which("llama-server"):
        raise ServerError("llama-server is not installed (Arch: pacman -S llama-cpp ggml-cuda)")
    found = models.installed(cfg)
    if not found:
        raise ServerError("no models yet: devpit model add <owner/model-GGUF>")
    text = preset_text(found, cfg)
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
    return {"running": up, "url": url(cfg), "loaded": loaded(cfg) if up else [],
            "memory_gb": round(memory_gb() if up else 0.0, 1),
            "ram_free_gb": round(_meminfo("MemAvailable"), 1), "gpu": graphics_card() if gpu else None}
