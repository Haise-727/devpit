pragma Singleton
pragma ComponentBehavior: Bound

import qs
import qs.services
import qs.modules.common
import qs.modules.common.functions
import "search/rank.js" as Rank
import "search/apps.js" as Apps
import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland
import Quickshell.Bluetooth
import Quickshell.Services.UPower

/*
 * Ashura: everything search and the menu can reach, and how to run it.
 *
 * The menu is data (assets/ashura/menu.json, with ~/.config/ashura/menu.json
 * laid over it); the dotted id is the tree. Apps, settings sections, cockpits,
 * playlists, your action scripts and open windows are added here. Search ranks
 * the same entries (services/search/rank.js).
 */
Singleton {
    id: root

    readonly property string userMenuPath: `${Directories.shellConfig}/menu.json`

    // ------------------------------------------------------------- data
    property var shipped: ({})
    property var user: ({})
    property var appData: ({ hidden: [], words: {} })
    readonly property var menu: {
        const out = {};
        for (const source of [root.shipped, root.user])
            for (const id in source) out[id] = Object.assign({}, out[id], source[id]);
        return out;
    }

    function parse(text, fallback) {
        try { return JSON.parse(text); } catch (e) { console.warn("[SearchIndex] not valid JSON:", e); return fallback; }
    }

    FileView {
        path: Quickshell.shellPath("assets/ashura/menu.json")
        onLoaded: root.shipped = root.parse(text(), {})
    }
    FileView {
        path: Quickshell.shellPath("assets/ashura/app-words.json")
        onLoaded: root.appData = root.parse(text(), { hidden: [], words: {} })
    }
    FileView {
        id: userFile
        path: root.userMenuPath
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: root.user = root.parse(text(), {})
    }

    // What you hid from search, and which of the hidden-by-default you brought back.
    FileView {
        path: `${FileUtils.trimFileProtocol(Directories.state)}/user/search.json`
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onAdapterUpdated: writeAdapter()
        onLoadFailed: error => { if (error === FileViewError.FileNotFound) writeAdapter(); }
        JsonAdapter {
            id: own
            property var hidden: []
            property var shown: []
        }
    }
    readonly property var hiddenIds: root.appData.hidden.filter(id => own.shown.indexOf(id) < 0)
        .map(id => `app:${id}`).concat(own.hidden)

    function hide(id) {
        own.hidden = own.hidden.filter(x => x !== id).concat([id]);
        if (id.startsWith("app:")) own.shown = own.shown.filter(x => `app:${x}` !== id);
    }
    function unhide(id) {
        own.hidden = own.hidden.filter(x => x !== id);
        if (id.startsWith("app:") && root.appData.hidden.indexOf(id.slice(4)) >= 0)
            own.shown = own.shown.filter(x => x !== id.slice(4)).concat([id.slice(4)]);
    }
    // For Settings: [{ id, label }] of what is hidden and installed.
    readonly property var hiddenList: root.hiddenIds.map(id => {
        const e = root.all.find(x => x.id === id);
        return e ? { id: id, label: e.label } : null;
    }).filter(x => x !== null)

    // ------------------------------------------------------------- entries
    // The default apps come first among equals, so "terminal" is your terminal.
    readonly property var defaultCommands: [Config.options.apps.terminal.split(" ")[0], "firefox", "code", "luciole"]

    function appEntries() {
        return AppSearch.list.map(app => {
            const command = (app.command?.[0] ?? "").split("/").pop();
            return {
                id: `app:${app.id}`, label: app.name, group: "Apps", icon: app.icon, system: true,
                words: Apps.wordsFor(app.id, root.appData.words).concat(root.user[`app:${app.id}`]?.words ?? [], app.genericName ? [app.genericName] : [], app.keywords ?? []),
                boost: root.defaultCommands.indexOf(command) >= 0 || root.defaultCommands.indexOf(app.id) >= 0 ? 80 : 0,
                verb: Translation.tr("Open"), app: app
            };
        });
    }

    function menuEntries() {
        const out = [];
        for (const id in root.menu) {
            if (id.startsWith("app:")) continue; // your own words for an app
            const item = root.menu[id];
            // an entry for a tool you do not have stays out of the way
            if (item.needs && !root.programs[item.needs]) continue;
            const top = root.menu[id.split(".")[0]];
            out.push({
                id: id, label: Translation.tr(item.label ?? id), words: item.words ?? [], icon: item.icon ?? "chevron_right",
                group: id.indexOf(".") < 0 ? Translation.tr("Menu") : Translation.tr(top?.label ?? "Menu"),
                action: item.action ?? `menu:${id}`, state: item.state ?? "", hold: item.hold ?? false,
                keep: item.keep ?? item.action === undefined, bind: item.bind ?? "",
                boost: item.boost ?? (item.action ? 10 : 0), folder: item.action === undefined,
                verb: item.action ? Translation.tr("Run") : Translation.tr("Open")
            });
        }
        return out;
    }

    function scriptEntries() {
        return LauncherSearch.userActionScripts.map(s => ({
            id: `script.${s.action}`, label: s.action.replace(/[-_]+/g, " "), words: [s.action], icon: "code",
            group: Translation.tr("Scripts"), run: () => s.execute(""), verb: Translation.tr("Run"), boost: 10
        }));
    }

    function cockpitEntries() {
        return Cockpit.cockpits.filter(c => c.exists).map(c => ({
            id: `cockpits.${c.id}`, label: c.name, words: ["cockpit", `open ${c.name}`, c.git?.branch ?? ""], icon: "folder_open",
            group: Translation.tr("Cockpits"), run: () => Cockpit.open(c.id), verb: Translation.tr("Open")
        }));
    }

    // Lists marked "search": true have their rows found from the top too.
    function providedEntries() {
        const out = [];
        for (const path of SystemMenus.providers) {
            const entry = root.menu[path];
            if (!entry.search) continue;
            for (const row of SystemMenus.provided[path] ?? []) {
                if (!row.run || row.hold) continue;
                out.push({
                    id: `row:${path}:${row.id}`, label: row.label, words: row.words ?? [], icon: row.icon ?? "chevron_right",
                    group: Translation.tr(entry.label ?? path), run: () => Quickshell.execDetached(row.run),
                    verb: row.verb ?? Translation.tr("Run")
                });
            }
        }
        return out;
    }

    function playlistEntries() {
        return (WallPlaylists.playlists ?? []).map(p => ({
            id: `style.playlist-${p.id}`, label: Translation.tr("Play %1").arg(p.name), words: ["playlist", p.name], icon: "playlist_play",
            group: Translation.tr("Style"), action: `playlist:${p.name}`, verb: Translation.tr("Play"), boost: 10
        }));
    }

    // Pages and sections of the Settings window, read from its own sources so a
    // new option group is findable without listing it anywhere.
    property var pages: []       // [{ name, icon, component }]
    property var sections: ({})  // component -> [titles]
    FileView {
        path: Quickshell.shellPath("settings.qml")
        onLoaded: {
            const re = /name: Translation\.tr\("([^"]+)"\), icon: "([^"]+)"[^\n]*\n(?:[^\n]*\n)?\s*component: "([^"]+)"/g;
            const found = [];
            let m;
            while ((m = re.exec(text())) !== null) found.push({ name: m[1], icon: m[2], component: m[3] });
            root.pages = found;
        }
    }
    Instantiator {
        model: root.pages
        delegate: FileView {
            required property var modelData
            path: Quickshell.shellPath(modelData.component)
            onLoaded: {
                const re = /ContentSection \{[^{}]*?title: Translation\.tr\("([^"]+)"\)/g;
                const found = [];
                let m;
                while ((m = re.exec(text())) !== null) found.push(m[1]);
                const next = Object.assign({}, root.sections);
                next[modelData.component] = found;
                root.sections = next;
            }
        }
    }
    function settingsEntries() {
        const out = [];
        root.pages.forEach((page, index) => {
            const name = Translation.tr(page.name);
            out.push({
                id: `settings.${index}`, label: Translation.tr("%1 settings").arg(name), words: [name], icon: page.icon,
                group: Translation.tr("Settings"), action: `settings:${index}|`, verb: Translation.tr("Open"), boost: 5
            });
            (root.sections[page.component] ?? []).forEach((title, i) => out.push({
                id: `settings.${index}.${i}`, label: Translation.tr(title), words: [`${title} settings`], icon: page.icon,
                group: Translation.tr("Settings · %1").arg(name), action: `settings:${index}|${title}`, verb: Translation.tr("Open")
            }));
        });
        return out;
    }

    function windowEntries() {
        return HyprlandData.windowList.filter(w => w.title && w.workspace?.id > 0).map(w => ({
            id: `window.${w.address}`, label: w.title, words: [w.class], icon: AppSearch.guessIcon(w.class), system: true,
            group: Translation.tr("Window · workspace %1").arg(w.workspace.id > 100 ? w.workspace.id - 100 : w.workspace.id),
            action: `window:${w.address}`, verb: Translation.tr("Go to"), boost: -60
        }));
    }

    // Everything but windows (those change too often to keep ready).
    readonly property var all: [].concat(root.menuEntries(), root.appEntries(), root.scriptEntries(),
        root.cockpitEntries(), root.providedEntries(), root.playlistEntries(), root.settingsEntries()).map(e => Rank.prepare(e))
    readonly property var visible: root.all.filter(e => root.hiddenIds.indexOf(e.id) < 0)

    function usage(e) {
        return Math.min(99, AppLaunches.score(e.app ? e.app.id : `act:${e.id}`) * 12);
    }

    function search(query, limit) {
        const live = query.trim().length >= 3 ? root.windowEntries().concat(SystemMenus.globalRows()).map(e => Rank.prepare(e)) : [];
        return Rank.rank(query, root.visible.concat(live), root.usage, limit);
    }

    // The menu below `path` ("root" is the top): its children, or a ranking of
    // everything under it when something is typed.
    function browse(path, query) {
        const made = SystemMenus.rows(path, query);
        if (made !== null) {
            const extra = root.visible.filter(e => e.id.startsWith(`${path}.`) && e.id.split(".").length === path.split(".").length + 1);
            const rows = made.concat(extra).map(e => Rank.prepare(e));
            if (SystemMenus.takesQuery(path) || query.trim() === "") return rows;
            return Rank.rank(query, rows, null, 30);
        }
        const under = e => path === "root" || (path === "apps" ? e.id.startsWith("app:") : e.id.startsWith(`${path}.`));
        if (query.trim() !== "") return Rank.rank(query, root.visible.filter(under), root.usage, 12);
        if (path === "apps")
            return root.visible.filter(under).sort((a, b) => root.usage(b) - root.usage(a) || a.label.localeCompare(b.label));
        const depth = path === "root" ? 1 : path.split(".").length + 1;
        const children = root.visible.filter(e => !e.id.startsWith("app:") && e.id.split(".").length === depth
            && (path === "root" || e.id.startsWith(`${path}.`)));
        return path === "root" ? children.filter(e => e.folder) : children;
    }

    function title(path) {
        if (path === "root") return Translation.tr("Menu");
        if (path.startsWith("package:")) return path.slice(8);
        if (path.startsWith("wifipass:")) return Translation.tr("Password");
        if (path.startsWith("file:")) return path.slice(path.lastIndexOf("/") + 1);
        const parts = path.split(".");
        return parts.map((_, i) => Translation.tr(root.menu[parts.slice(0, i + 1).join(".")]?.label ?? parts[i])).join(" › ");
    }
    function parentOf(path) {
        const i = path.lastIndexOf(".");
        return path === "root" ? "" : i < 0 ? "root" : path.slice(0, i);
    }

    // The keys bound to an entry, from the live binds, so it follows your edits.
    function keysFor(description) {
        if (!description) return "";
        const found = HyprlandKeybinds.keybinds.filter(b => b.description === description && !(b.modmask & 8));
        const b = found.find(x => x.modmask & 64) ?? found[0];
        if (!b) return "";
        const names = { slash: "/", return: "Enter", escape: "Esc", backspace: "Backspace", period: ".", comma: ",", space: "Space" };
        const parts = [];
        if (b.modmask & 64) parts.push("Super");
        if (b.modmask & 4) parts.push("Ctrl");
        if (b.modmask & 1) parts.push("Shift");
        parts.push(names[b.key.toLowerCase()] ?? b.key);
        return parts.join("+");
    }

    // ------------------------------------------------------------- state
    // true or false for a switch, null for everything else.
    function state(name) {
        if (!name) return null;
        const [kind, value] = name.split(":");
        switch (kind) {
        case "light": return !Appearance.m3colors.darkmode;
        case "dark": return Appearance.m3colors.darkmode;
        case "bar": return value ? Config.options.bar.style === value : GlobalStates.barOpen;
        case "barBottom": return Config.options.bar.bottom;
        case "nightlight": return Hyprsunset.temperatureActive;
        case "awake": return Idle.inhibit;
        case "dnd": return Notifications.silent;
        case "barAutoHide": return Config.options.bar.autoHide.enable;
        case "glass": return Config.options.bar.glass;
        case "transparency": return Config.options.appearance.transparency.enable;
        case "visualizer": return AshuraSettings.edgeVisualizer;
        case "lyrics": return Lyrics.desktopEnabled;
        case "wave": return AshuraSettings.waveBorder;
        case "wallMusic": return Config.options.background.music.enabled;
        case "clock": return AshuraSettings.clockEnabled;
        case "osk": return GlobalStates.oskOpen;
        case "wifi": return Network.wifiEnabled;
        case "bluetooth": return Bluetooth.defaultAdapter?.enabled ?? false;
        case "muted": return Audio.sink?.audio.muted ?? false;
        case "micMuted": return Audio.source?.audio.muted ?? false;
        case "power": return PowerProfiles.profile === ({ performance: PowerProfile.Performance,
            balanced: PowerProfile.Balanced, saver: PowerProfile.PowerSaver })[value];
        }
        return null;
    }

    // ------------------------------------------------------------- running
    function sh(command) { Quickshell.execDetached(["bash", "-c", command]); }
    function global(name) { Hyprland.dispatch(`hl.dsp.global("quickshell:${name}")`); }
    function ipc(call) { Quickshell.execDetached(["qs", "-p", Quickshell.shellPath(""), "ipc", "call"].concat(call)); }
    function inTerminal(command) {
        const terminal = Config.options.apps.terminal;
        root.sh(`${terminal} -e bash -c ${"'" + StringUtils.shellSingleQuoteEscape(`${command}; echo; read -rp 'Press Enter to close'`) + "'"}`);
    }
    function scriptPath(name) { return `'${StringUtils.shellSingleQuoteEscape(Quickshell.shellPath("scripts/" + name))}'`; }
    function openSettings(page, section) {
        Quickshell.execDetached(["env", `ASHURA_SETTINGS_PAGE=${page}`, `ASHURA_SETTINGS_SECTION=${section}`,
            "qs", "-p", Quickshell.shellPath("settings.qml")]);
    }

    // A web address opens in your browser, and you are taken to it.
    property string browserClass: ""
    Process {
        running: true
        command: ["xdg-settings", "get", "default-web-browser"]
        stdout: StdioCollector { onStreamFinished: root.browserClass = text.trim().replace(/\.desktop$/, "").split(".").pop().toLowerCase() }
    }
    function openUrl(url) {
        Quickshell.execDetached(["xdg-open", url]);
        browserFocus.tries = 0;
        browserFocus.restart();
    }
    Timer {
        id: browserFocus
        property int tries: 0
        interval: 500
        onTriggered: {
            const mine = HyprlandData.windowList.filter(w => root.browserClass && w.class.toLowerCase().includes(root.browserClass));
            // a browser opens the tab in the window you used last
            mine.sort((a, b) => a.focusHistoryID - b.focusHistoryID);
            if (mine.length > 0) AgentSessions.focusWindow(mine[0]);
            else if (++browserFocus.tries < 8) browserFocus.restart(); // still starting
        }
    }

    function restart(what) {
        const done = Translation.tr("Restarted");
        const failed = Translation.tr("Could not restart it");
        if (what === "audio") SystemMenus.say("systemctl --user restart wireplumber pipewire pipewire-pulse", [], done, failed);
        else if (what === "wifi") SystemMenus.say("nmcli radio wifi off && sleep 1 && nmcli radio wifi on", [], done, failed);
        else if (what === "bluetooth") SystemMenus.say("bluetoothctl power off && sleep 1 && bluetoothctl power on", [], done, failed);
        else if (what === "shell") Quickshell.reload(true);
    }

    // Edit a file of yours in VS Code if you have it, else whatever opens it.
    function editFile(path) {
        const file = "'" + StringUtils.shellSingleQuoteEscape(`${Quickshell.env("HOME")}/${path}`) + "'";
        root.sh(`if command -v code >/dev/null; then code ${file}; else xdg-open ${file}; fi`);
    }

    function fn(name, arg) {
        switch (name) {
        case "light": case "dark":
            Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--mode", name, "--noswitch"]); break;
        case "restart": root.restart(arg); break;
        case "pickShare": SystemMenus.pickFile(true); break;
        case "pickConvert": SystemMenus.pickFile(false); break;
        case "shareClipboard": if (SystemMenus.canShare) SystemMenus.share(["clipboard"]); else SystemMenus.installShare(); break;
        case "shareReceive": if (SystemMenus.canShare) SystemMenus.share([]); else SystemMenus.installShare(); break;
        case "speedtest": root.inTerminal(`${root.scriptPath("ashura/speedtest")} ${arg}`); break;
        case "editFile": root.editFile(arg); break;
        case "editAgents": Agents.edit(); break;
        case "addCockpit": Cockpit.openPicker(); break;
        case "closeCockpit": if (Cockpit.current) Cockpit.close(Cockpit.current); break;
        case "accent": Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--noswitch", "--color"]); break;
        case "barStyle": Config.options.bar.style = arg; break;
        case "barBottom": Config.options.bar.bottom = !Config.options.bar.bottom; break;
        case "nightlight": Hyprsunset.toggleTemperature(); break;
        case "awake": Idle.toggleInhibit(); break;
        case "dnd": Notifications.silent = !Notifications.silent; break;
        case "bar": GlobalStates.barOpen = !GlobalStates.barOpen; break;
        case "barAutoHide": Config.options.bar.autoHide.enable = !Config.options.bar.autoHide.enable; break;
        case "glass": Config.options.bar.glass = !Config.options.bar.glass; break;
        case "transparency": Config.options.appearance.transparency.enable = !Config.options.appearance.transparency.enable; break;
        case "visualizer": AshuraSettings.edgeVisualizer = !AshuraSettings.edgeVisualizer; break;
        case "lyrics": Lyrics.desktopEnabled = !Lyrics.desktopEnabled; break;
        case "wave": AshuraSettings.waveBorder = !AshuraSettings.waveBorder; break;
        case "wallMusic": Config.options.background.music.enabled = !Config.options.background.music.enabled; break;
        case "clock": AshuraSettings.clockEnabled = !AshuraSettings.clockEnabled; break;
        case "osk": GlobalStates.oskOpen = !GlobalStates.oskOpen; break;
        case "wifi": Network.toggleWifi(); break;
        case "bluetooth": if (Bluetooth.defaultAdapter) Bluetooth.defaultAdapter.enabled = !Bluetooth.defaultAdapter.enabled; break;
        case "mute": Audio.toggleMute(); break;
        case "mic": Audio.toggleMicMute(); break;
        case "power":
            PowerProfiles.profile = ({ performance: PowerProfile.Performance, balanced: PowerProfile.Balanced,
                saver: PowerProfile.PowerSaver })[arg];
            break;
        case "song": SongRec.toggleRunning(); break;
        case "wipeClipboard": Cliphist.wipe(); break;
        case "translator": case "booru": GlobalStates.sidebarLeftTab = name; GlobalStates.sidebarLeftOpen = true; break;
        case "dashboard": GlobalStates.dashboardRequested(Number(arg)); break;
        case "lock": Session.lock(); break;
        case "suspend": Session.suspend(); break;
        case "logout": Session.logout(); break;
        case "reboot": Session.reboot(); break;
        case "poweroff": Session.poweroff(); break;
        case "firmware": Session.rebootToFirmware(); break;
        case "editEntries":
            root.sh(`f=${"'" + StringUtils.shellSingleQuoteEscape(root.userMenuPath) + "'"}; [ -e "$f" ] || printf '%s\\n' ` +
                `'{' '  "my": { "label": "Mine", "icon": "star" },' ` +
                `'  "my.youtube": { "label": "YouTube", "words": ["yt"], "icon": "smart_display", "action": "sh:xdg-open https://youtube.com" }' ` +
                `'}' > "$f"; code "$f" || xdg-open "$f"`);
            break;
        default: console.warn("[SearchIndex] no such action:", name);
        }
    }

    function perform(entry) {
        if (entry.run) { entry.run(); return; }
        if (entry.app) {
            const app = entry.app;
            if (!app.runInTerminal) app.execute();
            else root.sh(`${Config.options.apps.terminal} -e '${StringUtils.shellSingleQuoteEscape(app.command.join(" "))}'`);
            return;
        }
        const at = entry.action.indexOf(":");
        const kind = entry.action.slice(0, at), rest = entry.action.slice(at + 1);
        switch (kind) {
        case "global": root.global(rest); break;
        case "ipc": root.ipc(rest.split(".")); break;
        case "playlist": root.ipc(["ashuraPlaylists", "play", rest]); break;
        case "sh": root.sh(rest); break;
        case "script": root.sh(`'${StringUtils.shellSingleQuoteEscape(Quickshell.shellPath("scripts"))}'/${rest}`); break;
        case "term": root.inTerminal(rest); break;
        case "app-cmd": root.sh(Config.options.apps[rest]); break;
        case "settings": root.openSettings(rest.split("|")[0] || "0", rest.split("|")[1] ?? ""); break;
        case "window": Hyprland.dispatch(`hl.dsp.focus({window = "address:${rest}"})`); break;
        case "query": LauncherSearch.menuPath = ""; LauncherSearch.setQuery(rest); break;
        case "menu": LauncherSearch.openMenu(rest); break;
        case "url": root.openUrl(rest); break;
        case "fn": root.fn(rest.split(" ")[0], rest.split(" ")[1] ?? ""); break;
        default: console.warn("[SearchIndex] unknown action:", entry.action);
        }
    }

    // Anything that captures the screen or takes its place waits for the overlay
    // to be gone; switches that keep it open act at once.
    property var pending: null
    Timer {
        id: after
        interval: 240
        onTriggered: { if (root.pending) root.perform(root.pending); root.pending = null; }
    }
    function run(entry) {
        if (!entry.app && !entry.folder && entry.id.indexOf("window.") !== 0) AppLaunches.record(`act:${entry.id}`);
        if (entry.app) AppLaunches.record(entry.app.id);
        if (entry.keep) { root.perform(entry); return; }
        root.pending = entry;
        after.restart();
    }

    // ------------------------------------------------------------- files
    property var files: []       // [{ path, name, dir }] for filesFor
    property string filesFor: ""
    property string wanted: ""
    function findFiles(query) {
        const q = query.trim();
        root.wanted = q.length >= 3 ? q : "";
        if (!root.wanted) { root.files = []; root.filesFor = ""; return; }
        debounce.restart();
    }
    Timer {
        id: debounce
        interval: 140
        onTriggered: {
            if (finder.running) { debounce.restart(); return; }
            finder.query = root.wanted;
            finder.running = true;
        }
    }
    Process {
        id: finder
        property string query
        command: ["timeout", "2", "fd", "--ignore-case", "--fixed-strings", "--max-results", "60", "--absolute-path",
            "--exclude", "node_modules", "--exclude", "__pycache__", "--exclude", "venv", "--exclude", "target",
            "--", finder.query, Quickshell.env("HOME")]
        stdout: StdioCollector {
            onStreamFinished: {
                if (finder.query !== root.wanted) return;
                const q = finder.query.toLowerCase();
                const rows = text.split("\n").filter(p => p).map(p => {
                    const dir = p.endsWith("/");
                    const path = dir ? p.slice(0, -1) : p;
                    return { path: path, name: path.slice(path.lastIndexOf("/") + 1), dir: dir };
                });
                // names that start with what you typed, then the shallowest
                const depth = p => p.split("/").length;
                rows.sort((a, b) => (b.name.toLowerCase().startsWith(q) - a.name.toLowerCase().startsWith(q))
                    || depth(a.path) - depth(b.path) || a.name.length - b.name.length);
                root.files = rows.slice(0, 12);
                root.filesFor = finder.query;
            }
        }
    }

    // ------------------------------------------------------------- programs
    property var programs: ({})
    function refresh() { programsProc.running = true; }
    Process {
        id: programsProc
        running: true
        command: ["bash", "-c", "compgen -c"]
        stdout: StdioCollector {
            onStreamFinished: {
                const found = {};
                for (const name of text.split("\n")) if (name) found[name] = true;
                root.programs = found;
            }
        }
    }
}
