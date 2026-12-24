"""The terminal interface: what `devpit` with no arguments opens.

Repos, models, chats and setup on one screen, for a machine without the Ashura
panels. It calls the same functions the commands do. Anything slow runs on a
thread, so the screen never freezes. Standard library only.
"""
from __future__ import annotations

import curses
import json
import locale
import os
import queue
import re
import shutil
import subprocess
import textwrap
import threading
import time
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import ai, cache, cockpit, config as cfg_mod, models, notes, repomode, repos, server
from .identity import remote_of, repo_id

TABS = ("Repos", "Models", "Chats", "Setup")
KEYS = {
    "Repos": "enter open  x close  s session  d deep  f forget  a agent  c chats  m mode  n note  q quit",
    "Models": "a add   enter use for agent   u unload   s server   d delete   q quit",
    "Chats": "enter resume   n new   i import   e export   u your own   q quit",
    "Setup": "enter change   r check again   tab next   q quit",
}
# A first model to offer, by the largest file the machine can run (GB).
STARTERS = ((17.8, "unsloth/Qwen3.6-35B-A3B-GGUF"),
            (5.7, "unsloth/Qwen3.5-9B-GGUF"),
            (0.0, "unsloth/Qwen3.5-4B-GGUF"))
LIVE_SECONDS = 4


# ------------------------------------------------------------ pure helpers
def clean(text) -> str:
    """Repo names, commit messages and chat titles can come from other people:
    keep control characters away from the terminal."""
    return "".join(c if c.isprintable() else " " for c in str(text))


def cells(text: str) -> int:
    """Screen columns `text` takes: wide characters take two, marks none."""
    return sum(0 if unicodedata.category(c) in ("Mn", "Me", "Cf")
               else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def fit(text: str, width: int) -> str:
    """`text` cut to `width` columns, with … when something was left out."""
    if cells(text) <= width:
        return text
    out, used = "", 1
    for c in text:
        used += cells(c)
        if used > width:
            break
        out += c
    return out + "…" if width > 0 else ""


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else many or word + 's'}"


def ago(when, now: float | None = None) -> str:
    """'3 h ago' from an ISO date or a millisecond timestamp."""
    if not when:
        return "never"
    if isinstance(when, (int, float)):
        then = when / 1000
    else:
        try:
            then = datetime.fromisoformat(when).timestamp()
        except ValueError:
            return str(when)
    s = max(0, (now or time.time()) - then)
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "min")):
        if s >= size:
            return f"{int(s // size)} {unit} ago"
    return "just now"


def size_text(mb: int) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb} MB"


def short(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def starter(budget: float) -> str:
    return next(repo for need, repo in STARTERS if budget >= need)


def parse_roots(text: str) -> list[str]:
    """Folders as a person types them, turned into what the scanner wants: a
    folder that holds repos gets /* added; a repo or a pattern stays as it is."""
    out = []
    for part in (p.strip().rstrip("/") for p in text.split(",")):
        if not part:
            continue
        if "*" not in part and not (cfg_mod.expand(part) / ".git").exists():
            part += "/*"
        out.append(part)
    return out


def merge_repos(scanned: list[dict], entries: list[dict], live: list[dict]) -> list[dict]:
    """One row per checkout: git state, whether it is in repo mode, what is open.
    Open repos first, then the others in repo mode, then the rest."""
    by_path = {os.path.realpath(e["path"]): e for e in entries}
    state = {r["id"]: r for r in live}
    rows = []
    for r in scanned:
        rows.append(dict(r, entry=by_path.pop(os.path.realpath(r["path"]), None)))
    for real, e in by_path.items():          # in repo mode, outside the searched folders
        rows.append({"name": e["name"], "path": e["path"], "entry": e,
                     "error": None if os.path.isdir(real) else "the folder is gone"})
    for r in rows:
        now = state.get(r["entry"]["id"]) if r["entry"] else None
        r["open"] = bool(now and now["open"])
        r["state"] = (now or {}).get("state", "open" if r["open"] else "closed")
        for key in ("ram_mb", "windows", "processes"):
            r[key] = now[key] if now else 0
    names = Counter(r["name"] for r in rows)
    for r in rows:
        r["label"] = r["name"] if names[r["name"]] == 1 else f"{r['name']} ({Path(r['path']).parent.name})"
    return sorted(rows, key=lambda r: (not r["open"], not r["entry"], r["label"].lower()))


def repo_detail(r: dict, noted: list[str]) -> list[tuple[str, str]]:
    lines = [(r["label"], "title"), (short(r["path"]), "dim"), ("", "")]
    if r.get("error"):
        lines.append((r["error"], "bad"))
    elif "branch" in r:
        changed = r["dirty"] + r["staged"] + r["untracked"]
        bits = [f"{changed} changed" if changed else "clean"]
        bits += [f"{r[k]} {word}" for k, word in
                 (("ahead", "to push"), ("behind", "behind"), ("stashes", "stashed")) if r[k]]
        lines += [(f"branch   {r['branch']}", ""), (f"changes  {', '.join(bits)}", "warn" if changed else "ok")]
        if r.get("last_commit_at"):
            lines.append((f"commit   {ago(r['last_commit_at'])}: {r['last_commit_subject']}", ""))
        if r["flags"]:
            lines.append((f"flags    {', '.join(r['flags'])}", "warn"))
    lines.append(("", ""))
    if not r["entry"]:
        lines.append(("Not in repo mode yet. Enter adds it and opens it.", "dim"))
    else:
        lines.append((f"opens    {', '.join(Path(i['cmd'][0]).name for i in r['entry']['launch'])}", ""))
        if r.get("state") == "session":
            lines.append((f"session cache, {size_text(r['ram_mb'])} still in RAM. Enter wakes it.", "ok"))
        elif r["open"]:
            lines.append((f"open     {plural(r['windows'], 'window')}, "
                          f"{plural(r['processes'], 'process', 'processes')}, {size_text(r['ram_mb'])}", "ok"))
        elif r.get("state") == "deep":
            lines.append(("deep cache: on disk. Enter brings it back.", ""))
        else:
            lines.append(("closed", "dim"))
    if noted:
        lines += [("", ""), ("notes", "dim")] + [(n, "") for n in noted]
    return lines


def setup_checks(cfg: dict) -> list[dict]:
    """What devpit needs from the machine, and what only repo mode uses."""
    def has(*names):
        return next((n for n in names if shutil.which(n)), None)

    try:
        systemd = "running" if subprocess.run(["systemctl", "--user", "show-environment"],
                                              capture_output=True, timeout=10).returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        systemd = None
    rows = [
        ("git", has("git"), True, "Reads your repos.", "Install git."),
        ("model server", has("llama-server"), True, "Runs local models for every app.",
         "Install llama.cpp with a GPU backend. On Arch: llama-cpp, plus ggml-cuda for NVIDIA or "
         "ggml-vulkan for other cards."),
        ("coding agent", has("opencode"), True, "Works on your repos with a local model.",
         "Install opencode. On Arch: pacman -S opencode."),
        ("systemd user session", systemd, True, "Repo mode and the model server run as user units.",
         "devpit needs a systemd user session."),
        ("editor", has("code", "code-oss", "codium"), False, "Repo mode gives each repo its own editor.",
         "Install VS Code or VSCodium if you want one per repo."),
        ("browser", has("firefox"), False, "Repo mode gives each repo its own browser.",
         "Install Firefox if you want one per repo."),
        ("terminal", has("kitty"), False, "Repo mode gives each repo its own terminal.",
         "Install kitty if you want one per repo."),
        ("window tracking", "Hyprland" if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") else None, False,
         "Says which window belongs to which repo.",
         "Only Hyprland can do this. Everything else works without it."),
    ]
    return [{"name": n, "found": f, "needed": need, "about": about, "fix": fix}
            for n, f, need, about, fix in rows]


# ------------------------------------------------------------------ windows
class Picker:
    def __init__(self, title: str, items: list[str], on_pick, index: int = 0):
        self.title, self.items, self.on_pick, self.index = title, items, on_pick, index


class Prompt:
    def __init__(self, title: str, text: str, on_done):
        self.title, self.text, self.on_done = title, text, on_done


class Confirm:
    def __init__(self, title: str, on_yes):
        self.title, self.on_yes = title, on_yes


# --------------------------------------------------------------------- app
class App:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.tab = 0
        self.cursor = [0] * len(TABS)
        self.top = [0] * len(TABS)
        self.scanned: list[dict] = []
        self.entries: list[dict] = []
        self.live: list[dict] = []
        self.found: list[dict] = []          # installed models
        self.srv: dict | None = None
        self.chats: list[dict] | None = None
        self.chat_repo: str | None = None    # None: your own chats
        self.checks: list[dict] = []
        self.message = ("", "")
        self.modal = None
        self.results: queue.Queue = queue.Queue()
        self.busy: set[str] = set()
        self.progress = None                 # (file, bytes so far, bytes in all)
        self.handover = None                 # a command that gets the terminal
        self.quit = False
        self.quit_asked = False
        self._notes: dict[str, list[str]] = {}

    # ---- background work
    def say(self, text: str, style: str = "") -> None:
        self.message = (clean(text), style)

    def job(self, key: str, work, done=None, doing: str = "") -> None:
        """Run `work` on a thread; `done` gets its result on the screen's thread."""
        if key in self.busy:
            return
        self.busy.add(key)
        if doing:
            self.say(doing, "dim")

        def go():
            try:
                self.results.put((key, done, work(), None))
            except Exception as e:           # shown to the user; the screen stays up
                self.results.put((key, done, None, e))

        threading.Thread(target=go, daemon=True).start()

    def collect(self) -> None:
        while True:
            try:
                key, done, result, error = self.results.get_nowait()
            except queue.Empty:
                return
            self.busy.discard(key)
            if key == "download":
                self.progress = None
            if error:
                self.say(str(error) or type(error).__name__, "bad")
            elif done:
                done(result)

    def rescan(self) -> None:
        cfg = self.cfg
        self.job("scan", lambda: repos.scan(cfg)["repos"], lambda rows: setattr(self, "scanned", rows))
        self._notes.clear()

    def refresh(self) -> None:
        cfg, gpu = self.cfg, TABS[self.tab] == "Models"

        def work():
            return (cockpit.load(cfg)["cockpits"], repomode.status(cfg)["repos"],
                    models.installed(cfg), server.status(cfg, gpu=gpu))

        def done(result):
            self.entries, self.live, self.found, self.srv = result

        self.job("live", work, done)

    def recheck(self) -> None:
        cfg = self.cfg
        self.job("checks", lambda: setup_checks(cfg), lambda rows: setattr(self, "checks", rows))

    # ---- what is on screen
    def repos(self) -> list[dict]:
        return merge_repos(self.scanned, self.entries, self.live)

    def settings(self) -> list[tuple[str, str]]:
        return [("repo folders", ", ".join(self.cfg["roots"])), ("model folder", self.cfg["model_store"]),
                ("first model", starter(models.budget_gb()))]

    def rows(self) -> list[tuple[str, str, str]]:
        """(left, right, style) for each line of the list."""
        tab = TABS[self.tab]
        if tab == "Repos":
            return [(("● " if r["open"] else "○ " if r["entry"] else "  ") + r["label"],
                     "rest " + size_text(r["ram_mb"]) if r.get("state") == "session"
                     else size_text(r["ram_mb"]) if r["open"] else "disk" if r.get("state") == "deep" else "",
                     "bad" if r.get("error") else "ok" if r["open"] else "") for r in self.repos()]
        if tab == "Models":
            loaded = (self.srv or {}).get("loaded", [])
            return [(("● " if m["name"] in loaded else "  ") + m["name"], f"{m['gb']} GB",
                     "ok" if m["name"] in loaded else "") for m in self.found]
        if tab == "Chats":
            return [(c.get("title") or c["id"], ago(c.get("updated")), "") for c in self.chats or []]
        rows = [(("✓ " if c["found"] else "✗ " if c["needed"] else "- ") + c["name"], "",
                 "ok" if c["found"] else "bad" if c["needed"] else "dim") for c in self.checks]
        return rows + [("  " + name, "", "title") for name, _ in self.settings()]

    def selected(self, rows: list | None = None):
        items = {"Repos": self.repos, "Models": lambda: self.found, "Chats": lambda: self.chats or [],
                 "Setup": lambda: self.checks + [{"setting": n, "value": v} for n, v in self.settings()]}
        rows = items[TABS[self.tab]]()
        if not rows:
            return None
        self.cursor[self.tab] = max(0, min(self.cursor[self.tab], len(rows) - 1))
        return rows[self.cursor[self.tab]]

    def noted(self, r: dict) -> list[str]:
        if r["path"] not in self._notes:
            rid = r.get("id") or repo_id(Path(r["path"]), remote_of(Path(r["path"])))
            self._notes[r["path"]] = notes.parse(notes.read(rid, cfg=self.cfg))["entries"][:3]
        return self._notes[r["path"]]

    def detail(self) -> list[tuple[str, str]]:
        tab, item = TABS[self.tab], self.selected()
        if tab == "Repos":
            if item:
                return repo_detail(item, self.noted(item))
            if "scan" in self.busy:
                return [("Reading your repos…", "dim")]
            return [("No repos found.", ""), ("Set the folders they live in under Setup.", "dim")]
        if tab == "Models":
            return self.model_detail(item)
        if tab == "Chats":
            where = short(self.chat_repo) if self.chat_repo else "your own space, outside any repo"
            head = [("chats of", "dim"), (where, "title"), ("", "")]
            if item:
                return head + [(item.get("title") or "(no title)", ""), (f"used     {ago(item.get('updated'))}", ""),
                               (f"id       {item['id']}", "dim")]
            text = "Reading chats…" if "chats" in self.busy else "No chats here yet. n starts one."
            return head + [(text, "dim")]
        if not item:
            return [("Checking this machine…", "dim")]
        if "setting" in item:
            about = {"repo folders": "Where your repos live. Separate folders with commas.",
                     "model folder": "Where model files are kept. They are large: pick a roomy drive.",
                     "first model": f"A good first model for this machine (up to about {models.budget_gb()} GB). "
                                    "Enter downloads it."}[item["setting"]]
            return [(item["setting"], "title"), (item["value"], ""), ("", ""), (about, "dim")]
        if item["found"]:
            return [(item["name"], "title"), (f"found: {item['found']}", "ok"), ("", ""), (item["about"], "dim")]
        return [(item["name"], "title"), ("not found", "bad" if item["needed"] else "dim"), ("", ""),
                (item["about"], "dim"), (item["fix"], "")]

    def model_detail(self, m: dict | None) -> list[tuple[str, str]]:
        lines = []
        if m:
            lines += [(m["name"], "title"), (short(m["path"]), "dim"), (f"size     {m['gb']} GB", "")]
            if m["mmproj"]:
                lines.append(("sees pictures", ""))
        else:
            lines += [("No models yet.", ""), ("a adds one from Hugging Face.", "dim")]
        srv = self.srv
        lines.append(("", ""))
        if srv:
            lines.append((f"server   {'running' if srv['running'] else 'stopped'}", "ok" if srv["running"] else "dim"))
            if srv["running"]:
                lines.append((f"loaded   {', '.join(srv['loaded']) or 'nothing'} ({srv['memory_gb']} GB RAM)", ""))
                lines.append((f"address  {srv['url']}/v1 (OpenAI API)", "dim"))
            if srv["gpu"]:
                g = srv["gpu"]
                lines.append((f"GPU      {g['used_mib']} of {g['total_mib']} MiB, {g['temp_c']} C", ""))
        lines += [("", ""), (f"Files up to about {models.budget_gb()} GB run well here.", "dim")]
        return lines

    # ---- actions
    def show(self, tab: str) -> None:
        self.tab = TABS.index(tab)
        self.message = ("", "")
        if tab == "Chats":
            self.load_chats()
        elif tab == "Models":
            self.refresh()
        elif tab == "Setup":
            self.recheck()

    def load_chats(self) -> None:
        folder = Path(self.chat_repo or Path.home())
        self.chats = None

        def done(result):
            if str(folder) == str(Path(self.chat_repo or Path.home())):
                self.chats = result
            else:
                self.load_chats()            # you moved on while it was reading

        self.job("chats", lambda: ai.chats(folder), done)

    def agent_command(self, folder: str | None, session: str | None = None) -> list[str]:
        cmd = [cockpit.devpit_command(), "agent", "start"]
        cmd += [folder] if folder else ["--user"]
        return cmd + (["--session", session] if session else [])

    def save_config(self, updates: dict) -> None:
        try:
            cfg_mod.save(updates)
        except (ValueError, OSError) as e:
            self.say(str(e), "bad")
            return
        self.cfg = cfg_mod.load()
        self.say(f"saved to {short(str(cfg_mod.CONFIG_PATH))}", "ok")
        self.rescan()
        self.refresh()

    def add_model(self, repo: str) -> None:
        """Ask the hub what the repo offers, let the user pick a size, download it."""
        def work():
            options = models.choices(models.list_files(repo))
            try:
                best = models.pick(options, models.budget_gb())
            except models.ModelError:
                if not options:
                    raise
                best = None
            return options, best

        def done(result):
            options, best = result
            budget = models.budget_gb()
            labels = [f"{o['gb']:>6} GB  {o['name']}{'' if o['gb'] <= budget else '   (too big for here)'}"
                      for o in options]
            start = options.index(best) if best else 0
            self.modal = Picker(f"{repo}: which size?", labels,
                                lambda i: self.download(repo, options[i]), start)

        self.job("hub", work, done, f"asking Hugging Face about {repo}…")

    def download(self, repo: str, option: dict) -> None:
        cfg = self.cfg
        if "download" in self.busy:
            self.say("a download is already running", "warn")
            return
        try:
            todo = models.todo_for(repo, cfg, option)
        except models.ModelError as e:
            self.say(str(e), "bad")
            return

        def work():
            done = models.add(todo, lambda name, have, size: setattr(self, "progress", (name, have, size)))
            ai.models_changed(cfg)
            return done

        def done(result):
            self.say(f"ready: {result['name']}", "ok")
            self.refresh()

        self.job("download", work, done, f"downloading {todo['name']} ({todo['gb']} GB)…")

    def act(self, key: str) -> None:
        """A key that belongs to the tab on screen."""
        tab, item, cfg = TABS[self.tab], self.selected(), self.cfg
        enter = key in ("\n", "\r")

        def after(text, style="ok"):
            def done(_):
                self.say(text, style)
                self.refresh()
            return done

        if tab == "Repos":
            if key == "r":
                self.rescan()
                self.refresh()
            elif not item:
                return
            elif enter:
                if item["open"] and item.get("state") != "session":
                    self.say(f"{item['label']} is already open")
                else:
                    def opened(result):
                        self.say(f"started {', '.join(result['started'])}" if result["started"]
                                 else f"{item['label']} is awake again", "ok")
                        self.refresh()
                    self.job("open", lambda: repomode.open_repo(item["path"], cfg), opened,
                             f"opening {item['label']}…")
            elif key == "x":
                self.close(item, force=False)
            elif key in ("s", "d"):
                self.put_away(item, deep=key == "d")
            elif key == "f":
                self.forget(item)
            elif key == "a":
                self.handover = self.agent_command(item["path"])
            elif key == "c":
                self.chat_repo = item["path"]
                self.cursor[TABS.index("Chats")] = 0
                self.show("Chats")
            elif key == "m":
                if not item["entry"]:
                    self.job("mode", lambda: cockpit.add(item["path"], cfg), after(f"{item['label']} added to repo mode"))
                elif item["open"]:
                    self.say("close it first (x)", "warn")
                else:
                    self.job("mode", lambda: cockpit.remove(item["entry"]["id"], cfg),
                             after(f"{item['label']} removed from repo mode. Its files are untouched."))
            elif key == "n":
                def keep(text):
                    if text.strip():
                        rid = item.get("id") or repo_id(Path(item["path"]), remote_of(Path(item["path"])))
                        notes.add(rid, text, item["name"], cfg)
                        self._notes.clear()
                        self.say("note saved", "ok")
                self.modal = Prompt(f"note for {item['label']}", "", keep)

        elif tab == "Models":
            running = bool(self.srv and self.srv["running"])
            if key == "a":
                self.modal = Prompt("Hugging Face repo (owner/model-GGUF)", "",
                                    lambda text: text.strip() and self.add_model(text.strip()))
            elif key == "u" and running:
                self.job("server", lambda: server.unload(cfg), after("unloaded"), "unloading…")
            elif key == "s":
                work = server.stop if running else lambda: server.start(cfg)
                self.job("server", work, after("server stopped" if running else "server started"),
                         "stopping…" if running else "starting…")
            elif not item:
                return
            elif enter:
                self.job("agent", lambda: ai.sync_config(cfg, item["name"]),
                         after(f"the agent now starts on {item['name']}"))
            elif key == "d":
                def remove():
                    models.remove(item["name"], cfg)
                    ai.models_changed(cfg)
                self.modal = Confirm(f"Delete {item['name']} ({item['gb']} GB) from disk?",
                                     lambda: self.job("remove", remove, after(f"deleted {item['name']}")))

        elif tab == "Chats":
            if key == "u":
                if self.chat_repo:
                    self.was_repo, self.chat_repo = self.chat_repo, None
                else:
                    self.chat_repo = getattr(self, "was_repo", None)
                self.cursor[self.tab] = 0
                self.load_chats()
            elif key == "n":
                self.handover = self.agent_command(self.chat_repo)
            elif key == "i":
                self.pick_source()
            elif not item:
                return
            elif enter:
                self.handover = self.agent_command(self.chat_repo, item["id"])
            elif key == "e":
                folder = Path(self.chat_repo or Path.home())

                def export():
                    out = cfg_mod.data_dir(cfg) / "exports" / f"{item['id']}.json"
                    out.parent.mkdir(exist_ok=True)
                    out.write_text(json.dumps(ai.export(folder, item["id"])))
                    return out
                self.job("export", export, lambda out: self.say(f"saved {short(str(out))}", "ok"), "exporting…")

        elif tab == "Setup":
            if key == "r":
                self.recheck()
            elif not (enter and item):
                return
            elif "setting" not in item:
                self.say(item["about"] if item["found"] else item["fix"])
            elif item["setting"] == "repo folders":
                self.modal = Prompt("Folders your repos live in (commas between them)", item["value"],
                                    lambda t: parse_roots(t) and self.save_config({"roots": parse_roots(t)}))
            elif item["setting"] == "model folder":
                self.modal = Prompt("Folder for model files", item["value"],
                                    lambda t: t.strip() and self.save_config({"model_store": t.strip()}))
            else:
                self.add_model(item["value"])

    def close(self, item: dict, force: bool) -> None:
        if not item["entry"] or not item["open"]:
            self.say(f"{item['label']} is not open")
            return
        cfg = self.cfg

        def done(result):
            self.refresh()
            if result["closed"]:
                self.say(f"closed {item['label']}", "ok")
                return
            running = ", ".join(result.get("running", [])[:5])
            why = "; ".join(result["left"][:2]) + (f". Running there: {running}" if running else "")
            self.modal = Confirm(f"{item['label']} is still open: {why}. Close anyway and lose unsaved work?",
                                 lambda: self.close(item, force=True))

        self.job("close", lambda: repomode.close_repo(item["entry"]["id"], cfg, force=force), done,
                 f"closing {item['label']}…")

    def put_away(self, item: dict, deep: bool) -> None:
        """The session cache (kept in compressed RAM) or the deep cache (disk)."""
        if not item["entry"] or not item["open"]:
            self.say(f"{item['label']} is not open")
            return
        cfg, ref = self.cfg, item["entry"]["id"]

        def done(result):
            self.refresh()
            if not deep:
                freed = result["ram_before_mb"] - result["ram_mb"]
                self.say(f"{item['label']} is in the session cache, {size_text(max(0, freed))} freed", "ok")
            elif result["closed"]:
                self.say(f"{item['label']} is in the deep cache", "ok")
            else:
                self.say(f"still open: {'; '.join(result['left'][:2])}", "warn")

        work = (lambda: cache.deep(ref, cfg)) if deep else (lambda: cache.rest(ref, cfg))
        self.job("close", work, done, f"putting {item['label']} away…")

    def forget(self, item: dict) -> None:
        if not item["entry"]:
            self.say(f"{item['label']} is not in repo mode")
            return
        cfg, ref = self.cfg, item["entry"]["id"]

        def done(result):
            self.refresh()
            self.say(f"{item['label']} removed. Its code is untouched." if result["closed"]
                     else f"still open: {'; '.join(result['left'][:2])}", "ok" if result["closed"] else "warn")

        self.modal = Confirm(f"Remove {item['label']} from repo mode and delete devpit's copies, "
                             "including logins made in its browser? The code is not touched.",
                             lambda: self.job("close", lambda: cache.forget(ref, cfg), done, "removing…"))

    def pick_source(self) -> None:
        """Import: choose where the chat is, then which one."""
        here = self.chat_repo
        sources = [("your own space", None)] if here else []
        sources += [(r["label"], r["path"]) for r in self.repos() if r["path"] != here and not r.get("error")]
        if not sources:
            self.say("there is nowhere to import from", "warn")
            return

        def chosen(i):
            folder = Path(sources[i][1] or Path.home())

            def listed(rows):
                if not rows:
                    self.say(f"no chats in {sources[i][0]}", "warn")
                    return
                self.modal = Picker(f"copy which chat from {sources[i][0]}?",
                                    [f"{c.get('title') or c['id']}  ({ago(c.get('updated'))})" for c in rows],
                                    lambda j: bring(folder, rows[j]))
            self.job("source", lambda: ai.chats(folder), listed, "reading chats…")

        def bring(folder, chat):
            def work():
                return ai.import_chat(ai.export(folder, chat["id"]), Path(here or Path.home()))

            def done(_):
                self.say("copied. The original stays where it was.", "ok")
                self.load_chats()
            self.job("import", work, done, "copying the chat…")

        self.modal = Picker("copy a chat from…", [s[0] for s in sources], chosen)

    # ---- keys
    def key(self, k) -> None:
        if self.modal:
            self.modal_key(k)
            return
        name = k if isinstance(k, str) else None
        if name == "q":
            if "download" in self.busy and not self.quit_asked:
                self.quit_asked = True
                self.say("a download is running. q again stops it; it carries on where it was next time", "warn")
                return
            self.quit = True
        elif name == "\t" or k == curses.KEY_RIGHT or name == "l":
            self.show(TABS[(self.tab + 1) % len(TABS)])
        elif k == curses.KEY_BTAB or k == curses.KEY_LEFT or name == "h":
            self.show(TABS[(self.tab - 1) % len(TABS)])
        elif name and name in "1234":
            self.show(TABS[int(name) - 1])
        elif k == curses.KEY_UP or name == "k":
            self.cursor[self.tab] = max(0, self.cursor[self.tab] - 1)
        elif k == curses.KEY_DOWN or name == "j":
            self.cursor[self.tab] += 1
            self.selected()                  # keeps the cursor inside the list
        elif k == curses.KEY_ENTER:
            self.act("\n")
        elif name:
            self.act(name)

    def modal_key(self, k) -> None:
        m, enter = self.modal, k in ("\n", "\r", curses.KEY_ENTER)
        if k == "\x1b":
            self.modal = None
        elif isinstance(m, Picker):
            if k in (curses.KEY_UP, "k"):
                m.index = max(0, m.index - 1)
            elif k in (curses.KEY_DOWN, "j"):
                m.index = min(len(m.items) - 1, m.index + 1)
            elif enter:
                self.modal = None
                m.on_pick(m.index)
        elif isinstance(m, Confirm):
            self.modal = None
            if k in ("y", "Y"):
                m.on_yes()
        elif enter:
            self.modal = None
            m.on_done(m.text)
        elif k in (curses.KEY_BACKSPACE, "\x7f", "\b"):
            m.text = m.text[:-1]
        elif k == "\x15":                    # Ctrl+U clears
            m.text = ""
        elif isinstance(k, str) and k.isprintable():
            m.text += k

    # ---- drawing
    def draw(self, scr, colours: dict) -> None:
        scr.erase()
        h, w = scr.getmaxyx()

        def put(y, x, text, style="", width=None):
            width = min(width if width is not None else w - x, w - x)
            if 0 <= y < h and width > 0:
                try:
                    scr.addstr(y, x, fit(clean(text), width), colours.get(style, 0))
                except curses.error:         # the last cell of the screen
                    pass

        if h < 12 or w < 50:
            put(0, 0, "Make the window bigger.")
            return
        put(0, 1, "devpit", "brand")
        head = []
        if self.srv:
            if self.srv["loaded"]:
                head.append(", ".join(self.srv["loaded"]))
            head.append(f"{self.srv['ram_free_gb']} GB RAM free")
        right = "  ·  ".join(head)
        put(0, max(9, w - len(right) - 1), right, "dim")
        x = 1
        for i, name in enumerate(TABS):
            label = f" {i + 1} {name} "
            put(1, x, label, "tab" if i == self.tab else "dim")
            x += len(label) + 1
        put(2, 0, "─" * w, "dim")

        left = max(28, min(46, w * 2 // 5))
        height = h - 6
        rows = self.rows()
        self.selected()
        cur = self.cursor[self.tab]
        top = self.top[self.tab]
        top = max(0, min(top, cur, max(0, len(rows) - height)))
        if cur >= top + height:
            top = cur - height + 1
        self.top[self.tab] = top
        for y, (text, side, style) in enumerate(rows[top:top + height], 3):
            picked = y - 3 + top == cur
            style = "pick" if picked else style
            room = left - 2 - (cells(side) + 1 if side else 0)
            text = fit(clean(text), room)
            put(y, 1, text + " " * (room - cells(text)) + (f" {side}" if side else ""), style, left - 2)
        for y in range(3, h - 3):
            put(y, left, "│", "dim")

        y, width = 3, w - left - 3
        for text, style in self.detail():
            indent = 9 if re.match(r"(?=.{9})\w+ +(?<=^.{9})", text) else 0
            for line in textwrap.wrap(clean(text), width, subsequent_indent=" " * indent,
                                      drop_whitespace=True, replace_whitespace=False) or [""]:
                if y >= h - 3:
                    break
                put(y, left + 2, line, style, width)
                y += 1

        put(h - 3, 0, "─" * w, "dim")
        if self.progress:
            file, have, size = self.progress
            share = have / size if size else 0
            bar = "█" * int(share * 30)
            put(h - 2, 1, f"{bar:░<30} {share * 100:3.0f}%  {have / 1e9:.1f} of {size / 1e9:.1f} GB  {file}")
        else:
            put(h - 2, 1, *self.message)
        put(h - 1, 1, KEYS[TABS[self.tab]], "dim")
        if self.modal:
            self.draw_modal(scr, put, h, w)

    def draw_modal(self, scr, put, h: int, w: int) -> None:
        m = self.modal
        width = min(w - 4, 84)
        title = textwrap.wrap(clean(m.title), width - 4)
        if isinstance(m, Picker):
            shown = min(len(m.items), h - len(title) - 8)
            first = max(0, min(m.index - shown // 2, len(m.items) - shown))
            body = [(item, "pick" if first + i == m.index else "")
                    for i, item in enumerate(m.items[first:first + shown])]
            hint = "enter choose   esc cancel"
        elif isinstance(m, Prompt):
            text = m.text[-(width - 7):]
            body, hint = [("> " + text + "▏", "")], "enter save   ctrl+u clear   esc cancel"
        else:
            body, hint = [], "y yes   any other key no"
        lines = [(t, "title") for t in title] + [("", "")] + body + [("", ""), (hint, "dim")]
        y0, x0 = max(1, (h - len(lines) - 2) // 2), (w - width) // 2
        put(y0, x0, "╭" + "─" * (width - 2) + "╮", "brand")
        for i, (text, style) in enumerate(lines, 1):
            put(y0 + i, x0, "│" + " " * (width - 2) + "│", "brand")
            put(y0 + i, x0 + 2, text, style, width - 4)
        put(y0 + len(lines) + 1, x0, "╰" + "─" * (width - 2) + "╯", "brand")


# --------------------------------------------------------------------- run
def _colours() -> dict:
    """Your terminal's own colours and background, so it follows your theme."""
    styles = {"brand": curses.A_BOLD, "title": curses.A_BOLD, "dim": curses.A_DIM,
              "pick": curses.A_REVERSE, "tab": curses.A_REVERSE | curses.A_BOLD}
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        for n, (name, colour) in enumerate((("ok", curses.COLOR_GREEN), ("warn", curses.COLOR_YELLOW),
                                            ("bad", curses.COLOR_RED), ("brand", curses.COLOR_BLUE)), 1):
            curses.init_pair(n, colour, -1)
            styles[name] = curses.color_pair(n) | styles.get(name, 0)
    return styles


def _loop(scr, app: App, first_run: bool, screen: str | None = None) -> None:
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    curses.set_escdelay(25)
    colours = _colours()
    scr.timeout(150)
    app.rescan()
    app.recheck()
    if first_run:
        app.show("Setup")
        app.say("Welcome. Check the list, set your folders, then press 1 for your repos.")
    elif screen:
        app.show(screen.capitalize())
    due = 0.0
    while not app.quit:
        app.collect()
        if time.monotonic() >= due:
            app.refresh()
            due = time.monotonic() + LIVE_SECONDS
        app.draw(scr, colours)
        try:
            key = scr.get_wch()
        except curses.error:                 # nothing typed
            continue
        except KeyboardInterrupt:
            return
        app.key(key)
        if app.handover:
            _hand_over(scr, app)
            due = 0.0


def _hand_over(scr, app: App) -> None:
    """Give the terminal to another program until it exits."""
    cmd, app.handover = app.handover, None
    curses.endwin()
    try:
        if subprocess.run(cmd).returncode:
            input("\npress enter to go back to devpit ")
    except (KeyboardInterrupt, EOFError):
        pass
    except OSError as e:
        app.say(str(e), "bad")
    scr.refresh()
    if TABS[app.tab] == "Chats":
        app.load_chats()
    app.rescan()


def main(screen: str | None = None) -> int:
    locale.setlocale(locale.LC_ALL, "")
    cfg = cfg_mod.load()
    seen = cfg_mod.data_dir(cfg) / "ui-seen"
    first_run = not cfg_mod.CONFIG_PATH.exists() and not seen.exists()
    app = App(cfg)
    try:
        curses.wrapper(_loop, app, first_run, screen)
    except KeyboardInterrupt:
        pass
    seen.touch()
    return 0
