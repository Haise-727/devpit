"""The window, used for real with no screen. Skipped without PySide6."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6.QtTest")
QA = Path(__file__).resolve().parents[1] / "qa" / "window"


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    home = tmp_path_factory.mktemp("window") / "devpit-qa-home"
    subprocess.run([sys.executable, str(QA / "demo.py"), str(home)], check=True, capture_output=True)
    env = dict(os.environ)
    pictures = [os.environ["DEVPIT_PICTURES"]] if os.environ.get("DEVPIT_PICTURES") else []
    done = subprocess.run([sys.executable, str(QA / "drive.py"), str(home), *pictures], env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-3000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_every_page_loads_cleanly(report):
    assert report["warnings"] == []


def test_a_tap_never_removes_and_a_hold_does(report):
    assert report["tap"] == []
    assert len(report["hold"]) == 1
    assert report["hold"][0].startswith("close lantern") and "--forget --yes" in report["hold"][0]


def test_unsaved_work_is_asked_about_before_closing(report):
    assert len(report["asked"]) == 1 and "--force" not in report["asked"][0]
    assert len(report["forced"]) == 1 and "--force" in report["forced"][0]


def test_typing_searches(report):
    assert report["focus"] == "orch"
