pragma Singleton
pragma ComponentBehavior: Bound

import qs
import qs.services
import qs.modules.common
import qs.modules.common.functions
import QtQuick
import Quickshell
import Quickshell.Io

/*
 * Ashura: the coding agents on this machine.
 *
 * assets/ashura/agents.json says how each one is started; your own
 * ~/.config/ashura/agents.json adds more or changes them. Only the installed
 * ones show. Agents start with their normal permission prompts.
 */
Singleton {
    id: root

    readonly property string userPath: `${Directories.shellConfig}/agents.json`
    property var shipped: ({})
    property var user: ({})

    readonly property var list: {
        const out = {};
        for (const source of [root.shipped, root.user])
            for (const id in source) out[id] = Object.assign({}, out[id], source[id]);
        return Object.keys(out).map(id => Object.assign({ id: id, label: id, command: id, open: [] }, out[id]));
    }
    readonly property var installed: root.list.filter(a => SearchIndex.programs[a.command] === true)

    FileView {
        path: Quickshell.shellPath("assets/ashura/agents.json")
        onLoaded: root.shipped = SearchIndex.parse(text(), {})
    }
    FileView {
        path: root.userPath
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: root.user = SearchIndex.parse(text(), {})
    }

    // In a cockpit an agent starts in that repo, otherwise in your home folder.
    function folder() {
        const repo = Cockpit.visible ? Cockpit.cockpits.find(c => c.id === Cockpit.current) : null;
        return repo?.path ?? Quickshell.env("HOME");
    }

    function start(agent, args) {
        Quickshell.execDetached({
            command: Config.options.apps.terminal.split(" ").concat(["-e", agent.command], args),
            workingDirectory: root.folder()
        });
    }
    function open(agent) { root.start(agent, agent.open ?? []); }
    function resume(agent) { root.start(agent, agent.resume); }
    function ask(agent, prompt) {
        // A prompt must never read as an option.
        const text = prompt.startsWith("-") ? ` ${prompt}` : prompt;
        root.start(agent, agent.ask.map(a => a === "{prompt}" ? text : a));
    }

    // "claude fix the bar", "gemini why is this slow", "ask ..." (the first one)
    function question(query) {
        const m = /^(\S+)\s+(.+)$/.exec(query.trim());
        if (!m) return null;
        const word = m[1].toLowerCase();
        const agent = root.installed.find(a => a.ask && (word === "ask" || word === a.id || word === a.command));
        return agent ? { agent: agent, prompt: m[2] } : null;
    }

    // Search opened on packages with "coding agent" already typed.
    function getMore() {
        GlobalStates.overviewOpen = false;
        Quickshell.execDetached(["qs", "-p", Quickshell.shellPath(""), "ipc", "call", "search", "type", "install ai coding"]);
    }

    function edit() {
        SearchIndex.sh(`f=${"'" + StringUtils.shellSingleQuoteEscape(root.userPath) + "'"}; [ -e "$f" ] || printf '%s\\n' ` +
            `'{' '  "mine": { "label": "My agent", "command": "my-agent", "open": [], "ask": ["{prompt}"] }' '}' > "$f"; ` +
            `code "$f" || xdg-open "$f"`);
    }

    // Agents without hooks are found by their process, while someone is looking.
    property bool watching: false
    property var others: []  // [{ id, name, state, detail, cwd, pids }]
    Process {
        id: ps
        command: Cockpit.devpit(["agent", "list", "--json"])
            // devpit only starts the local agent; the process to find is that agent's
            .concat(root.installed.filter(a => a.id !== "claude" && a.command !== "devpit").map(a => a.command))
        stdout: StdioCollector {
            onStreamFinished: {
                let found = [];
                try { found = JSON.parse(text).running; } catch (e) { return; }
                root.others = found.map(s => ({
                    id: `pid-${s.pid}`, state: "running", at: 0, cwd: s.cwd, pids: s.pids,
                    name: AgentSessions.nameOf(s.cwd),
                    detail: root.list.find(a => a.command === s.command)?.label ?? s.command
                }));
            }
        }
    }
    Timer {
        interval: 3000
        repeat: true
        triggeredOnStart: true
        running: root.watching && root.installed.length > 1
        onTriggered: if (!ps.running) ps.running = true
    }
}
