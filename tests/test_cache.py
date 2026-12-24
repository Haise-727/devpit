"""The session cache, the deep cache and removing a repo from repo mode."""
from __future__ import annotations
import os
import subprocess
import time

import pytest

from devpit import cache, cockpit, config, repomode


@pytest.fixture
def repo(tmp_path, monkeypatch):
    cfg = {**config.DEFAULTS, "data_dir": str(tmp_path / "data")}
    code = tmp_path / "project"
    (code / ".git").mkdir(parents=True)
    (code / "main.py").write_text("print('hi')\n")
    entry = cockpit.add(str(code), cfg)["cockpit"]
    # nothing here may touch the real desktop
    monkeypatch.setattr(repomode, "windows", lambda: [])
    monkeypatch.setattr(repomode, "on_hyprland", lambda: True)
    monkeypatch.setattr(repomode, "can_list_windows", lambda: True)
    monkeypatch.setattr(cache, "_ashura_state", lambda: {})
    monkeypatch.setattr(cache, "_hide", lambda *a: None)
    monkeypatch.setattr(cache, "reclaim", lambda pids: None)
    return cfg, entry, repomode.key_of(entry["id"])


def marked(key, *args):
    """A process that belongs to the repo."""
    p = subprocess.Popen(list(args), env=dict(os.environ, DEVPIT_REPO=key))
    time.sleep(0.15)
    return p


def stop(*procs):
    for p in procs:
        p.kill()
        p.wait()


def window(pid, cls, desk, **more):
    return {"pid": pid, "class": cls, "workspace": {"id": 100 + desk, "name": str(100 + desk)},
            "tags": [], "address": hex(pid), **more}


def test_session_cache_pauses_all_but_the_window_holder(repo, monkeypatch):
    cfg, entry, key = repo
    holder, worker = marked(key, "sleep", "30"), marked(key, "sleep", "30")
    try:
        monkeypatch.setattr(repomode, "windows", lambda: [window(holder.pid, "code", 2)])
        result = cache.rest(entry["id"], cfg)
        time.sleep(0.1)
        assert result["paused"] == 1
        assert cache._state(worker.pid) == "T"
        assert cache._state(holder.pid) != "T"
        assert repomode.status(cfg)["repos"][0]["state"] == "session"

        assert cache.resume(entry["id"], cfg)["resumed"] == 1
        time.sleep(0.1)
        assert cache._state(worker.pid) != "T"
        assert repomode.status(cfg)["repos"][0]["state"] == "open"
    finally:
        stop(holder, worker)


def test_without_a_window_list_nothing_is_paused(repo, monkeypatch):
    cfg, entry, key = repo
    program = marked(key, "sleep", "30")
    try:
        monkeypatch.setattr(repomode, "can_list_windows", lambda: False)
        with pytest.raises(cockpit.CockpitError, match="needs Hyprland"):
            cache.rest(entry["id"], cfg)
        assert cache._state(program.pid) != "T"
    finally:
        stop(program)


def test_without_a_window_list_a_busy_terminal_stops_the_close(repo, monkeypatch):
    cfg, entry, key = repo
    program = marked(key, "sleep", "30")
    try:
        monkeypatch.setattr(repomode, "can_list_windows", lambda: False)
        monkeypatch.setattr(cache, "busy_terminals", lambda repo, pids: ["npm run dev"])
        result = repomode.close_repo(entry["id"], cfg)
        assert result["closed"] is False and result["running"] == ["npm run dev"]
        assert program.poll() is None
        assert repomode.close_repo(entry["id"], cfg, force=True, wait=2)["closed"]
    finally:
        stop(program)


def test_without_hyprland_the_saved_list_comes_from_processes(repo, monkeypatch, tmp_path):
    cfg, entry, key = repo
    argv = {30: ["/usr/bin/kitty"], 31: ["/usr/bin/fish"]}
    lines = {10: f"/usr/lib/code/code\0--user-data-dir={tmp_path}/repos/{key}/vscode\0"}
    monkeypatch.setattr(repomode, "_read", lambda pid, name: lines.get(pid, "") if name == "cmdline"
                        else "kitty\n" if pid == 30 else "")
    monkeypatch.setattr(cache, "_argv", lambda pid: argv.get(pid, []))
    monkeypatch.setattr(cache, "_children", lambda pid: [31] if pid == 30 else [])
    monkeypatch.setattr(cache, "_cwd", lambda pid: entry["path"])
    monkeypatch.setattr(cache, "_running_in", lambda pid: "")
    items = cache.describe_processes(entry, [10, 30])
    assert [i["app"] for i in items] == ["code", "terminal"]
    cache._write(repomode.folder(key, cfg) / cache.SNAPSHOT, {"kind": "deep", "items": items})
    launch = cache.launch_items(entry, cfg)
    assert launch[0]["cmd"] == ["code"]                  # how many windows is unknown: restore all
    assert launch[0]["desks"] == [] == launch[1]["desks"]


def test_a_reused_process_number_is_never_woken(repo, monkeypatch):
    cfg, entry, key = repo
    other = marked(key, "sleep", "30")
    sent = []
    monkeypatch.setattr(cache, "_signal", lambda pids, sig: sent.extend(pids))
    try:
        cache._write(repomode.folder(key, cfg) / cache.RESTING,
                     {"since": 0, "paused": [[other.pid, "not when it started"]]})
        assert cache.resume(entry["id"], cfg)["resumed"] == 0
        assert not sent
    finally:
        stop(other)


def test_what_is_open_is_described_app_by_app(repo, monkeypatch):
    cfg, entry, key = repo
    argv = {10: ["/usr/lib/code/code"], 20: ["/usr/lib/firefox/firefox"], 30: ["/usr/bin/kitty"],
            31: ["/usr/bin/fish"], 32: ["/usr/bin/bash"], 40: ["/usr/bin/nautilus", "--gapplication-service"]}
    monkeypatch.setattr(cache, "_argv", lambda pid: argv.get(pid, []))
    monkeypatch.setattr(cache, "_children", lambda pid: [31, 32] if pid == 30 else [])
    monkeypatch.setattr(cache, "_cwd", lambda pid: f"/tmp/{pid}")
    monkeypatch.setattr(cache, "_running_in", lambda pid: "npm run dev" if pid == 31 else "")
    items = cache.describe(entry, [window(10, "code", 2), window(10, "code", 2), window(20, "firefox", 1),
                                   window(30, "kitty-cockpit", 3), window(40, "org.gnome.Nautilus", 5)])
    by_app = {}
    for item in items:
        by_app.setdefault(item["app"], []).append(item)
    assert by_app["code"] == [{"app": "code", "class": "code", "desks": [2, 2], "windows": 2}]
    assert [t["cwd"] for t in by_app["terminal"]] == ["/tmp/31", "/tmp/32"]
    assert by_app["terminal"][0]["running"] == "npm run dev"
    assert by_app["other"][0]["argv"] == ["/usr/bin/nautilus"]
    assert by_app["other"][0]["slot"] == 5


def test_deep_cache_decides_what_opening_launches(repo, tmp_path):
    cfg, entry, key = repo
    sub = tmp_path / "project" / "web"
    sub.mkdir()
    usual = cockpit.spec(entry["id"], cfg)
    assert not usual["restored"]
    cache._write(repomode.folder(key, cfg) / cache.SNAPSHOT, {"kind": "deep", "items": [
        {"app": "code", "class": "code", "desks": [2], "windows": 1},
        {"app": "terminal", "class": "kitty-cockpit", "slot": 4, "cwd": str(sub)},
        {"app": "other", "class": "mpv", "slot": 5, "argv": ["mpv", "a.mp4"], "cwd": str(sub)}]})
    spec = cockpit.spec(entry["id"], cfg)
    assert spec["restored"]
    assert [i["desks"] for i in spec["launch"]] == [[2], [4], [5]]
    assert spec["launch"][0]["cmd"][-2:] == ["code", entry["path"]]
    assert spec["launch"][1]["cmd"][-2:] == ["--directory", str(sub)]
    assert spec["launch"][2]["cmd"][-5:] == ["env", "-C", str(sub), "mpv", "a.mp4"]
    cache.drop(key, cfg)
    assert not cockpit.spec(entry["id"], cfg)["restored"]


def test_a_list_saved_while_open_outlives_a_crash_but_not_a_close_by_hand(repo):
    cfg, entry, key = repo
    path = repomode.folder(key, cfg) / cache.SNAPSHOT
    items = [{"app": "firefox", "class": "firefox", "slot": 1, "windows": 1}]
    cache._write(path, {"kind": "deep", "items": items})
    for _ in range(3):
        cache.save_open(cfg, auto=True)
    assert path.exists()                                  # asked for: it stays
    cache._write(path, {"kind": "auto", "items": items, "missed": 0})
    cache.save_open(cfg, auto=True)
    assert path.exists()                                  # closed once: could be a shutdown
    cache.save_open(cfg, auto=True)
    assert not path.exists()                              # still closed: you closed it


def test_removing_a_repo_never_follows_links_out(repo, tmp_path):
    cfg, entry, key = repo
    outside = tmp_path / "my-settings"
    outside.mkdir()
    (outside / "snippets.json").write_text("{}")
    mine = repomode.folder(key, cfg) / "vscode" / "User"
    mine.mkdir(parents=True)
    (mine / "snippets").symlink_to(outside)
    (mine / "settings.json").symlink_to(outside / "snippets.json")
    result = cache.forget(entry["id"], cfg)
    assert result["closed"]
    assert not repomode.folder(key, cfg).exists()
    assert (outside / "snippets.json").read_text() == "{}"
    assert (tmp_path / "project" / "main.py").exists()
    assert not cockpit.load(cfg)["cockpits"]
