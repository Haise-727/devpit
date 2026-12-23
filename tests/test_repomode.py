"""Repo mode: who owns a process, and the stand-ins on a repo's PATH."""
from __future__ import annotations
import os
import shutil
import subprocess
import time

from devpit import cockpit, config, repomode

KEY = "0123456789"


def cfg_for(tmp_path):
    return {**config.DEFAULTS, "data_dir": str(tmp_path / "data")}


def spawn(args, env=None):
    p = subprocess.Popen(args, env=env)
    for _ in range(100):                     # until it has exec'd
        if repomode._read(p.pid, "comm").strip() == "sleep" or len(args) > 2:
            break
        time.sleep(0.01)
    time.sleep(0.05)
    return p


def test_owner_by_environment_and_by_private_folder(tmp_path):
    cfg = cfg_for(tmp_path)
    plain = spawn(["sleep", "20"])
    marked = spawn(["sleep", "20"], env=dict(os.environ, DEVPIT_REPO=KEY))
    # a program that names the repo's folder in one space joined string, as VS Code does
    named = f"x --user-data-dir {repomode.folder(KEY, cfg)}/vscode --more"
    editor = spawn(["python3", "-c", "import time; time.sleep(20)", named])
    other = spawn(["python3", "-c", "import time; time.sleep(20)",
                   f"{repomode.folder(KEY, cfg)}/vscode-nothing-to-do-with-it-but-longer/x"])
    try:
        assert repomode.owner(plain.pid, cfg) is None
        assert repomode.owner(marked.pid, cfg) == KEY
        assert repomode.owner(editor.pid, cfg) == KEY
        found = repomode.processes(cfg)[KEY]
        assert marked.pid in found and editor.pid in found and plain.pid not in found
    finally:
        for p in (plain, marked, editor, other):
            p.kill()
            p.wait()


def test_a_shared_service_is_never_counted(tmp_path, monkeypatch):
    cfg = cfg_for(tmp_path)
    marked = spawn(["sleep", "20"], env=dict(os.environ, DEVPIT_REPO=KEY))
    try:
        monkeypatch.setattr(repomode, "SHARED", {"sleep"})
        assert marked.pid not in repomode.processes(cfg).get(KEY, [])
    finally:
        marked.kill()
        marked.wait()


def test_shims_keep_code_and_links_inside_the_repo(tmp_path, monkeypatch):
    cfg = cfg_for(tmp_path)
    real = tmp_path / "realbin"
    real.mkdir()
    for name in ("code", "firefox", "xdg-open"):
        f = real / name
        f.write_text(f'#!/bin/sh\necho {name} "$@"\n')
        f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{real}{os.pathsep}/usr/bin{os.pathsep}/bin")
    bin_dir = repomode.write_shims(KEY, cfg)
    home = repomode.folder(KEY, cfg)

    def run(*args):
        return subprocess.run([str(bin_dir / args[0]), *args[1:]], capture_output=True, text=True).stdout.strip()

    assert run("code", ".") == f"code --user-data-dir {home / 'vscode'} ."
    assert run("code", "--user-data-dir", "/mine", ".") == "code --user-data-dir /mine ."
    assert run("firefox", "https://a.example") == f"firefox --profile {home / 'firefox'} https://a.example"
    assert run("xdg-open", "https://a.example") == f"firefox --profile {home / 'firefox'} https://a.example"
    assert run("xdg-open", "notes.pdf") == "xdg-open notes.pdf"


def test_launch_runs_in_the_repos_slice_with_its_shims_first(tmp_path, monkeypatch):
    cfg = cfg_for(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("VSCODE_IPC_HOOK_CLI", "/tmp/x")
    repo = {"id": f"alpha-{KEY}", "path": str(tmp_path), "name": "alpha"}
    cmd, env = repomode.launch_command(repo, ["kitty"], cfg)
    assert cmd[:2] == ["systemd-run", "--user"] and f"--slice=devpit-{KEY}.slice" in cmd and cmd[-1] == "kitty"
    assert env["DEVPIT_REPO"] == KEY and env["PATH"].startswith(str(repomode.folder(KEY, cfg) / "bin"))
    assert "VSCODE_IPC_HOOK_CLI" not in env
