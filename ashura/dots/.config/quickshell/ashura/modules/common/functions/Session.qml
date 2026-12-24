pragma Singleton
import Quickshell
import qs.services
import qs.modules.common

Singleton {
    id: root

    // Open repos are written to devpit's deep cache first, so they can be brought
    // back after the next login; then every window is asked to quit, then `then`
    // runs. One script, so the order holds.
    function closeAllWindows(then) {
        const pids = HyprlandData.windowList.map(w => String(w.pid));
        Quickshell.execDetached(["bash", "-c",
            '[ -x "$HOME/.local/bin/devpit" ] && timeout 15 "$HOME/.local/bin/devpit" save >/dev/null 2>&1\n'
            + 'for pid in "$@"; do kill "$pid"; done\n' + then, "session"].concat(pids));
    }

    function changePassword() {
        Quickshell.execDetached(["bash", "-c", `${Config.options.apps.changePassword}`]);
    }

    function lock() {
        Quickshell.execDetached(["loginctl", "lock-session"]);
    }

    function suspend() {
        Quickshell.execDetached(["bash", "-c", "systemctl suspend || loginctl suspend"]);
    }

    function logout() {
        closeAllWindows("pkill -i Hyprland");
    }

    // The one set in Settings. If that is not installed, the first usual one that is,
    // so the button never does nothing.
    function launchTaskManager() {
        Quickshell.execDetached([`${Quickshell.env("HOME")}/.config/hypr/hyprland/scripts/launch_first_available.sh`,
            Config.options.apps.taskManager, "gnome-system-monitor",
            "plasma-systemmonitor --page-name Processes", "command -v btop && kitty -1 btop"]);
    }

    function hibernate() {
        Quickshell.execDetached(["bash", "-c", `systemctl hibernate || loginctl hibernate`]);
    }

    function poweroff() {
        closeAllWindows("systemctl poweroff || loginctl poweroff");
    }

    function reboot() {
        closeAllWindows("reboot || loginctl reboot");
    }

    function rebootToFirmware() {
        closeAllWindows("systemctl reboot --firmware-setup || loginctl reboot --firmware-setup");
    }
}
