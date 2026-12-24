pragma Singleton

import qs
import qs.modules.common
import qs.modules.common.functions
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

/*
 * Ashura: the Claude Code sessions on this machine.
 *
 * devpit keeps one record per session (`devpit agent setup` adds the hooks);
 * this watches its file, says when a session needs you or has finished, and
 * takes you to its window. Without the hooks the file is not there and nothing
 * happens.
 */
Singleton {
    id: root

    // devpit says where; its data folder can be moved
    property string stateFile: ""
    Process {
        running: true
        command: Cockpit.devpit(["agent", "path"])
        stdout: StdioCollector { onStreamFinished: root.stateFile = text.trim() }
    }

    // [{ id, name, state, detail, cwd, at, pids }], the ones waiting on you first
    property var sessions: []
    readonly property int waiting: sessions.filter(s => s.state === "needs" || s.state === "failed").length
    property var seen: null          // id -> "state seq" at the last read; null before the first

    signal announce(var session)

    function load() {}

    function read(text) {
        let data;
        try { data = JSON.parse(text).sessions ?? {}; } catch (e) { return; }
        const rank = s => s.state === "needs" || s.state === "failed" ? 0 : s.state === "working" ? 1 : 2;
        const list = Object.keys(data).map(id => Object.assign({ id: id, name: root.nameOf(data[id].cwd) }, data[id]))
            .sort((a, b) => rank(a) - rank(b) || b.seq - a.seq);
        const before = root.seen;
        const after = {};
        for (const s of list) after[s.id] = `${s.state} ${s.seq}`;
        root.sessions = list;
        root.seen = after;
        if (before === null) return;
        for (const s of list) {
            if (before[s.id] === after[s.id]) continue;
            if (s.state !== "needs" && s.state !== "done" && s.state !== "failed") continue;
            if (!root.isFocused(s)) root.announce(s);
        }
    }

    function nameOf(cwd) {
        return String(cwd ?? "").replace(/\/+$/, "").split("/").pop() || "home";
    }

    // The window a session runs in: the nearest of its processes that owns one.
    // An editor or terminal may own several, so the title picks between them.
    function windowOf(session) {
        for (const pid of session.pids ?? []) {
            const mine = HyprlandData.windowList.filter(w => w.pid === pid);
            if (mine.length === 0) continue;
            return mine.find(w => w.title.includes(session.name)) ?? mine[0];
        }
        return null;
    }

    function isFocused(session) {
        const win = root.windowOf(session);
        return !!win && win.address === `0x${Hyprland.activeToplevel?.address}`;
    }

    function focus(session) {
        const win = root.windowOf(session);
        if (win) root.focusWindow(win);
    }
    function focusWindow(win) {
        // A cockpit's window may be parked: put its repo on stage first.
        const tag = (win.tags ?? []).find(t => t.startsWith("repo:"));
        const repo = tag ? tag.slice(5).replace(/\*$/, "") : "";
        if (repo && repo !== Cockpit.current) Cockpit.open(repo);
        later.address = win.address;
        later.interval = repo && repo !== Cockpit.current ? 450 : 1;
        later.restart();
    }

    Timer {
        id: later
        property string address
        onTriggered: Hyprland.dispatch(`hl.dsp.focus({window = "address:${later.address}"})`)
    }

    FileView {
        id: file
        path: root.stateFile
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: root.read(text())
        // Not there yet: look again until the first session creates it.
        onLoadFailed: retry.start()
    }
    Timer { id: retry; interval: 15000; onTriggered: file.reload() }

    // A closed terminal sends no SessionEnd: drop sessions whose process is gone.
    Timer {
        interval: 10000
        repeat: true
        running: root.sessions.length > 0
        onTriggered: Quickshell.execDetached(Cockpit.devpit(["agent", "prune"]))
    }

    // With the Island bar the news is shown there; other looks get a notification.
    onAnnounce: session => {
        if (Config.options.bar.style === "island") return;
        Quickshell.execDetached(["notify-send", "-a", "Claude Code", session.name, session.detail]);
    }
}
