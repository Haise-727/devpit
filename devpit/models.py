"""Local language models: one store that every app on the machine shares.

    <model_store>/llm/<name>/<file>.gguf

The folder name is the model's name everywhere: in the server, in the agent and
on the command line. An `mmproj` file next to the model gives it image input.
"""
from __future__ import annotations
import hashlib
import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from . import config as cfg_mod

HUB = "https://huggingface.co"
# A quant is a smaller, slightly less exact copy of a model. Best first.
QUANTS = ["Q4_K_M", "Q4_K_S", "IQ4_XS", "Q3_K_XL", "Q3_K_L", "Q3_K_M", "Q3_K_S", "IQ3_S", "Q2_K"]
_PART = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$")


class ModelError(Exception):
    """A request that cannot be satisfied, with a message fit to show the user."""


def llm_dir(cfg: dict) -> Path:
    return cfg_mod.expand(cfg["model_store"]) / "llm"


# ------------------------------------------------------------------- machine
def hardware() -> dict:
    """RAM and GPU memory in GB (10^9 bytes, the unit model sizes are given in)."""
    ram = 0.0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal:"):
                ram = int(line.split()[1]) * 1024 / 1e9
    except OSError:
        pass
    vram = 0.0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.split()
        vram = int(out[0]) * 1024 * 1024 / 1e9
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        pass
    return {"ram_gb": round(ram, 1), "vram_gb": round(vram, 1)}


def budget_gb(hw: dict | None = None) -> float:
    """The largest model file this machine can run and still be usable for other work."""
    hw = hw or hardware()
    return round(0.85 * hw["vram_gb"] + 0.45 * hw["ram_gb"], 1)


# ----------------------------------------------------------------- installed
def installed(cfg: dict) -> list[dict]:
    root = llm_dir(cfg)
    if not root.is_dir():
        return []
    out = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        ggufs = sorted(folder.glob("*.gguf"))
        models = [f for f in ggufs if "mmproj" not in f.name.lower()]
        if not models:
            continue
        parts = [f for f in models if _PART.search(f.name)]
        main = parts[0] if parts else max(models, key=lambda f: f.stat().st_size)
        mmproj = next((f for f in ggufs if "mmproj" in f.name.lower()), None)
        size = sum(f.stat().st_size for f in (parts or [main]))
        out.append({"name": folder.name, "path": str(main),
                    "mmproj": str(mmproj) if mmproj else None, "gb": round(size / 1e9, 1)})
    return out


# ------------------------------------------------------------------- the hub
def _open(url: str, headers: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": "devpit", **(headers or {})})
    return urllib.request.urlopen(req, timeout=60)


def list_files(repo: str) -> list[dict]:
    """The .gguf files a Hugging Face repo offers."""
    return [f for f in tree(repo) if f["path"].endswith(".gguf")]


def tree(repo: str) -> list[dict]:
    """Every file in a Hugging Face repo: path, size and sha256."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ModelError(f"'{repo}' is not a repo name like owner/model-GGUF")
    try:
        with _open(f"{HUB}/api/models/{repo}/tree/main?recursive=true") as r:
            entries = json.load(r)
    except urllib.error.HTTPError as e:
        raise ModelError(f"{repo}: the hub answered {e.code} (check the name; some repos need a login)")
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ModelError(f"could not reach the hub: {e}")
    return [{"path": f["path"], "size": f.get("size", 0), "sha256": (f.get("lfs") or {}).get("oid")}
            for f in entries if f.get("type") == "file"]


def choices(files: list[dict]) -> list[dict]:
    """One entry per downloadable model: the parts of a split model count as one."""
    groups: dict[str, list[dict]] = {}
    for f in files:
        if "mmproj" in f["path"].lower() or "mtp" in f["path"].lower():
            continue
        groups.setdefault(_PART.sub(".gguf", f["path"]), []).append(f)
    return [{"name": name, "gb": round(sum(f["size"] for f in parts) / 1e9, 2),
             "files": sorted(parts, key=lambda f: f["path"])}
            for name, parts in sorted(groups.items())]


def pick(options: list[dict], budget: float, quant: str | None = None) -> dict:
    """The quant to download: the one asked for, else the best that fits."""
    def is_quant(option, q):
        return re.search(rf"[-._]{re.escape(q)}\.gguf$", option["name"], re.I)

    if not options:
        raise ModelError("that repo has no .gguf model files")
    if quant:
        hit = next((o for o in options if is_quant(o, quant)), None)
        if not hit:
            raise ModelError(f"no {quant} file; it has: " + ", ".join(o["name"] for o in options))
        return hit
    for q in QUANTS:
        for o in options:
            if is_quant(o, q) and o["gb"] <= budget:
                return o
    # None of the usual sizes: the largest that fits is the closest to the original.
    fits = [o for o in options if o["gb"] <= budget]
    if fits and not any(is_quant(o, q) for o in options for q in QUANTS):
        return max(fits, key=lambda o: o["gb"])
    smallest = min(options, key=lambda o: o["gb"])
    raise ModelError(f"nothing fits this machine ({budget} GB); the smallest is "
                     f"{smallest['name']} at {smallest['gb']} GB. Use --quant to force one.")


def default_name(repo: str) -> str:
    return re.sub(r"[-_.]?gguf$", "", repo.split("/")[1], flags=re.I).lower()


def plan(repo: str, cfg: dict, quant: str | None = None, name: str | None = None) -> dict:
    """What `add` would download. Nothing is written."""
    return todo_for(repo, cfg, pick(choices(list_files(repo)), budget_gb(), quant), name)


def todo_for(repo: str, cfg: dict, option: dict, name: str | None = None) -> dict:
    """The download of one of a repo's `choices`, under a safe folder name."""
    name = name or default_name(repo)
    if not re.fullmatch(r"[\w.-]+", name) or name.startswith("."):
        raise ModelError(f"'{name}' cannot be used as a model name")
    return {"repo": repo, "name": name, "gb": option["gb"], "files": option["files"],
            "folder": str(llm_dir(cfg) / name)}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 22):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, size: int, sha256: str | None, progress=None) -> None:
    """Download to dest.part, resuming what is there; rename once the checksum matches."""
    if dest.is_file() and dest.stat().st_size == size:
        return
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have < size:
        try:
            with _open(url, {"Range": f"bytes={have}-"} if have else None) as r:
                # A server that ignores Range sends the whole file again.
                mode = "ab" if have and r.status == 206 else "wb"
                have = have if mode == "ab" else 0
                with open(part, mode) as f:
                    while chunk := r.read(1 << 20):
                        f.write(chunk)
                        have += len(chunk)
                        if progress:
                            progress(dest.name, have, size)
        except (urllib.error.URLError, OSError) as e:
            raise ModelError(f"download stopped ({e}); run the same command to continue")
    if part.stat().st_size != size:
        raise ModelError("download is incomplete; run the same command to continue")
    if sha256 and _sha256(part) != sha256:
        part.unlink()
        raise ModelError(f"{dest.name} does not match the publisher's checksum; deleted it")
    part.replace(dest)


def vision_plan(name: str, repo: str, cfg: dict) -> dict:
    """The part that lets a model see pictures (mmproj), for one you have."""
    model = next((m for m in installed(cfg) if m["name"] == name), None)
    if not model:
        raise ModelError(f"no model called {name}")
    parts = [f for f in list_files(repo) if "mmproj" in f["path"].lower()]
    if not parts:
        raise ModelError(f"{repo} has no vision part (an mmproj file)")
    best = min(parts, key=lambda f: f["size"])
    return {"repo": repo, "name": name, "gb": round(best["size"] / 1e9, 2), "files": [best],
            "folder": str(Path(model["path"]).parent)}


def add(todo: dict, progress=None) -> dict:
    """Download what `plan` described."""
    folder = Path(todo["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free
    if free < todo["gb"] * 1e9 + 5e9:
        raise ModelError(f"not enough space: {free / 1e9:.0f} GB free, {todo['gb']} GB needed")
    for f in todo["files"]:
        download(f"{HUB}/{todo['repo']}/resolve/main/{f['path']}", folder / Path(f["path"]).name,
                 f["size"], f["sha256"], progress)
    return {"name": todo["name"], "folder": str(folder), "gb": todo["gb"]}


def remove(name: str, cfg: dict) -> dict:
    hit = next((m for m in installed(cfg) if m["name"] == name), None)
    if not hit:
        raise ModelError(f"no model called {name}")
    shutil.rmtree(llm_dir(cfg) / name)
    return {"removed": name, "gb": hit["gb"]}
