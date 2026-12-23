"""Coding agents: what is running, what each Claude Code session is waiting for,
and how much of the plan is used.

Claude Code sessions report themselves through hooks (`devpit agent setup`);
every other agent is found by its process. A desktop shell can watch
state_path() to say when a session needs you.
"""
from __future__ import annotations
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import config as cfg_mod

KNOWN = ["claude", "codex", "aider", "gemini", "opencode", "crush", "goose",
         "cursor-agent", "copilot", "qwen", "amp"]
ASKING = {"permission_prompt", "elicitation_dialog", "elicitation_url_dialog", "agent_needs_input"}
NO_HOOK = "DEVPIT_NO_HOOK"  # set by anything that runs claude for its own use


def state_path(cfg: dict | None = None) -> Path:
    return cfg_mod.data_dir(cfg) / "agents.json"


# ------------------------------------------------------------------ processes
def parents(pid: int) -> list[tuple[int, str]]:
    """pid and its ancestors, nearest first, as (pid, name)."""
    chain = []
    while pid > 1 and len(chain) < 32:
        try:
            with open(f"/proc/{pid}/stat") as f:
                stat = f.read()
            name = stat[stat.find("(") + 1:stat.rfind(")")]
            chain.append((pid, name))
            pid = int(stat.rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            break
    return chain


def _cpu_ticks(pid: int) -> int:
    try:
        with open(f"/proc/{pid}/stat") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return int(fields[11]) + int(fields[12])
    except (OSError, IndexError, ValueError):
        return 0


def _processes(wanted: set[str]) -> list[dict]:
    found = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            with open(f"/proc/{entry}/cmdline", "rb") as f:
                argv = f.read().split(b"\0")
            cwd = os.readlink(f"/proc/{entry}/cwd")
        except OSError:
            continue
        # "codex", or a script run by an interpreter: "node /usr/bin/gemini"
        names = [os.path.basename(a.decode(errors="ignore")) for a in argv[:2] if a]
        hit = next((n for n in names if n in wanted), None)
        if hit:
            found[int(entry)] = {"command": hit, "cwd": cwd, "pid": int(entry),
                                 "pids": [p for p, _ in parents(int(entry))]}
    # An agent often starts itself again as a child: keep the outermost one.
    return [p for p in found.values() if not any(x in found for x in p["pids"][1:])]


def running(names: list[str] | None = None, cfg: dict | None = None, sample: float = 0.5) -> list[dict]:
    """Agents running now, each with a state: needs, working or idle.

    A session that reports through hooks gives its own state; anything else
    is working when it used CPU during the sample.
    """
    found = _processes(set(names or KNOWN))
    before = {p["pid"]: _cpu_ticks(p["pid"]) for p in found}
    if before:
        time.sleep(sample)
    reported = {}
    for s in sessions(cfg).values():
        reported[s.get("pid")] = {"needs": "needs", "failed": "needs",
                                  "working": "working"}.get(s.get("state"), "idle")
    for p in found:
        busy = _cpu_ticks(p["pid"]) - before[p["pid"]] > 2
        p["state"] = reported.get(p["pid"]) or ("working" if busy else "idle")
    return found


# ------------------------------------------------------------------- sessions
def sessions(cfg: dict | None = None) -> dict:
    try:
        return json.loads(state_path(cfg).read_text())["sessions"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _update(change, cfg: dict | None = None) -> None:
    """Run change(sessions) on the state file under a lock; write if it says so."""
    path = state_path(cfg)
    with open(path.with_suffix(".lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = sessions(cfg)
        if not change(data):
            return
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"sessions": data}))
        os.replace(tmp, path)


def prune(cfg: dict | None = None) -> None:
    """Drop sessions whose process is gone: a closed terminal says nothing."""
    def change(data):
        dead = [k for k, s in data.items()
                if not (s.get("pid") and os.path.exists(f"/proc/{s['pid']}"))]
        for k in dead:
            del data[k]
        return bool(dead)
    _update(change, cfg)


def _next_state(event: dict) -> tuple[str, str] | None:
    """(state, detail) this event puts the session in, or None to leave it."""
    name = event.get("hook_event_name")
    tool = event.get("tool_name", "")
    if name == "SessionStart":
        # Compacting happens in the middle of a turn.
        return None if event.get("source") == "compact" else ("idle", "")
    if name == "UserPromptSubmit":
        return "working", ""
    if name == "PermissionRequest":
        return "needs", f"wants to use {tool}" if tool else "needs your permission"
    if name == "PreToolUse" and tool in ("AskUserQuestion", "ExitPlanMode"):
        return "needs", "has a question" if tool == "AskUserQuestion" else "has a plan ready"
    if name == "PostToolUse":
        return "working", ""
    if name == "Notification" and event.get("notification_type") in ASKING:
        return "needs", "needs you"
    if name == "Stop":
        return "done", "finished"
    if name == "StopFailure":
        return "failed", str(event.get("error") or "stopped with an error").replace("_", " ")
    if name == "Interrupt":
        return "idle", ""
    return None


def handle(event: dict, cfg: dict | None = None) -> None:
    """Record one hook event."""
    sid = event.get("session_id")
    if not sid:
        return
    name = event.get("hook_event_name")
    if name == "SessionEnd":
        _update(lambda data: data.pop(sid, None) is not None, cfg)
        return
    # A subagent's tool calls say nothing about whether the session waits on you.
    # The exception: a tool of its own running means you answered what it asked.
    subagent = bool(event.get("agent_id"))
    if subagent and name not in ("PermissionRequest", "PostToolUse"):
        return
    new = _next_state(event)
    if not new:
        return

    def change(data):
        old = data.get(sid)
        if subagent and name == "PostToolUse" and not (old and old["state"] == "needs"):
            return False
        if old and (old["state"], old["detail"]) == new:
            return False
        # The permission notification repeats what PermissionRequest said.
        if old and old["state"] == new[0] == "needs" and name == "Notification":
            return False
        chain = parents(os.getppid())
        pid = next((p for p, n in chain if n == "claude"), chain[0][0] if chain else 0)
        data[sid] = {
            "state": new[0], "detail": new[1], "cwd": event.get("cwd", ""),
            "at": int(time.time()), "seq": time.time_ns() // 1000,
            "pid": pid, "pids": [p for p, _ in chain],
        }
        return True

    _update(change, cfg)


def hook() -> None:
    """Read one event from stdin. Never fails: a hook must not hold up a session."""
    if os.environ.get(NO_HOOK):
        return
    try:
        handle(json.load(sys.stdin))
    except Exception:
        pass


# ---------------------------------------------------------------------- setup
MARK = "agent hook >/dev/null 2>&1; true # devpit"
# Claude Code may not have ~/.local/bin on PATH. Silent and always successful:
# what a hook prints on some events is added to the prompt.
COMMAND = ('d="$HOME/.local/bin/devpit"; [ -x "$d" ] || d=$(command -v devpit); '
           f'[ -n "$d" ] && "$d" {MARK}')
OLD_MARKS = ["quickshell/ashura/scripts/ashura/agent-hook"]  # the first home of these hooks
EVENTS = {  # event -> matcher ("" matches everything)
    "SessionStart": "", "UserPromptSubmit": "", "PermissionRequest": "",
    "PreToolUse": "AskUserQuestion|ExitPlanMode", "PostToolUse": "",
    "Notification": "", "Stop": "", "StopFailure": "", "Interrupt": "", "SessionEnd": "",
}


def _without_ours(groups: list) -> list:
    kept = []
    for group in groups:
        hooks = [h for h in group.get("hooks", [])
                 if not any(m in h.get("command", "") for m in [MARK, *OLD_MARKS])]
        if hooks:
            kept.append(dict(group, hooks=hooks))
    return kept


def setup(remove: bool = False) -> dict:
    """Add the hooks to Claude Code's settings, or take them out.

    Everything else in the file is kept, and it is copied aside first.
    """
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    path = claude / "settings.json"
    try:
        settings = json.loads(path.read_text())
    except FileNotFoundError:
        settings = {}
    except ValueError as e:
        raise ValueError(f"{path} is not valid JSON ({e}); nothing changed")
    before = json.dumps(settings, sort_keys=True)

    hooks = settings.get("hooks", {})
    for event, matcher in EVENTS.items():
        groups = _without_ours(hooks.get(event, []))
        if not remove:
            group = {"hooks": [{"type": "command", "command": COMMAND, "timeout": 5}]}
            if matcher:
                group["matcher"] = matcher
            groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if hooks:
        settings["hooks"] = hooks
    else:
        settings.pop("hooks", None)

    result = {"settings": str(path), "changed": json.dumps(settings, sort_keys=True) != before,
              "copy": None}
    if result["changed"]:
        claude.mkdir(parents=True, exist_ok=True)
        if path.exists():
            copy = path.with_name(f"settings.json.before-devpit-{time.strftime('%Y%m%d-%H%M%S')}")
            shutil.copy2(path, copy)
            result["copy"] = str(copy)
        path.write_text(json.dumps(settings, indent=2) + "\n")
    return result


# ---------------------------------------------------------------------- usage
_LIMIT = re.compile(r"^Current (session|week)(?: \(([^)]*)\))?: (\d+)% used(?:.*?resets (.+?))?(?: \([^()]*\))?$")


def parse_limits(text: str) -> list[dict]:
    found = []
    for line in text.splitlines():
        m = _LIMIT.match(line.strip())
        if not m:
            continue
        span, scope, used, resets = m.groups()
        label = "Session" if span == "session" else "Week"
        if scope and scope != "all models":
            label += f" ({scope})"
        found.append({"label": label, "used": int(used), "resets": resets or ""})
    return found


def _limits() -> list[dict]:
    """As `claude -p /usage` reports them: a local command, no model call."""
    claude = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
    try:
        out = subprocess.run(
            [claude, "-p", "/usage", "--no-session-persistence"],
            capture_output=True, text=True, timeout=30, cwd=Path.home(),
            env=dict(os.environ, **{NO_HOOK: "1"}),
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_limits(out)


def _read_transcript(path: Path, since: float) -> list[list]:
    """[timestamp, message id, model, cwd, input, output, cache read] per reply."""
    rows = []
    with open(path, errors="ignore") as f:
        for line in f:
            if '"usage"' not in line:
                continue
            try:
                d = json.loads(line)
                if d.get("type") != "assistant":
                    continue
                m = d["message"]
                u = m["usage"]
                at = datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, TypeError):
                continue
            if at >= since:
                rows.append([at, m.get("id") or d.get("uuid"), m.get("model", "?"), d.get("cwd", ""),
                             u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
                             u.get("output_tokens", 0), u.get("cache_read_input_tokens", 0)])
    return rows


def tokens(cfg: dict | None = None) -> dict:
    """Today and the last 7 days, counted from Claude Code's transcripts."""
    cache_path = cfg_mod.data_dir(cfg) / "agent-usage.json"
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    today = midnight.timestamp()
    since = (midnight - timedelta(days=6)).timestamp()
    try:
        cache = json.loads(cache_path.read_text())
    except (OSError, ValueError):
        cache = {}
    kept, replies = {}, {}
    for path in (Path.home() / ".claude/projects").rglob("*.jsonl"):
        try:
            stat = path.stat()
        except OSError:
            continue
        if stat.st_mtime < since:
            continue
        key = str(path)
        entry = cache.get(key)
        if not entry or entry["size"] != stat.st_size or entry["mtime"] != stat.st_mtime:
            entry = {"size": stat.st_size, "mtime": stat.st_mtime, "rows": _read_transcript(path, since)}
        kept[key] = entry
        # A reply is written once per content block: the last copy has its totals.
        for row in entry["rows"]:
            replies[row[1]] = row
    cache_path.write_text(json.dumps(kept))

    def total(rows):
        return {"input": sum(r[4] for r in rows), "output": sum(r[5] for r in rows),
                "cached": sum(r[6] for r in rows), "replies": len(rows)}

    def top(rows, name):
        sums = {}
        for r in rows:
            sums[name(r)] = sums.get(name(r), 0) + r[4] + r[5]
        return [{"name": n, "tokens": t} for n, t in sorted(sums.items(), key=lambda x: -x[1])[:4] if t]

    week = [r for r in replies.values() if r[0] >= since]
    days = []
    for back in range(6, -1, -1):
        start = (midnight - timedelta(days=back)).timestamp()
        end = (midnight - timedelta(days=back - 1)).timestamp()
        days.append({"day": datetime.fromtimestamp(start).strftime("%a"),
                     "tokens": sum(r[4] + r[5] for r in week if start <= r[0] < end)})
    return {"today": total([r for r in week if r[0] >= today]), "week": total(week), "days": days,
            "projects": top(week, lambda r: os.path.basename(r[3].rstrip("/")) or "?"),
            "models": top(week, lambda r: r[2].removeprefix("claude-"))}


def usage(cfg: dict | None = None) -> dict:
    return {"limits": _limits(), "tokens": tokens(cfg), "at": int(time.time())}
