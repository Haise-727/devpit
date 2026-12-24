# Setting up devpit on your machine

devpit is one program with several parts. Only the first part is required. Add the
others when you want them.

| Part | What it does |
|---|---|
| Basics | finds your git repos, shows their state, disk use and notes |
| Window | a desktop app for the same things |
| Repo mode | each repo gets its own editor, terminal and browser |
| Local models | runs AI models on your machine for any app |
| Coding agent | chats that can read and change a repo |

It has been tested on Arch Linux with Hyprland and an RTX 4060 laptop. Other
setups should work as written here, but nobody has run them yet. Please report
what breaks.

## 1. Basics

You need Linux, Python 3.11 or newer, and git. Ubuntu 24.04, Debian 12, Fedora 38
and current Arch are new enough.

```sh
git clone https://github.com/Haise-727/devpit
mkdir -p ~/.local/bin
ln -s "$PWD/devpit/bin/devpit" ~/.local/bin/devpit
devpit
```

If your shell cannot find `devpit`, add `~/.local/bin` to your `PATH` and open a
new terminal.

The first run opens the Setup screen. It asks where your repos are and shows what
else your machine already has.

## 2. The window

```sh
devpit/window/install.sh    # asks for your password to install PySide6
devpit window
```

The script installs PySide6 with your package manager, links `devpit-window` into
`~/.local/bin` and adds devpit to your apps menu. If your system has no PySide6
package, it puts one in `~/.local/share/devpit-window/venv`.

| System | Packages it installs |
|---|---|
| Arch | `pyside6 qt6-svg` |
| Debian, Ubuntu | the `python3-pyside6` modules where they exist, otherwise the venv |
| Fedora, openSUSE | `python3-pyside6` |

The window has six pages: Repos, Models, Chats, Machine, Disk and Settings. The
Doctor list on the Settings page shows what is missing on your machine. It has
been tried on Arch with Hyprland only.

`devpit/window/install.sh --remove` takes it off again. It runs from the folder
you cloned, so it does not work from a `pipx` install.

## 3. Repo mode

You need a systemd user session, and the apps it opens: VS Code (the `code`
command), Firefox and kitty.

```sh
devpit open ~/code/myapp     # first time: adds the repo and opens it
devpit close myapp
devpit close myapp --deep    # remember what was open, then close
devpit close myapp --forget  # take it out of repo mode, your code stays
```

Snap and Flatpak versions of Firefox or VS Code have not been tested. They may
not be able to read the folders devpit makes for them.

### With and without Hyprland

| | Hyprland | GNOME, KDE and others |
|---|---|---|
| Open and close a repo | yes | yes |
| Close waits for a window with unsaved work | yes | no |
| Close stops if a terminal is running something | yes | yes |
| Deep cache | restores each window | restores the editor, browser and terminal folders |
| Session cache (pause in RAM) | yes | no |

Outside Hyprland devpit cannot tell which program owns a window. So save your
work before you close a repo there.

Windows open on your current workspace. To give each repo its own set of
workspaces you also need the Hyprland files kept in [../ashura/](../ashura/),
loaded into the [Ashura](https://github.com/Haise-727/ashura) shell.

## 4. Local models

You need llama.cpp, built for your graphics card. devpit only needs
`llama-server` to be on your `PATH`.

On Arch:

```sh
sudo pacman -S llama-cpp ggml-cuda     # NVIDIA
sudo pacman -S llama-cpp ggml-vulkan   # AMD or Intel
```

On other systems use your distribution's package if it has one. Otherwise take a
Linux build from the [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases)
or [build it yourself](https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md).

Models are large. Before you download one, point devpit at a drive with room, in
`~/.config/devpit/config.json`:

```json
{ "model_store": "/path/to/a/big/drive" }
```

Then add a model from Hugging Face:

```sh
devpit model add unsloth/Qwen3.5-9B-GGUF
devpit model list
```

devpit picks the largest version that suits your machine. Roughly:

| Graphics memory | RAM | Largest file it picks |
|---|---|---|
| 8 GB | 16 GB | 14 GB |
| 8 GB | 32 GB | 21 GB |
| 12 GB | 32 GB | 24 GB |
| 24 GB | 64 GB | 49 GB |

`devpit speed fast`, `balanced` or `best` sets how long models think before they
answer.

Any app that speaks the OpenAI API can use `http://127.0.0.1:9931/v1`. The server
starts when devpit's agent needs it. Run `devpit server enable` to start it every
time you log in, so other apps can rely on it.

## 5. Coding agent

The agent is [OpenCode](https://opencode.ai/docs/), version 2. devpit is tested
with 2.6.

```sh
sudo pacman -S opencode                               # Arch
curl -fsSL https://opencode.ai/v2/install | bash      # others
```

Then, inside a repo:

```sh
devpit agent start
```

devpit adds its own entry to `~/.config/opencode/opencode.json` and keeps your old
file as `opencode.json.before-devpit`.

A small model on your own machine is good for small, clear jobs: one function, one
script, one bug. It will lose track of a large task.

## Removing devpit

```sh
devpit server disable
devpit agent setup --remove      # only if you ran agent setup
devpit/window/install.sh --remove
```

Then delete `~/.local/bin/devpit`, the folder you cloned, `~/.config/devpit`,
`~/.local/share/applications/devpit.desktop`, your model store and
`~/.local/share/devpit`. That last folder holds each repo's browser profile,
including its logins. To undo the OpenCode change, copy
`opencode.json.before-devpit` back over `opencode.json`.
