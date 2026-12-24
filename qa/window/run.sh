#!/usr/bin/env bash
# The window on made-up repos, in a compositor of its own on a hidden workspace,
# so it can be screenshotted and clicked without touching the desktop. Needs a
# running Hyprland session, grim and wlrctl.
#
#   run.sh start              make the demo and open the window
#   run.sh page NAME          switch page
#   run.sh shot FILE          screenshot
#   run.sh click X Y          click there
#   run.sh hold X Y SECONDS   hold the button down there
#   run.sh size WIDTH HEIGHT  float the window at this size
#   run.sh type TEXT          type
#   run.sh key NAME           press a key, such as Escape
#   run.sh calls              the devpit commands the window has run
#   run.sh log                what the window printed
#   run.sh stop
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
work=${DEVPIT_QA_DIR:-${XDG_RUNTIME_DIR:?}/devpit-qa}
home=$work/devpit-qa-home
unit=devpit-qa-window

inside() { env -u HYPRLAND_INSTANCE_SIGNATURE -u DISPLAY WAYLAND_DISPLAY="$(cat "$work/socket")" "$@"; }
sockets() { find "$XDG_RUNTIME_DIR" -maxdepth 1 -name 'wayland-*' ! -name '*.lock' -printf '%f\n' | sort; }
window() { echo /usr/bin/python3 "$repo/window/devpit-window" "$@"; }
compositor() { # the nested compositor, found by the config only it was started with
  for dir in /proc/[0-9]*; do
    if tr '\0' ' ' 2>/dev/null < "$dir/cmdline" | grep -q "^Hyprland -c $work/bare.lua"; then echo "${dir#/proc/}"; fi
  done
}

# hyprctl for the nested compositor only: it must never fall back to the real one
nested() {
  local pid sig
  pid=$(compositor | head -1)
  [ -n "$pid" ] || { echo "the test compositor is not running" >&2; return 1; }
  for lock in "$XDG_RUNTIME_DIR"/hypr/*/hyprland.lock; do
    [ "$(head -1 "$lock")" = "$pid" ] && sig=$(basename "$(dirname "$lock")")
  done
  [ -n "${sig:-}" ] || { echo "no instance for the test compositor" >&2; return 1; }
  HYPRLAND_INSTANCE_SIGNATURE=$sig hyprctl "$@"
}

start() {
  mkdir -p "$work"
  "$0" stop >/dev/null 2>&1 || true
  /usr/bin/python3 "$here/demo.py" "$home"
  cat > "$work/bare.lua" <<'LUA'
hl.config({ xwayland = { enabled = false }, animations = { enabled = false }, misc = { disable_hyprland_logo = true } })
hl.monitor({ output = "", mode = "preferred", position = "auto", scale = 1 })
LUA
  cat > "$work/compositor.sh" <<SH
#!/usr/bin/env bash
exec env -u HYPRLAND_INSTANCE_SIGNATURE HOME=$home dbus-run-session Hyprland -c $work/bare.lua > $work/compositor.log 2>&1
SH
  chmod +x "$work/compositor.sh"
  sockets > "$work/before"
  hyprctl eval 'hl.window_rule({ name = "devpit-qa", match = { class = "aquamarine" }, render_unfocused = true, fullscreen = true })' >/dev/null
  hyprctl eval "hl.exec_cmd(\"$work/compositor.sh\", { workspace = \"9 silent\" })" >/dev/null
  for _ in $(seq 40); do
    sleep 0.25
    new=$(comm -13 "$work/before" <(sockets) | head -1)
    [ -n "$new" ] && break
  done
  [ -n "${new:-}" ] || { echo "the compositor did not start, see $work/compositor.log" >&2; exit 1; }
  echo "$new" > "$work/socket"
  sleep 1
  systemd-run --user --quiet --collect --unit="$unit" \
    -p "StandardOutput=file:$work/window.log" -p "StandardError=file:$work/window.log" \
    -E HOME="$home" -E WAYLAND_DISPLAY="$new" -E DISPLAY= -E DEVPIT_CLI="$here/fake-devpit" \
    -E DEVPIT_WINDOW_NAME=devpit-qa dbus-run-session $(window)
  sleep 3
}

case ${1:-} in
  start) start ;;
  page) inside env HOME="$home" DEVPIT_WINDOW_NAME=devpit-qa $(window "$2"); sleep 1.5 ;;
  shot) inside grim "$2" ;;
  click) inside wlrctl pointer move -5000 -5000; inside wlrctl pointer move "$2" "$3"; sleep 0.2
         inside wlrctl pointer click left; sleep 0.8 ;;
  hold) inside wlrctl pointer move -5000 -5000; inside wlrctl pointer move "$2" "$3"; sleep 0.2
        hold() { nested dispatch "hl.dsp.send_key_state({mods=\"\", key=\"mouse:272\", state=\"$1\", window=\"activewindow\"})"; }
        hold down; sleep "$4"; hold up; sleep 0.8 ;;
  size) nested dispatch 'hl.dsp.window.float({action="enable"})' >/dev/null
        nested dispatch "hl.dsp.window.resize({x=$2,y=$3})" >/dev/null
        nested dispatch 'hl.dsp.window.center()' >/dev/null; sleep 1 ;;
  type) inside wtype "$2"; sleep 0.8 ;;
  key) inside wtype -k "$2"; sleep 0.8 ;;
  calls) cat "$home/calls.log" ;;
  log) cat "$work/window.log" ;;
  stop)
    systemctl --user stop "$unit" 2>/dev/null || true
    for pid in $(compositor); do kill "$pid"; done
    ;;
  *) sed -n '2,17p' "$0" >&2; exit 2 ;;
esac
