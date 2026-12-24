"""Models, server preset, agent config and chat copying. No network, no GPU."""
from __future__ import annotations
import json

import pytest

from devpit import actions, ai, cli, config, models, server


def cfg_for(tmp_path, **more):
    return {**config.DEFAULTS, "data_dir": str(tmp_path / "data"),
            "model_store": str(tmp_path / "store"), **more}


def add_model(cfg, name, bytes_=10, extra=()):
    folder = models.llm_dir(cfg) / name
    folder.mkdir(parents=True)
    (folder / f"{name}.Q4_K_M.gguf").write_bytes(b"x" * bytes_)
    for f in extra:
        (folder / f).write_bytes(b"y")
    return folder


def files(*sizes_gb):
    return [{"path": p, "size": int(gb * 1e9), "sha256": None} for p, gb in sizes_gb]


# --------------------------------------------------------------------- picking
def test_picks_the_best_quant_that_fits():
    opts = models.choices(files(("m-Q3_K_L.gguf", 18.2), ("m-Q4_K_M.gguf", 21.2),
                                ("m-Q4_K_S.gguf", 19.9), ("m-mmproj-BF16.gguf", 0.9)))
    assert [o["name"] for o in opts] == ["m-Q3_K_L.gguf", "m-Q4_K_M.gguf", "m-Q4_K_S.gguf"]
    assert models.pick(opts, 18.6)["name"] == "m-Q3_K_L.gguf"
    assert models.pick(opts, 25)["name"] == "m-Q4_K_M.gguf"
    assert models.pick(opts, 1, quant="q4_k_s")["name"] == "m-Q4_K_S.gguf"    # forced
    with pytest.raises(models.ModelError, match="nothing fits"):
        models.pick(opts, 5)


def test_split_files_are_one_model():
    opts = models.choices(files(("a/m-Q4_K_M-00002-of-00002.gguf", 3),
                                ("a/m-Q4_K_M-00001-of-00002.gguf", 4)))
    assert len(opts) == 1 and opts[0]["gb"] == 7.0
    assert opts[0]["files"][0]["path"].endswith("00001-of-00002.gguf")


def test_installed_skips_unfinished_downloads(tmp_path):
    cfg = cfg_for(tmp_path)
    add_model(cfg, "ready", extra=["ready-mmproj.gguf"])
    half = models.llm_dir(cfg) / "half"
    half.mkdir()
    (half / "half.Q4_K_M.gguf.part").write_bytes(b"x")
    found = models.installed(cfg)
    assert [m["name"] for m in found] == ["ready"]
    assert found[0]["mmproj"].endswith("mmproj.gguf")


def test_preset_lists_every_model_and_keeps_images_off_the_gpu(tmp_path):
    cfg = cfg_for(tmp_path)
    add_model(cfg, "plain")
    add_model(cfg, "sees", extra=["sees-mmproj.gguf"])
    text = server.preset_text(models.installed(cfg), cfg)
    assert "[plain]\nmodel = " in text and "[sees]" in text
    assert text.count("no-mmproj-offload = true") == 1
    assert f"ctx-size = {cfg['llm_context']}" in text


# ----------------------------------------------------------------------- agent
def test_config_offers_every_model_and_keeps_yours(tmp_path, monkeypatch):
    cfg = cfg_for(tmp_path)
    add_model(cfg, "small", 10)
    add_model(cfg, "big", 100)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    path = ai.config_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"theme": "x", "model": "someone/else", "providers": {"someone": {}}}))

    assert ai.sync_config(cfg)["changed"]
    data = json.loads(path.read_text())
    assert data["theme"] == "x" and "someone" in data["providers"]
    assert data["model"] == "someone/else"                  # your choice stays
    assert sorted(data["providers"]["devpit"]["models"]) == ["big", "small"]
    assert not ai.sync_config(cfg)["changed"]
    assert ai.sync_config(cfg, "small")["model"] == "devpit/small"
    with pytest.raises(ai.AgentError):
        ai.sync_config(cfg, "nope")


def test_config_that_is_not_json_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    path = ai.config_path()
    path.parent.mkdir(parents=True)
    path.write_text("// mine\n{}")
    with pytest.raises(ai.AgentError):
        ai.sync_config(cfg_for(tmp_path))
    assert path.read_text() == "// mine\n{}"


def test_an_imported_chat_is_a_new_chat_in_the_new_folder(tmp_path):
    export = {"info": {"id": "ses_abc", "parentID": "ses_z", "location": {"directory": "/old"}},
              "messages": [{"id": "msg_1", "text": "hi"}]}
    out = ai.prepare_import(export, tmp_path)
    assert out["info"]["id"] != "ses_abc" and out["info"]["id"].startswith("ses_")
    assert "parentID" not in out["info"]
    assert out["messages"][0]["id"] != "msg_1" and out["messages"][0]["text"] == "hi"
    assert out["info"]["location"] == out["location"] == {"directory": str(tmp_path)}
    assert export["info"]["id"] == "ses_abc"                # the original is untouched
    with pytest.raises(ai.AgentError):
        ai.prepare_import({"nope": 1}, tmp_path)


# ------------------------------------------------------------------------ JSON
def test_do_with_yes_and_json_prints_only_json(monkeypatch, capsys):
    monkeypatch.setattr(actions, "plan_for", lambda *a: {
        "action": "x", "target": "t", "detail": "d", "warnings": ["w"], "destructive": True})
    monkeypatch.setattr(actions, "execute", lambda plan, cfg: {"ok": True, "message": "done"})
    assert cli.main(["do", "port.kill", "1", "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "message": "done"}


def test_the_login_unit_has_the_same_limits_and_safe_quoting(tmp_path):
    cfg = cfg_for(tmp_path, data_dir=str(tmp_path / "data 100% $x"))
    text = server.unit_text(cfg)
    assert "MemoryMax=" in text and "OOMScoreAdjust=900" in text
    assert 'data 100%% $$x/llm-models.ini"' in text
    assert "WantedBy=default.target" in text


def test_enable_writes_a_unit_and_disable_removes_it(tmp_path, monkeypatch):
    cfg = cfg_for(tmp_path)
    add_model(cfg, "tiny")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(server.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(server, "running", lambda: False)
    calls = []

    def fake(*args):
        calls.append(args)
        return server.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(server, "_systemctl", fake)
    server.enable(cfg)
    assert server.unit_file().is_file() and ("enable", "--now", server.UNIT) in calls
    assert server.disable()["was"] and not server.unit_file().exists()
    assert not server.disable()["was"]
