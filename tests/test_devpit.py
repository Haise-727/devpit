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

from devpit import actions, agents, apps, cli, cockpit, identity, notes, repos, sizes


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


def test_spec_runs_everything_inside_the_repo(env):
    make_repo(env["projects"], "alpha")
    entry = cockpit.add("alpha", env["cfg"])["cockpit"]
    cockpit.set_urls("alpha", ["https://a.example", "https://b.example"], env["cfg"])
    launch = cockpit.spec("alpha", env["cfg"])["launch"]
    assert [x["app"] for x in launch] == ["code", "kitty", "firefox"]
    for item in launch:
        assert item["cmd"][1:3] == ["run", entry["id"]] and item["cmd"][0].endswith("devpit")
    assert launch[2]["cmd"][3:] == ["firefox", "https://a.example", "https://b.example"]
    env["cfg"]["own_instances"] = False                      # your everyday apps
    assert cockpit.spec("alpha", env["cfg"])["launch"][0]["cmd"][0] == "code"


def test_apps_can_be_chosen(env):
    a = make_repo(env["projects"], "alpha")
    cockpit.add("alpha", env["cfg"])
    launch = cockpit.set_apps("alpha", ["kitty", "obsidian --new"], env["cfg"])["cockpit"]["launch"]
    assert launch[0]["cmd"][:3] == ["kitty", "--class", cockpit.KITTY_CLASS]
    assert launch[1]["cmd"] == ["obsidian", "--new"]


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


def test_each_repo_gets_its_own_copies(env):
    """Two repos never share a browser or editor, and neither is your own."""
    home = Path(os.environ["HOME"])
    fake_firefox_profile(home)
    user = home / ".config" / "Code" / "User"
    (user / "globalStorage").mkdir(parents=True)
    (user / "settings.json").write_text("{}")
    (user / "globalStorage" / "state.vscdb").write_text("signins")
    (user / "globalStorage" / "storage.json").write_text("windows")

    one, two = env["tmp"] / "repos" / "one", env["tmp"] / "repos" / "two"
    code = apps.own_instance(["code", "/x"], one)
    assert code == ["code", "--user-data-dir", str(one / "vscode"), "/x"]
    assert apps.own_instance(["code", "/x"], two)[2] == str(two / "vscode")
    mine = one / "vscode" / "User"
    assert (mine / "settings.json").resolve() == (user / "settings.json")      # shared
    assert (mine / "globalStorage" / "state.vscdb").read_text() == "signins"   # copied
    assert not (mine / "globalStorage" / "storage.json").exists()              # not the window list

    ff = apps.own_instance(["firefox"], one)
    prof = one / "firefox"
    assert ff == ["firefox", "--profile", str(prof)]
    assert (prof / "cookies.sqlite").exists() and (prof / "logins.json").exists()
    assert not apps.firefox_has_session(prof)                 # your tabs stay yours
    assert (prof / "storage" / "default" / "moz-extension+++x" / "data").exists()
    assert not (prof / "storage" / "default" / "https+++site.example").exists()
    assert 'browser.startup.page", 3' in (prof / "user.js").read_text()
    assert apps.own_instance(["kitty"], one) == ["kitty"]     # its own process anyway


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


# ------------------------------------------------------- sizes and venv removal
def test_two_clones_of_one_remote_are_measured_apart(env):
    url = "git@github.com:someone/thing.git"
    a = make_repo(env["projects"], "thing", url)
    b = make_repo(env["projects"], "thing-v2", url)
    data = sizes.scan([a, b], env["cfg"])
    assert sorted(Path(v["path"]).name for v in data["sizes"].values()) == ["thing", "thing-v2"]


def test_an_old_size_is_measured_again(env):
    a = make_repo(env["projects"], "one")
    sizes.scan([a], env["cfg"])
    assert sizes.scan([a], env["cfg"])["measured"] == 0
    cache = sizes.load_cache(env["cfg"])
    for entry in cache.values():
        entry["measured_at"] = "2020-01-01T00:00:00+00:00"
    sizes.save_cache(cache, env["cfg"])
    assert sizes.scan([a], env["cfg"])["measured"] == 1


def venv_at(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "pyvenv.cfg").write_text("version = 3.12\n")
    return path


def test_a_venv_inside_a_project_can_be_removed(env):
    repo = make_repo(env["projects"], "app")
    plan = actions.preview_venv_remove(str(venv_at(repo / ".venv")), env["cfg"])
    assert plan["destructive"]


def test_a_folder_that_only_shares_a_prefix_is_refused(env):
    outside = venv_at(env["tmp"] / "Coding-backup" / "app" / ".venv")
    with pytest.raises(actions.ActionError, match="not inside a project"):
        actions.preview_venv_remove(str(outside), env["cfg"])


def test_a_project_is_never_removed_as_a_venv(env):
    repo = make_repo(env["projects"], "app")
    with pytest.raises(actions.ActionError, match="whole project"):
        actions.preview_venv_remove(str(venv_at(repo)), env["cfg"])
