"""Configuration, with defaults that work on a machine that has never seen devpit.

Every key has a default, so the config file is optional and additive: a fresh
machine runs with no config at all, and ~/.config/devpit/config.json only needs
the keys you want to change.
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path

CONFIG_PATH = Path(os.environ.get("DEVPIT_CONFIG",
                                  Path.home() / ".config/devpit/config.json"))

LEVELS = ("fast", "balanced", "best")

DEFAULTS = {
    # Globs searched for repositories. A directory counts if it contains .git.
    # Common places for code; two levels under ~/Coding, so ~/Coding/Projects/x
    # and ~/Coding/college/x are both found. Set your own in the config file.
    "roots": ["~/Coding/*", "~/Coding/*/*", "~/Projects/*", "~/projects/*",
              "~/src/*", "~/code/*", "~/dev/*"],
    # Repos outside the roots that should still be tracked
    "extra_repos": [],
    "data_dir":  "~/.local/share/devpit",
    # Local models, shared by every app. Big: point it at a roomy drive.
    "model_store": "~/.local/share/devpit/models",
    "llm_port": 9931,           # llama.cpp's own default, so other apps find it
    "llm_context": 32768,       # tokens a chat can hold
    # How long a local model may think before it answers: "fast", "balanced" or "best".
    "speed": "balanced",
    # Thresholds for the flags in repos.py. Days.
    "stale_unpushed_days": 3,
    "stale_dirty_days": 7,
    "stash_pile": 3,
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONFIG_PATH.read_text()))
    except FileNotFoundError:
        pass
    except json.JSONDecodeError as e:
        # A broken config must not take the tool down - say so and use defaults.
        # stderr: stdout may be the JSON a panel is reading
        print(f"devpit: ignoring malformed {CONFIG_PATH}: {e}", file=sys.stderr, flush=True)
    return cfg


def save(updates: dict) -> None:
    """Change some keys of the config file and keep the rest."""
    try:
        data = json.loads(CONFIG_PATH.read_text())
    except FileNotFoundError:
        data = {}
    except ValueError as e:
        raise ValueError(f"{CONFIG_PATH} is not valid JSON ({e}); fix it first")
    data.update(updates)
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, CONFIG_PATH)


def expand(p: str) -> Path:
    return Path(os.path.expanduser(p))


def data_dir(cfg: dict | None = None) -> Path:
    cfg = cfg or load()
    d = expand(cfg["data_dir"])
    d.mkdir(parents=True, exist_ok=True)
    return d
