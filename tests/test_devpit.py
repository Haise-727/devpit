"""devpit tests. Every test builds its own throwaway git repos and data dir under
pytest's tmp_path, so nothing here reads or writes the real ~/Coding or notes.

Run:  /usr/bin/python3 -m pytest -q   (from the repo root)
"""
from __future__ import annotations
import json
import os
import subprocess
from pathlib import Path

import pytest

from devpit import agents, cli, cockpit, identity, notes, repos


def git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


def make_repo(root: Path, name: str, remote: str | None = None, commit: bool = True) -> Path:
    p = root / name
    p.mkdir(parents=True)
    git(p, "init", "-q", "-b", "main")
    if remote:
        git(p, "remote", "add", "origin", remote)
    if commit:
        (p / "README").write_text("hi\n")
        git(p, "add", "README")
        git(p, "commit", "-q", "-m", "first")
    return p


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A config pointing at tmp roots, also installed as the CLI's config file."""
    projects = tmp_path / "Coding" / "Projects"
    projects.mkdir(parents=True)
    cfg = {
        "roots": [str(tmp_path / "Coding" / "*"), str(tmp_path / "Coding" / "*" / "*")],
        "extra_repos": [],
        "data_dir": str(tmp_path / "data"),
        "stale_unpushed_days": 3, "stale_dirty_days": 7, "stash_pile": 3,
    }
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text(json.dumps(cfg))
    monkeypatch.setattr("devpit.config.CONFIG_PATH", cfg_file)
    # Cockpits copy the Firefox profile and VS Code settings from home: never
    # the real one in a test.
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return {"cfg": cfg, "projects": projects, "tmp": tmp_path}


# ------------------------------------------------------------------ identity
@pytest.mark.parametrize("url,expected", [
    ("git@github.com:Haise-727/rice.git", "github.com/Haise-727/rice"),
    ("https://github.com/hyprwm/Hyprland.git", "github.com/hyprwm/Hyprland"),
    ("ssh://git@host:2222/team/app.git", "host/team/app"),
    ("https://user@gitlab.com/a/b/", "gitlab.com/a/b"),
])
def test_normalise_remote(url, expected):
    assert identity.normalise_remote(url) == expected


# --------------------------------------------------------------------- repos
def test_parse_status_counts():
    out = "\n".join([
        "# branch.oid abc", "# branch.head main", "# branch.upstream origin/main",
        "# branch.ab +2 -1",
        "1 .M N... 100644 100644 100644 a b src/x.py",
        "1 M. N... 100644 100644 100644 a b src/y.py",
        "? new.txt", "u UU N... 1 2 3 4 h1 h2 h3 conflict.txt",
    ])
    st = repos._parse_status(out)
    assert (st["branch"], st["ahead"], st["behind"]) == ("main", 2, 1)
    assert (st["dirty"], st["staged"], st["untracked"], st["conflicted"]) == (1, 1, 1, 1)


def test_discover_two_levels(env):
    make_repo(env["projects"], "alpha")
    make_repo(env["tmp"] / "Coding" / "college", "beta")
    (env["projects"] / "not-a-repo").mkdir()
    names = [p.name for p in repos.discover(env["cfg"])]
    assert names == ["alpha", "beta"]


def test_inspect_dirty_and_no_remote(env):
    p = make_repo(env["projects"], "alpha")
    (p / "README").write_text("changed\n")
    (p / "extra").write_text("x\n")
    st = repos.inspect(p, env["cfg"])
    assert st["dirty"] == 1 and st["untracked"] == 1
    assert "no-remote" in st["flags"]


# ------------------------------------------------------------------- cockpit
def test_add_by_name_path_and_cwd(env, monkeypatch):
    a = make_repo(env["projects"], "alpha")
    b = make_repo(env["projects"], "beta", remote="git@github.com:me/beta.git")
    c = make_repo(env["projects"], "gamma")
    assert cockpit.add("alpha", env["cfg"])["added"]
    assert cockpit.add(str(b), env["cfg"])["added"]
    (c / "sub").mkdir()
    monkeypatch.chdir(c / "sub")
    assert cockpit.add(None, env["cfg"])["cockpit"]["name"] == "gamma"
    listed = cockpit.load(env["cfg"])["cockpits"]
    assert [x["name"] for x in listed] == ["alpha", "beta", "gamma"]
    # cockpit ids are per checkout (path based), never the remote
    assert listed[1]["id"].startswith("beta-") and "github" not in listed[1]["id"]


def test_add_twice_is_a_no_op_even_through_a_symlink(env):
    a = make_repo(env["projects"], "alpha")
    link = env["tmp"] / "link-to-alpha"
    link.symlink_to(a)
    assert cockpit.add("alpha", env["cfg"])["added"]
    again = cockpit.add(str(link), env["cfg"])
    assert again["added"] is False
    assert len(cockpit.load(env["cfg"])["cockpits"]) == 1


def test_root_reached_through_a_symlink_still_dedupes(env):
    """Discovery returns paths as globbed. When a root sits behind a symlink, a repo
    added by name must still match the same repo added by its real path."""
    make_repo(env["projects"], "alpha")
    linked = env["tmp"] / "linked-coding"
    linked.symlink_to(env["tmp"] / "Coding")
    cfg = {**env["cfg"], "roots": [str(linked / "*" / "*")]}
    by_name = cockpit.add("alpha", cfg)
    assert by_name["cockpit"]["path"] == str((env["projects"] / "alpha").resolve())
    assert cockpit.add(str(env["projects"] / "alpha"), cfg)["added"] is False


def test_two_checkouts_of_one_remote_get_distinct_ids(env):
    a = make_repo(env["projects"], "app", remote="git@github.com:me/app.git")
    b = make_repo(env["tmp"] / "Coding" / "college", "app-copy", remote="git@github.com:me/app.git")
    ia = cockpit.add(str(a), env["cfg"])["cockpit"]["id"]
    ib = cockpit.add(str(b), env["cfg"])["cockpit"]["id"]
    assert ia != ib
    cockpit.remove(ib, env["cfg"])           # removing one leaves the other alone
    assert [c["id"] for c in cockpit.load(env["cfg"])["cockpits"]] == [ia]


def test_spec_reports_whether_the_name_is_unique(env):
    make_repo(env["projects"], "solo")
    make_repo(env["projects"], "twin")
    make_repo(env["tmp"] / "Coding" / "college", "twin")
    cockpit.add("solo", env["cfg"])
    cockpit.add(str(env["projects"] / "twin"), env["cfg"])
    assert cockpit.spec("solo", env["cfg"])["unique_name"] is True
    assert cockpit.spec(str((env["projects"] / "twin").resolve()), env["cfg"])["unique_name"] is False


def test_default_launch_is_code_kitty_firefox(env):
    a = make_repo(env["projects"], "alpha")
    entry = cockpit.add("alpha", env["cfg"])["cockpit"]
    cmds = [x["cmd"][0] for x in entry["launch"]]
    assert cmds == ["code", "kitty", "firefox"]
    # the cockpit's kitty is recognisable by its own window class
    assert entry["launch"][1]["cmd"][1:3] == ["--class", cockpit.KITTY_CLASS]
    assert entry["launch"][0]["cmd"][1] == str(a.resolve())


def test_spec_appends_urls_to_firefox_only(env):
    make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    cockpit.set_urls("alpha", ["https://a.example", "https://b.example"], env["cfg"])
    env["cfg"]["own_instances"] = False     # the plain commands (own copies: below)
    launch = cockpit.spec("alpha", env["cfg"])["launch"]
    # --new-window takes one url; the rest follow as tabs
    assert launch[2]["cmd"] == ["firefox", "--new-window", "https://a.example"]
    # tabs are chained after the window, in one shell command, not raced
    assert len(launch) == 3
    assert launch[2]["shell"] == "firefox --new-window https://a.example && sleep 1 && firefox --new-tab https://b.example"
    assert "https://a.example" not in launch[0]["cmd"] + launch[1]["cmd"]


# ------------------------------------------------------- cockpit's own apps
def fake_firefox_profile(home: Path) -> Path:
    base = home / ".mozilla" / "firefox"
    prof = base / "abc.default-release"
    (prof / "storage" / "default" / "moz-extension+++x").mkdir(parents=True)
    (prof / "storage" / "default" / "https+++site.example").mkdir(parents=True)
    (prof / "sessionstore-backups").mkdir()
    for f in ["prefs.js", "cookies.sqlite", "logins.json", "sessionstore.jsonlz4"]:
        (prof / f).write_text(f)
    (prof / "storage" / "default" / "moz-extension+++x" / "data").write_text("ext")
    (prof / "storage" / "default" / "https+++site.example" / "data").write_text("site")
    (base / "profiles.ini").write_text(
        "[Install1]\nDefault=abc.default-release\n\n"
        "[Profile0]\nName=default-release\nIsRelative=1\nPath=abc.default-release\n")
    return prof


def test_cockpit_apps_are_their_own_copies(env):
    """Parked cockpit windows must not keep your everyday Firefox and VS Code
    running, or your own session is never saved: they get copies of their own."""
    home = Path(os.environ["HOME"])
    fake_firefox_profile(home)
    user = home / ".config" / "Code" / "User"
    (user / "globalStorage").mkdir(parents=True)
    (user / "settings.json").write_text("{}")
    (user / "globalStorage" / "state.vscdb").write_text("signins")
    (user / "globalStorage" / "storage.json").write_text("windows")
    make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    launch = cockpit.spec("alpha", env["cfg"])["launch"]
    data = Path(env["cfg"]["data_dir"])

    code = launch[0]["cmd"]
    assert code[:3] == ["code", "--user-data-dir", str(data / "vscode")]
    mine = data / "vscode" / "User"
    assert (mine / "settings.json").resolve() == (user / "settings.json")      # shared
    assert (mine / "globalStorage" / "state.vscdb").read_text() == "signins"   # copied
    assert not (mine / "globalStorage" / "storage.json").exists()              # not the window list

    ff = launch[2]["cmd"]
    prof = data / "firefox"
    assert ff[:3] == ["firefox", "--profile", str(prof)]
    assert (prof / "cookies.sqlite").exists() and (prof / "logins.json").exists()
    assert not (prof / "sessionstore.jsonlz4").exists() and not (prof / "sessionstore-backups").exists()
    assert (prof / "storage" / "default" / "moz-extension+++x" / "data").exists()
    assert not (prof / "storage" / "default" / "https+++site.example").exists()
    assert 'browser.startup.page", 1' in (prof / "user.js").read_text()
    # kitty is its own process anyway
    assert launch[1]["cmd"][0] == "kitty"


def test_cockpit_firefox_cold_start_takes_every_url_at_once(env):
    make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    cockpit.set_urls("alpha", ["https://a.example", "https://b.example"], env["cfg"])
    prof = str(Path(env["cfg"]["data_dir"]) / "firefox")
    cold = cockpit.spec("alpha", env["cfg"])["launch"][2]
    # not running: one command (a chain would wait for Firefox to quit)
    assert cold["cmd"] == ["firefox", "--profile", prof, "https://a.example", "https://b.example"]
    assert "&&" not in cold["shell"]
    # running (its lock names a live process): window, then the tab chained
    os.symlink(f"127.0.0.1:+{os.getpid()}", Path(prof) / "lock")
    warm = cockpit.spec("alpha", env["cfg"])["launch"][2]
    assert warm["cmd"] == ["firefox", "--profile", prof, "--new-window", "https://a.example"]
    assert warm["shell"].endswith(f"firefox --profile {prof} --new-tab https://b.example")


def test_spec_shell_form_is_quoted(env):
    p = make_repo(env["projects"], "with space")
    cockpit.add(str(p), env["cfg"])
    item = cockpit.spec("with space", env["cfg"])["launch"][0]
    import shlex
    assert shlex.split(item["shell"]) == item["cmd"]
    assert "'" in item["shell"]


def test_remove_by_name_id_and_path(env):
    for n in ("alpha", "beta", "gamma"):
        make_repo(env["projects"], n, remote=f"git@github.com:me/{n}.git" if n == "beta" else None)
        cockpit.add(n, env["cfg"])
    beta_id = next(c["id"] for c in cockpit.load(env["cfg"])["cockpits"] if c["name"] == "beta")
    cockpit.remove("alpha", env["cfg"])
    cockpit.remove(beta_id, env["cfg"])
    cockpit.remove(str(env["projects"] / "gamma"), env["cfg"])
    assert cockpit.load(env["cfg"])["cockpits"] == []
    with pytest.raises(cockpit.CockpitError):
        cockpit.remove("alpha", env["cfg"])


def test_missing_repo_still_listed_and_removable(env):
    import shutil
    a = make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    shutil.rmtree(a)
    row = cockpit.listing(env["cfg"])["cockpits"][0]
    assert row["exists"] is False and "git" not in row
    cockpit.remove("alpha", env["cfg"])


def test_ambiguous_name_asks_for_a_path(env):
    make_repo(env["projects"], "same")
    make_repo(env["tmp"] / "Coding" / "college", "same")
    with pytest.raises(cockpit.CockpitError, match="more than one"):
        cockpit.add("same", env["cfg"])


def test_not_a_repo_is_refused(env):
    d = env["projects"] / "plain"
    d.mkdir()
    with pytest.raises(cockpit.CockpitError, match="not a git repo"):
        cockpit.add(str(d), env["cfg"])


def test_candidates_exclude_added(env):
    make_repo(env["projects"], "alpha")
    make_repo(env["projects"], "beta")
    cockpit.add("alpha", env["cfg"])
    assert [c["name"] for c in cockpit.candidates(env["cfg"])["candidates"]] == ["beta"]


def test_corrupt_state_is_refused_not_overwritten(env):
    make_repo(env["projects"], "alpha")
    state = Path(env["cfg"]["data_dir"]) / "cockpits.json"
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text("{not json")
    with pytest.raises(cockpit.CockpitError, match="will not overwrite"):
        cockpit.add("alpha", env["cfg"])
    assert state.read_text() == "{not json"


def test_save_leaves_no_temp_files(env):
    make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    left = [p.name for p in Path(env["cfg"]["data_dir"]).iterdir()]
    assert left == ["cockpits.json"]


def test_listing_carries_git_state(env):
    a = make_repo(env["projects"], "alpha")
    (a / "README").write_text("changed\n")
    cockpit.add("alpha", env["cfg"])
    g = cockpit.listing(env["cfg"])["cockpits"][0]["git"]
    assert g["branch"] == "main" and g["dirty"] == 1


# ----------------------------------------------------------------------- CLI
def test_cli_json_round_trip(env, capsys):
    make_repo(env["projects"], "alpha")
    assert cli.main(["cockpit", "add", "alpha", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["added"] and out["cockpit"]["name"] == "alpha"
    assert cli.main(["cockpit", "list", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["cockpits"][0]["name"] == "alpha"


def test_cli_error_is_json_and_nonzero(env, capsys):
    assert cli.main(["cockpit", "remove", "nope", "--json"]) == 1
    assert "no cockpit" in json.loads(capsys.readouterr().out)["error"]


# --------------------------------------------------------------------- notes
def test_notes_add_and_parse(env):
    cfg = env["cfg"]
    notes.add("rid-1", "first thought", "alpha", cfg)
    notes.add("rid-1", "second thought", "alpha", cfg)
    notes.set_pinned("rid-1", "always run tests", "alpha", cfg)
    parsed = notes.parse(notes.read("rid-1", "alpha", cfg))
    assert parsed["pinned"].strip() == "always run tests"
    assert any("second thought" in e for e in parsed["entries"])
    assert any("first thought" in e for e in parsed["entries"])


# -------------------------------------------------------------------- agents
def event(name, **more):
    return {"session_id": "s1", "hook_event_name": name, "cwd": "/tmp/x", **more}


def state(env):
    return agents.sessions(env["cfg"]).get("s1", {}).get("state")


def test_a_session_follows_its_hooks(env):
    cfg = env["cfg"]
    agents.handle(event("UserPromptSubmit"), cfg)
    assert state(env) == "working"
    agents.handle(event("PermissionRequest", tool_name="Bash"), cfg)
    assert agents.sessions(cfg)["s1"]["detail"] == "wants to use Bash"
    agents.handle(event("Stop"), cfg)
    assert state(env) == "done"
    agents.handle(event("SessionEnd"), cfg)
    assert state(env) is None


def test_a_subagent_only_clears_its_own_question(env):
    cfg = env["cfg"]
    agents.handle(event("PermissionRequest", tool_name="Bash", agent_id="a"), cfg)
    agents.handle(event("PostToolUse", agent_id="a"), cfg)
    assert state(env) == "working"
    agents.handle(event("Stop"), cfg)
    agents.handle(event("PostToolUse", agent_id="a"), cfg)
    assert state(env) == "done"


def test_prune_drops_sessions_without_a_process(env):
    cfg = env["cfg"]
    agents.state_path(cfg).write_text(json.dumps({"sessions": {"s1": {"pid": 2 ** 30}}}))
    agents.prune(cfg)
    assert agents.sessions(cfg) == {}


def test_setup_keeps_other_settings_and_is_reversible(env, monkeypatch):
    claude = env["tmp"] / "claude"
    claude.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude))
    mine = {"type": "command", "command": "echo mine"}
    old = {"type": "command", "command": agents.OLD_MARKS[0]}
    original = {"theme": "dark", "hooks": {"Stop": [{"hooks": [mine, old]}]}}
    (claude / "settings.json").write_text(json.dumps(original))

    assert agents.setup()["changed"]
    assert not agents.setup()["changed"]
    text = (claude / "settings.json").read_text()
    assert "echo mine" in text and agents.OLD_MARKS[0] not in text

    agents.setup(remove=True)
    assert json.loads((claude / "settings.json").read_text()) == {
        "theme": "dark", "hooks": {"Stop": [{"hooks": [mine]}]}}


def test_usage_limits_are_read_from_the_report():
    text = "Current session: 12% used · resets 6pm (Asia/Kolkata)\nCurrent week (all models): 40% used"
    assert [(r["label"], r["used"]) for r in agents.parse_limits(text)] == [("Session", 12), ("Week", 40)]
