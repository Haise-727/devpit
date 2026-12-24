# devpit

A developer cockpit. It finds every git repo on your machine and says what state
each one is in. It can give each repo its own editor, browser and terminal, and
it can run local AI models that every app on the machine can use. It also shows
where your disk is going, what a dev machine has piled up (containers, images,
volumes, virtualenvs, listening ports), and keeps notes per project.

Run `devpit` for the terminal interface, `devpit window` for a window, or use the
commands. Every command can print JSON, so a desktop panel can show the same
thing.

It runs on plain Python 3.11 with no dependencies. Only the window needs more:
PySide6.

## Install

```sh
git clone https://github.com/Haise-727/devpit
ln -s "$PWD/devpit/bin/devpit" ~/.local/bin/devpit
devpit
```

`bin/devpit` runs the checkout with the system Python, so an active project
virtualenv never gets in the way. To install it as a package instead:
`pipx install ./devpit`.

[docs/INSTALL.md](docs/INSTALL.md) walks through each part on another machine,
with package names per distribution and what differs without Hyprland.

Only `git` is required. The rest is used when it is there, and the Setup screen
shows what your machine has.

| For | You need |
|---|---|
| Repo mode | a systemd user session, plus VS Code, Firefox and kitty for what it opens |
| Knowing which window belongs to which repo, and the session cache | Hyprland |
| Local models | llama.cpp with a GPU backend (on Arch: `llama-cpp` and `ggml-cuda` or `ggml-vulkan`) |
| The coding agent and its chats | opencode |
| The window | PySide6 (on Arch: `pyside6` and `qt6-svg`) |
| The monitor | `docker` and `ss` |

## Terminal interface

`devpit` on its own (or `devpit ui`) opens four screens: Repos, Models, Chats and
Setup. The keys for each screen are on the bottom line. The first run starts on
Setup, where you say which folders your repos live in.

## Window

```sh
window/install.sh         # PySide6, a devpit-window command and an app entry
devpit window             # open it
devpit window models      # open on a page
```

The window is a program of its own, made with Qt. It has a page for your repos,
and one each for models, chats, the machine (containers, ports, environments),
disk use and settings. It runs the same commands you would type and shows what
they answer. Removing or deleting anything is a button you hold down. Running it
again brings the open window forward.

Typing on the repos page searches. The arrows choose a repo and Enter opens it.
Ctrl+O opens notes and chats for the chosen repo, Ctrl+T starts the agent there
and Ctrl+, opens the settings. Under Ashura the window wears the colours of your
wallpaper. Elsewhere it follows your light or dark setting.

## Repo mode

```sh
devpit open myapp                     # its editor, terminal and browser
devpit close myapp                    # close all of it
devpit close myapp --session          # session cache: pause it, free RAM
devpit close myapp --deep             # deep cache: remember it, close it
devpit close myapp --forget           # take it out of repo mode
devpit status                         # what is open and the RAM it uses
devpit doctor                         # which repo owns each window
devpit apps myapp code kitty firefox  # choose what opening it starts
```

Each repo gets its own apps, not another window of yours. It has its own Firefox
profile and its own VS Code data folder, both copied from yours the first time so
you stay signed in. Everything it runs sits in the repo's own systemd slice.

A program belongs to a repo because of where it runs, never because of a window
title. So `devpit close` ends exactly what that repo started, including dev
servers, and leaves your own browser and editor alone. `code .` typed in a
repo's terminal and links clicked there stay in the repo.

A window with unsaved work stops the close and says which one it is. `--force`
closes it anyway. Without Hyprland devpit cannot ask windows, so there only a
program running in a terminal stops the close.

### Putting a repo away

| | RAM | Coming back | Running programs |
| --- | --- | --- | --- |
| Session cache | part of it stays, compressed | at once | paused, then carry on |
| Deep cache | none | the apps start again | stopped |

`devpit open` brings a repo back from either.

The **session cache** needs Hyprland. It pauses every process except the ones that own a window,
and pushes the repo's memory into compressed swap. A paused window owner would
look hung to the compositor, so those keep running. How much RAM this frees
depends on how much swap is free: with zram nearly full it frees little.

The **deep cache** writes down which apps were open, how many editor windows,
and the folder of every terminal, then closes the repo. Opening it starts them
again. Editors and browsers bring back their own tabs. A program that was
running in a terminal is named in the list but not started again. While a repo
is open the list is also saved every minute and before a shutdown from Ashura,
so after a reboot or a power cut it comes back the same way.

`--forget` closes the repo and deletes what devpit keeps for it, including the
logins made in its browser. The code is never touched.

This costs memory and disk. An open repo with all three apps uses about 2 GB of
RAM, and each repo keeps its own copy of your Firefox profile. Setting
`"own_instances": false` opens your everyday apps instead, and devpit then does
not track or close them.

devpit never moves windows. That is the window manager's side. Ashura used to do
it in Hyprland, with a space of its own for the repo you are working on. It no
longer ships that; the files are kept in [ashura/](ashura/). `devpit cockpit`
manages the list of repos (`add`, `list`, `remove`, `urls`).

## Speed

```sh
devpit speed               # what is set
devpit speed fast          # answer without thinking first
devpit speed balanced      # think up to about 2000 tokens first
devpit speed best          # think as long as needed
```

## Local models

```sh
devpit model add unsloth/Qwen3.5-9B-GGUF   # download from Hugging Face
devpit model list
devpit model use qwen3.5-9b                # which one the agent starts on
devpit model remove qwen3.5-9b --yes
devpit server                              # start, stop, unload
devpit server enable                       # start at login, so any app can count on it
devpit agent start                         # a coding agent in this repo
devpit agent start --continue              # carry on the last chat
devpit agent start --user                  # or in your own space
devpit chat list                           # this repo's chats
devpit chat import <id> --from otherapp    # copy a chat here
```

`model add` picks the best size of a model that fits your machine (or the one you
name with `--quant`), checks it against the publisher's checksum, and carries on
where it stopped if the download breaks. Models are large, so point
`model_store` at a roomy drive.

One server at `http://127.0.0.1:9931/v1` serves every app that speaks the OpenAI
API. It loads a model when something asks for it, holds one at a time and drops
it after 15 minutes of quiet. It has a memory ceiling and is the first thing the
system kills if memory runs out.

The agent is opencode. devpit adds a provider called `devpit` to
`~/.config/opencode/opencode.json` and keeps a copy of your file as
`opencode.json.before-devpit`. A chat belongs to the repo it was made in. It
only moves when you import it, and the original stays where it was.

## Repos, disk and clutter

```sh
devpit repos                # every repo: branch, unpushed and uncommitted work, stashes, flags
devpit size                 # disk used per repo, and what is eating it
devpit monitor              # containers, images, volumes, virtualenvs, user units, ports
devpit do list              # actions on what the monitor showed
devpit do container.stop web          # shows what it would do
devpit do container.stop web --yes    # does it
devpit note add "try the new schema"  # a note on the repo you are in
devpit note                 # notes for this repo
```

Add `--json` to any command for machine readable output.

### Actions

Nothing is changed without `--yes`: without it, `devpit do` only shows what it
would do.

| Action | Does |
|---|---|
| `container.start`, `container.stop`, `container.restart` | as named |
| `container.remove` | delete a container; named volumes are kept |
| `port.kill` | SIGTERM whatever listens on a port |
| `venv.remove` | delete a virtualenv directory |
| `docker.prune` | remove stopped containers, dangling images and unused networks |

### Flags in `devpit repos`

A repo is flagged when it has commits not pushed for 3 days, uncommitted work
older than 7 days, 3 or more stashes, or no remote at all.

## Agents

```sh
devpit agent                # coding agents running, and whether each is busy
devpit agent usage          # Claude Code limits and tokens
```

`devpit agent` finds coding agents (Claude Code, Codex, Aider, Gemini and
others) by their process and says whether each one is working.

`devpit agent setup` adds hooks to Claude Code so that a session also says when
it needs you, has finished or has failed. The hooks are merged into
`~/.claude/settings.json`, which is copied aside first, and
`devpit agent setup --remove` takes them out. They print nothing and never fail.
The file to watch is the one `devpit agent path` names.

`devpit agent usage` shows the session and weekly limits as Claude Code reports
them (`claude -p /usage`, no model call) and counts tokens from its local
transcripts. Nothing is sent anywhere and no sign-in file is read.

## Configuration

Optional. `~/.config/devpit/config.json` (or `$DEVPIT_CONFIG`) only needs the
keys you want to change:

```json
{
  "roots": ["~/Coding/*", "~/Coding/*/*"],
  "extra_repos": ["~/.config"],
  "stale_unpushed_days": 3,
  "stale_dirty_days": 7,
  "stash_pile": 3,
  "own_instances": true,
  "model_store": "/path/to/a/roomy/drive",
  "llm_port": 9931,
  "llm_context": 32768
}
```

`roots` are globs searched for directories that contain `.git`. The default
covers `~/Coding` (two levels deep), `~/Projects`, `~/projects`, `~/src`,
`~/code` and `~/dev`. `llm_context` is how many tokens a chat can hold. Notes,
repo profiles and caches live in `~/.local/share/devpit`.

## Tests

```sh
python3 -m pytest
```

The tests build throwaway repos in a temporary folder and never touch yours. With
PySide6 installed they also run the window with no screen and press its buttons.
`qa/window/run.sh` opens the window on made up repos inside a hidden Hyprland, for
screenshots.

## Design

[docs/DESIGN.md](docs/DESIGN.md) holds the first design notes and the reasoning
behind the repo, disk and notes parts.

## Licence

MIT, see [LICENSE](LICENSE). The window in [window/](window/) is GPL-3.0, see
[window/LICENSE](window/LICENSE), because its widgets come from
[Ashura](https://github.com/Haise-727/ashura). The files in [ashura/](ashura/) are
GPL-3.0 too.
