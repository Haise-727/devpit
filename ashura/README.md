# The Ashura integration

[Ashura](https://github.com/Haise-727/ashura) used to have devpit built in:
repo workspaces (cockpits), the Cockpits tab and settings page, the list of
running agent sessions, and the local models in the Agents tab. Ashura no longer
ships any of it. These are the files as they last worked, kept so the
integration can be brought back. Paths are the same as in the Ashura repo.

Whole files that belonged only to this:

- `hypr/custom/cockpit.lua`: the workspaces 101 to 110
- `services/Cockpit.qml`, `services/AgentSessions.qml`
- `modules/ashura/bar/CockpitIndicator.qml`
- `modules/settings/CockpitConfig.qml`
- `scripts/ashura/cockpit-status`

The other files are shared with the rest of Ashura. Copy only the devpit parts
out of them, not the whole file.

`devpit open` and parking a repo need `cockpit.lua` to be loaded in Hyprland.

These files are GPL-3.0, like Ashura. See `LICENSE` in this folder.
