pragma ComponentBehavior: Bound

import QtQuick
import Devpit

// What devpit knows, read through its commands. The pages read it from here and
// change things only by running a command, one at a time.
Item {
    id: root
    property string page: "repos"
    property bool focused: true

    property var rows: []
    property bool sessionCache: true
    property bool loaded: false
    property var server: ({})
    property var models: ({})
    property string speed: ""
    property var machine: null
    property var sizes: null       // {path: entry}, measured when the disk page asks
    property var checks: null
    property var agents: []        // running now
    property string seen: ""

    property string doing: ""      // what the running command is for
    property string said: ""       // the last thing worth saying
    property bool failed: false
    property string fetching: ""   // the model being downloaded
    property int percent: 0

    readonly property var open: rows.filter(r => r.state === "open" || r.state === "session")

    function matches(repo, key) {
        const changed = (repo.dirty ?? 0) + (repo.staged ?? 0) + (repo.untracked ?? 0);
        return key === "mine" ? !!repo.entry : key === "open" ? repo.state === "open" || repo.state === "session"
            : key === "changed" ? changed > 0 : key === "push" ? (repo.ahead ?? 0) > 0 : true;
    }
    function tell(text, problem) {
        said = String(text).split("\n").join(" ");
        failed = !!problem;
        forget.restart();
    }
    Timer { id: forget; interval: 12000; onTriggered: root.said = "" }

    function parse(text) {
        try { return JSON.parse(text); } catch (e) { return null; }
    }
    function sizeText(mb) {
        return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb ?? 0)} MB`;
    }
    function short(path) {
        const p = String(path ?? "");
        return p === Shell.home || p.startsWith(Shell.home + "/") ? "~" + p.slice(Shell.home.length) : p;
    }

    // A question: a devpit command that answers in JSON.
    component Ask: Process {
        id: ask
        property var words: []
        signal answer(var data)
        command: ["devpit"].concat(words)
        stdout: StdioCollector {
            onStreamFinished: {
                const d = root.parse(text);
                if (d && !d.error) ask.answer(d);
                else if (d?.error) root.tell(d.error, true);
            }
        }
    }

    Ask {
        id: overview
        words: ["overview", "--json"]
        onAnswer: d => {
            // unchanged answers are dropped, so the cards are not rebuilt under the mouse
            const mark = JSON.stringify(d.rows.map(r => [r.path, r.branch, r.dirty, r.staged, r.untracked, r.ahead,
                r.behind, r.state, r.windows, Math.round((r.ram_mb ?? 0) / 50), !!r.entry]));
            root.loaded = true;
            root.sessionCache = d.session_cache;
            if (mark === root.seen) return;
            root.seen = mark;
            root.rows = d.rows;
        }
    }
    Ask { id: serverAsk; words: ["server", "status", "--json"]; onAnswer: d => root.server = d }
    Ask { id: modelAsk; words: ["model", "list", "--json"]; onAnswer: d => root.models = d }
    Ask { id: speedAsk; words: ["speed", "--json"]; onAnswer: d => root.speed = d.speed }
    Ask { id: machineAsk; words: ["monitor", "--json"]; onAnswer: d => root.machine = d }
    Ask { id: agentAsk; words: ["agent", "list", "--json"]; onAnswer: d => root.agents = d.running }
    Ask { id: checkAsk; words: ["check", "--json"]; onAnswer: d => root.checks = d.checks }
    Ask {
        id: sizeAsk
        words: ["size", "--json"]
        onAnswer: d => {
            const by = {};
            for (const key in d.sizes) by[d.sizes[key].path] = d.sizes[key];
            root.sizes = by;
        }
    }
    readonly property bool measuring: sizeAsk.running
    function measure(again) {
        if (sizeAsk.running) return;
        sizeAsk.words = again ? ["size", "--rescan", "--json"] : ["size", "--json"];
        sizeAsk.running = true;
    }

    // What the page on screen needs, asked again every few seconds while the
    // window has the focus.
    function refresh() {
        overview.running = true;
        if (page === "models" || page === "settings") speedAsk.running = true;
        if (page === "models") { serverAsk.running = true; modelAsk.running = true; }
        if (page === "chats") { agentAsk.running = true; modelAsk.running = true; }
        if (page === "machine") machineAsk.running = true;
        if (page === "disk" && sizes === null) measure(false);
        if (page === "settings") { modelAsk.running = true; if (checks === null) checkAsk.running = true; }
    }
    onPageChanged: refresh()
    onFocusedChanged: if (focused) refresh()
    Component.onCompleted: refresh()
    Timer {
        interval: root.page === "machine" ? 10000 : 5000
        repeat: true
        running: root.focused
        onTriggered: root.refresh()
    }

    // ---------------- changing things
    property var queue: []
    function run(words, doing, then) {
        queue.push({ words: words, doing: doing, then: then });
        next();
    }
    function next() {
        if (actor.running || queue.length === 0) return;
        const job = queue.shift();
        actor.job = job;
        root.doing = job.doing ?? "";
        actor.command = ["devpit"].concat(job.words);
        actor.running = true;
    }
    Process {
        id: actor
        property var job: null
        stdout: StdioCollector { id: actorOut }
        onExited: code => {
            const d = root.parse(actorOut.text);
            if (d?.error) root.tell(d.error, true);
            else if (!d && code !== 0) root.tell(`devpit ${actor.job.words.join(" ")} did not work`, true);
            else if (actor.job.then) actor.job.then(d);
            root.doing = "";
            root.refresh();
            Qt.callLater(root.next);
        }
    }

    // A download takes long, so it runs beside everything else and reports how far it is.
    function fetch(repo) {
        if (fetcher.running) return tell(Translation.tr("Wait for the download under way to finish"), true);
        fetching = repo;
        percent = 0;
        lines.rest = "";
        fetcher.command = ["devpit", "model", "add", repo, "--progress", "--json"];
        fetcher.running = true;
    }
    Process {
        id: fetcher
        stdout: SplitParser {
            id: lines
            property string rest
            onRead: line => {
                const step = line.match(/^progress (\d+) /);
                if (step) root.percent = Number(step[1]);
                else rest += line + "\n";
            }
        }
        onExited: code => {
            const d = root.parse(lines.rest);
            if (d?.error || code !== 0) root.tell(d?.error ?? Translation.tr("The download did not work"), true);
            else root.tell(Translation.tr("%1 is ready").arg(root.fetching), false);
            root.fetching = "";
            modelAsk.running = true;
        }
    }
}
