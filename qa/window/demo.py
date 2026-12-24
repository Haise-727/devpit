"""Made-up repos, notes and settings for trying the window, under a throwaway HOME."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

home = Path(sys.argv[1]).resolve()
if home == Path.home().resolve() or not home.name.startswith("devpit-qa-home"):
    sys.exit("demo.py: give it a throwaway folder named devpit-qa-home*")
shutil.rmtree(home, ignore_errors=True)
home.mkdir(parents=True)
ENV = dict(os.environ, HOME=str(home), GIT_CONFIG_GLOBAL=str(home / ".gitconfig"), GIT_CONFIG_NOSYSTEM="1")
for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
    ENV.pop(name, None)
CLI = str(Path(__file__).resolve().parents[2] / "bin" / "devpit")


def git(folder, *words, ago=0):
    stamp = f"@{int(time.time()) - ago} +0000"
    subprocess.run(["git", "-C", str(folder), *words], check=True, capture_output=True,
                   env=dict(ENV, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp))


def write(path, text="x\n", size=0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if size:
        with path.open("wb") as out:
            out.write(b"\0" * size)


write(home / ".gitconfig", "[user]\n\tname = Demo\n\temail = demo@example.invalid\n[init]\n\tdefaultBranch = main\n")
REPOS = [  # name, last commit, its age in seconds, changed files, commits not pushed
    ("orchard", "Add the harvest calendar", 3_000, 0, 2),
    ("lantern", "Fix the dimmer on slow buses", 9_000, 3, 0),
    ("tidepool", "Cache the tide tables", 80_000, 0, 0),
    ("pebble-notes", "Search inside attachments", 200_000, 1, 1),
    ("weather-station", "Read the wind vane", 900_000, 0, 0),
    ("a-repository-with-a-rather-long-name-indeed", "Initial commit", 4_000_000, 0, 0),
]
for name, subject, ago, changed, ahead in REPOS:
    repo = home / "Coding" / name
    write(repo / "README.md", f"# {name}\n")
    write(repo / "node_modules/big/blob.bin", size=3_000_000)
    write(repo / ".gitignore", "node_modules/\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "Initial commit", ago=ago + 500)
    remote = home / "remotes" / f"{name}.git"
    remote.mkdir(parents=True)
    git(remote, "init", "-q", "--bare")
    git(repo, "remote", "add", "origin", str(remote))
    if not ahead:
        write(repo / "work.txt", subject + "\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", subject, ago=ago)
    git(repo, "push", "-qu", "origin", "main")
    for n in range(ahead):
        write(repo / f"work{n}.txt", subject + "\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-qm", subject, ago=ago - n)
    for n in range(changed):
        write(repo / f"draft{n}.txt", "not committed\n")

write(home / ".config/devpit/config.json",
      json.dumps({"roots": ["~/Coding/*"], "model_store": str(home / "models")}, indent=2))


def devpit(*words):
    subprocess.run([CLI, *words], check=True, capture_output=True, env=ENV)


for name in ("orchard", "lantern", "tidepool"):
    devpit("cockpit", "add", str(home / "Coding" / name))
devpit("note", "add", "the dimmer still flickers below 5 percent", "--repo", "lantern")
devpit("note", "add", "try a longer debounce", "--repo", "lantern")
