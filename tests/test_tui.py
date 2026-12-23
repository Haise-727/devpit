"""The terminal interface's logic, without a screen."""
from devpit import config as cfg_mod
from devpit import models, tui


def scanned(name, path, **over):
    row = {"name": name, "path": path, "id": name, "branch": "main", "dirty": 0, "staged": 0,
           "untracked": 0, "ahead": 0, "behind": 0, "stashes": 0, "flags": [],
           "last_commit_at": None, "last_commit_subject": None}
    return dict(row, **over)


def test_open_repos_come_first_and_twins_are_told_apart(tmp_path):
    rows = tui.merge_repos(
        [scanned("app", f"{tmp_path}/a/app"), scanned("app", f"{tmp_path}/b/app"), scanned("zed", f"{tmp_path}/zed")],
        [{"id": "zed-1", "name": "zed", "path": f"{tmp_path}/zed", "launch": [{"cmd": ["code"]}]}],
        [{"id": "zed-1", "open": True, "ram_mb": 2048, "windows": 1, "processes": 1}])
    assert [r["label"] for r in rows] == ["zed", "app (a)", "app (b)"]
    text = "\n".join(line for line, _ in tui.repo_detail(rows[0], []))
    assert "1 window, 1 process, 2.0 GB" in text


def test_text_is_cut_by_screen_columns_not_characters():
    assert tui.cells("ab") == 2 and tui.cells("日本") == 4
    assert tui.fit("日本語のチャット", 7) == "日本語…"
    assert tui.cells(tui.fit("日本語のチャット", 7)) <= 7
    assert tui.fit("short", 10) == "short"


def test_control_characters_never_reach_the_terminal():
    assert tui.clean("fix\x1b[2Jthis\n") == "fix [2Jthis "


def test_typed_folders_become_search_patterns(tmp_path):
    repo = tmp_path / "one"
    (repo / ".git").mkdir(parents=True)
    assert tui.parse_roots(f"~/work/ , {repo}, ~/src/*,") == ["~/work/*", str(repo), "~/src/*"]


def test_ago_reads_dates_and_milliseconds():
    assert tui.ago(1_000_000, now=1000 + 7200) == "2 h ago"
    assert tui.ago(None) == "never"


def test_saving_settings_keeps_the_other_keys(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    path.write_text('{"stash_pile": 9}')
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", path)
    cfg_mod.save({"model_store": "/x"})
    assert cfg_mod.load()["stash_pile"] == 9 and cfg_mod.load()["model_store"] == "/x"


def test_a_model_with_unusual_sizes_still_gets_the_largest_that_fits():
    options = [{"name": "m-Q8_0.gguf", "gb": 4.0}, {"name": "m-F16.gguf", "gb": 8.0}]
    assert models.pick(options, 5.0)["name"] == "m-Q8_0.gguf"


def test_keys_move_between_tabs_and_q_waits_for_a_download(monkeypatch):
    app = tui.App(dict(cfg_mod.DEFAULTS))
    monkeypatch.setattr(app, "load_chats", lambda: None)
    monkeypatch.setattr(app, "refresh", lambda: None)
    monkeypatch.setattr(app, "recheck", lambda: None)
    app.key("2")
    assert tui.TABS[app.tab] == "Models"
    app.busy.add("download")
    app.key("q")
    assert not app.quit
    app.key("q")
    assert app.quit
