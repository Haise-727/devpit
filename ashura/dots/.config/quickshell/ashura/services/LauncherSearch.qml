pragma Singleton

import qs.modules.common
import qs.modules.common.models
import qs.modules.common.functions
import qs
import "search/rank.js" as Rank
import QtQuick
import Qt.labs.folderlistmodel
import Quickshell
import Quickshell.Io
import Quickshell.Hyprland

Singleton {
    id: root

    property string query: ""

    function ensurePrefix(prefix) {
        if ([Config.options.search.prefix.action, Config.options.search.prefix.app, Config.options.search.prefix.clipboard, Config.options.search.prefix.emojis, Config.options.search.prefix.math, Config.options.search.prefix.shellCommand, Config.options.search.prefix.webSearch,].some(i => root.query.startsWith(i))) {
            root.query = prefix + root.query.slice(1);
        } else {
            root.query = prefix + root.query;
        }
    }

    // https://specifications.freedesktop.org/menu/latest/category-registry.html
    property list<string> mainRegisteredCategories: ["AudioVideo", "Development", "Education", "Game", "Graphics", "Network", "Office", "Science", "Settings", "System", "Utility"]
    property list<string> appCategories: DesktopEntries.applications.values.reduce((acc, entry) => {
        for (const category of entry.categories) {
            if (!acc.includes(category) && mainRegisteredCategories.includes(category)) {
                acc.push(category);
            }
        }
        return acc;
    }, []).sort()

    // Load user action scripts from ~/.config/ashura/actions/
    // Uses FolderListModel to auto-reload when scripts are added/removed
    property var userActionScripts: {
        const actions = [];
        for (let i = 0; i < userActionsFolder.count; i++) {
            const fileName = userActionsFolder.get(i, "fileName");
            const filePath = userActionsFolder.get(i, "filePath");
            if (fileName && filePath) {
                const actionName = fileName.replace(/\.[^/.]+$/, ""); // strip extension
                actions.push({
                    action: actionName,
                    execute: ((path) => (args) => {
                        Quickshell.execDetached([path, ...(args ? args.split(" ") : [])]);
                    })(FileUtils.trimFileProtocol(filePath.toString()))
                });
            }
        }
        return actions;
    }

    FolderListModel {
        id: userActionsFolder
        folder: Qt.resolvedUrl(Directories.userActions)
        showDirs: false
        showHidden: false
        sortField: FolderListModel.Name
    }

    property var searchActions: [
        { // Ashura: login screen theme picker (modules/ashura/loginTheme)
            action: "logintheme",
            execute: () => {
                Quickshell.execDetached(["qs", "-p", Quickshell.shellPath(""), "ipc", "call", "logintheme", "toggle"]);
            }
        },
        {
            action: "accentcolor",
            execute: args => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--noswitch", "--color", ...(args != '' ? [`${args}`] : [])]);
            }
        },
        {
            action: "dark",
            execute: () => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--mode", "dark", "--noswitch"]);
            }
        },
        {
            action: "light",
            execute: () => {
                Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--mode", "light", "--noswitch"]);
            }
        },
        {
            action: "superpaste",
            execute: args => {
                if (!/^(\d+)/.test(args.trim())) {
                    // Invalid if doesn't start with numbers
                    Quickshell.execDetached(["notify-send", Translation.tr("Superpaste"), Translation.tr("Usage: <tt>%1superpaste NUM_OF_ENTRIES[i]</tt>\nSupply <tt>i</tt> when you want images\nExamples:\n<tt>%1superpaste 4i</tt> for the last 4 images\n<tt>%1superpaste 7</tt> for the last 7 entries").arg(Config.options.search.prefix.action), "-a", "Shell"]);
                    return;
                }
                const syntaxMatch = /^(?:(\d+)(i)?)/.exec(args.trim());
                const count = syntaxMatch[1] ? parseInt(syntaxMatch[1]) : 1;
                const isImage = !!syntaxMatch[2];
                Cliphist.superpaste(count, isImage);
            }
        },
        {
            action: "wallpaper",
            execute: () => {
                // Ashura's picker (the coverflow, also Super+W). The grid
                // picker that browses any folder stays on Ctrl+Super+T.
                Hyprland.dispatch(`hl.dsp.global("quickshell:ashuraWallpaperPicker")`)
            }
        },
        {
            action: "wipeclipboard",
            execute: () => {
                Cliphist.wipe();
            }
        },
    ]

    // Combined built-in and user actions
    property var allActions: searchActions.concat(userActionScripts)

    property string mathResult: ""
    property bool clipboardWorkSafetyActive: {
        return Config.options.workSafety.enable.clipboard;
    }

    function containsUnsafeLink(entry) {
        if (entry == undefined)
            return false;
        const unsafeKeywords = Config.options.workSafety.triggerCondition.linkKeywords;
        return StringUtils.stringListContainsSubstring(entry.toLowerCase(), unsafeKeywords);
    }

    Timer {
        id: nonAppResultsTimer
        interval: Config.options.search.nonAppResultDelay
        onTriggered: {
            let expr = root.query;
            if (expr.startsWith(Config.options.search.prefix.math)) {
                expr = expr.slice(Config.options.search.prefix.math.length);
            }
            // "to -miles" keeps qalc from answering in miles + yards + inches.
            mathProc.calculateExpression(expr.replace(/\b(to|in) (mi|miles?|ft|feet|foot|yd|yards?|in|inch(es)?|lb|lbs|pounds?|oz|ounces?|h|hours?|days?|weeks?|years?)\s*$/i, "to -$2"));
        }
    }

    Process {
        id: mathProc
        property list<string> baseCommand: ["qalc", "-t"]
        function calculateExpression(expression) {
            mathProc.running = false;
            mathProc.command = baseCommand.concat(expression);
            mathProc.running = true;
        }
        stdout: SplitParser {
            onRead: data => {
                root.mathResult = data;
            }
        }
    }

    // The menu level on screen: "" is plain search, "root" the top of the menu.
    property string menuPath: ""
    readonly property string menuTitle: root.menuPath === "" ? "" : SearchIndex.title(root.menuPath)

    signal textRequested(string text) // the box should show this
    function setQuery(text) { root.query = text; root.textRequested(text); }
    function openMenu(path) { root.menuPath = path; root.setQuery(""); }
    // Where a package's details were opened from, to go back to.
    property var packageFrom: ({ path: "", query: "" })
    function openPackage(name) { root.openDetail(`package:${name}`); }
    // A level about one thing (a package, a file, a network's password).
    function isDetail(path) { return /^(package|file|wifipass):/.test(path); }
    function openDetail(path) {
        root.packageFrom = { path: root.menuPath, query: root.query };
        root.openMenu(path);
    }
    function menuUp() {
        if (!root.isDetail(root.menuPath)) { root.openMenu(SearchIndex.parentOf(root.menuPath)); return; }
        root.menuPath = root.packageFrom.path;
        root.setQuery(root.packageFrom.query);
    }
    // "pkg x", "install x", "aur x" and "remove x" search packages.
    function packageQuery(text) {
        const m = /^(pkg|package|install|aur|remove|uninstall)\s+(\S.*)$/i.exec(text.trim());
        return m ? { remove: /^(remove|uninstall)$/i.test(m[1]), words: m[2] } : null;
    }
    function loadLevel() {
        const pkg = root.menuPath === "" ? root.packageQuery(root.query) : null;
        const path = pkg ? (pkg.remove ? "packages.remove" : "packages.install") : root.menuPath;
        SystemMenus.load(path, root.query);
        if (path === "packages.install") SystemMenus.findPackages(pkg ? pkg.words : root.query);
    }
    property string levelBefore: ""
    onMenuPathChanged: {
        // A password must not live on in the box once you leave that level.
        const left = root.levelBefore;
        root.levelBefore = root.menuPath;
        if (left.startsWith("wifipass:") && root.query !== "") root.setQuery("");
        root.loadLevel();
    }

    function row(entry) {
        const on = entry.checked !== undefined ? entry.checked : SearchIndex.state(entry.state);
        const keys = SearchIndex.keysFor(entry.bind);
        return resultComp.createObject(null, {
            entryId: entry.id,
            entryKey: `${entry.id}:${on}:${keys}:${entry.label}:${entry.dynamic ? entry.group : ""}`,
            name: entry.label,
            type: entry.app ? Translation.tr("App") : "",
            group: entry.app || entry.dynamic ? "" : entry.group,
            status: entry.dynamic ? entry.group : "",
            picker: entry.dynamic === true,
            about: entry.about ?? "",
            wraps: entry.id.startsWith("pkg."),
            hint: keys,
            checkedState: on === null ? -1 : on ? 1 : 0,
            keepOpen: entry.keep === true,
            hold: entry.hold === true,
            folder: entry.folder === true,
            verb: entry.hold ? Translation.tr("Hold Enter") : entry.verb ?? (on === null ? Translation.tr("Run") : on ? Translation.tr("Turn off") : Translation.tr("Turn on")),
            iconName: entry.icon,
            iconType: entry.system ? LauncherSearchResult.IconType.System : LauncherSearchResult.IconType.Material,
            execute: () => SearchIndex.run(entry),
            actions: entry.folder || entry.dynamic || entry.id.startsWith("window.") ? [] : [resultComp.createObject(null, {
                name: Translation.tr("Hide from search"),
                iconName: "visibility_off",
                iconType: LauncherSearchResult.IconType.Material,
                execute: () => SearchIndex.hide(entry.id)
            })].concat((entry.app?.actions ?? []).slice(0, 3).map(a => resultComp.createObject(null, {
                name: a.name,
                iconName: a.icon,
                iconType: LauncherSearchResult.IconType.System,
                execute: () => { GlobalStates.overviewOpen = false; a.execute(); }
            })))
        });
    }

    function plain(key, fields) {
        return resultComp.createObject(null, Object.assign({ entryKey: key, iconType: LauncherSearchResult.IconType.Material }, fields));
    }

    function mathRow() {
        return root.plain("math", {
            name: root.mathResult, verb: Translation.tr("Copy"), group: Translation.tr("Calculator"),
            fontType: LauncherSearchResult.FontType.Monospace, iconName: "calculate",
            execute: () => { Quickshell.clipboardText = root.mathResult; }
        });
    }

    function commandRow(command) {
        return root.plain("command", {
            name: command, verb: Translation.tr("Run"), group: Translation.tr("Command"),
            fontType: LauncherSearchResult.FontType.Monospace, iconName: "terminal",
            execute: () => {
                if (command.startsWith("sudo ")) SearchIndex.inTerminal(command);
                else Quickshell.execDetached(["bash", "-c", command]);
            }
        });
    }

    function webRow(text) {
        return root.plain("web", {
            name: text, verb: Translation.tr("Search"), group: Translation.tr("Search the web"), iconName: "travel_explore",
            execute: () => {
                let url = Config.options.search.engineBaseUrl + encodeURIComponent(text);
                for (const site of Config.options.search.excludedSites) url += encodeURIComponent(` -site:${site}`);
                SearchIndex.openUrl(url);
            }
        });
    }

    function fileRow(file) {
        const home = Quickshell.env("HOME");
        const folder = file.path.slice(0, file.path.lastIndexOf("/")).replace(home, "~");
        return root.plain(`file:${file.path}`, {
            name: file.name, verb: Translation.tr("Open"), group: folder, iconName: file.dir ? "folder" : "draft",
            execute: () => Quickshell.execDetached(["xdg-open", file.path]),
            actions: [resultComp.createObject(null, {
                name: Translation.tr("Share, convert and more"),
                iconName: "more_horiz",
                iconType: LauncherSearchResult.IconType.Material,
                execute: () => root.openDetail(`file:${file.path}`)
            }), resultComp.createObject(null, {
                name: Translation.tr("Open its folder"), iconName: "folder_open", iconType: LauncherSearchResult.IconType.Material,
                execute: () => {
                    GlobalStates.overviewOpen = false;
                    Quickshell.execDetached(["xdg-open", file.path.slice(0, file.path.lastIndexOf("/"))]);
                }
            })]
        });
    }

    // "volume 40", "brightness 60", "timer 10m", "remind fri submit DA"
    function valueRow(v) {
        const fields = {
            volume: () => ({ name: Translation.tr("Set volume to %1%").arg(v.value), iconName: "volume_up",
                execute: () => Quickshell.execDetached(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", `${v.value}%`]) }),
            brightness: () => ({ name: Translation.tr("Set brightness to %1%").arg(v.value), iconName: "brightness_6",
                execute: () => Quickshell.execDetached(["brightnessctl", "--class", "backlight", "set", `${v.value}%`]) }),
            accent: () => ({ name: Translation.tr("Set the accent colour to %1").arg(v.value), iconName: "format_color_fill",
                execute: () => Quickshell.execDetached([Directories.wallpaperSwitchScriptPath, "--noswitch", "--color", v.value]) }),
            timer: () => ({ name: Translation.tr("Timer for %1").arg(v.span) + (v.text ? `: ${v.text}` : ""), iconName: "timer",
                execute: () => Quickshell.execDetached(["systemd-run", "--user", "--collect", `--on-active=${v.value}s`,
                    "--timer-property=AccuracySec=1s",
                    "notify-send", "-u", "critical", "-a", "Timer", v.text || Translation.tr("Time is up"), v.span]) }),
            remind: () => ({ name: Translation.tr("Add to the calendar: %1").arg(v.text), iconName: "event",
                group: [v.date, v.time].filter(x => x).join(" "),
                execute: () => Quickshell.execDetached(["bash", "-c",
                    'if "$0" add "$@"; then notify-send -a Ashura "Added to the calendar" "$2"; else notify-send -a Ashura "Could not add it" "Date not understood: $2"; fi',
                    Quickshell.shellPath("scripts/ashura/ashura-agenda"), v.text, v.date].concat(v.time ? [v.time] : [])) })
        }[v.kind]();
        return root.plain(`value:${v.kind}`, Object.assign({ verb: Translation.tr("Do it") }, fields));
    }

    onQueryChanged: {
        root.loadLevel();
        const symbols = Object.values({ a: Config.options.search.prefix.action, b: Config.options.search.prefix.app,
            c: Config.options.search.prefix.clipboard, d: Config.options.search.prefix.emojis, e: Config.options.search.prefix.math,
            f: Config.options.search.prefix.shellCommand, g: Config.options.search.prefix.webSearch, h: Cockpit.prefix });
        const onFile = /^(share|send|convert)\s+(\S.*)$/i.exec(root.query.trim());
        SearchIndex.findFiles(root.menuPath !== "" || symbols.some(s => root.query.startsWith(s)) ? "" : onFile ? onFile[2] : root.query);
        // Never inside a menu level: what is typed there can be a Wi-Fi password,
        // and qalc would get it on its command line.
        if (root.menuPath === "" && (Rank.isMath(root.query) || root.query.startsWith(Config.options.search.prefix.math))) {
            root.mathResult = "";
            nonAppResultsTimer.restart();
        }
    }

    property list<var> results: {
        const prefix = Config.options.search.prefix;
        const query = root.query;

        if (root.menuPath !== "")
            return SearchIndex.browse(root.menuPath, query).map(e => root.row(e));
        if (query.trim() === "" || /^=[=\s]*$/.test(query))
            return [];

        ///////////// Special cases ///////////////
        if (query.startsWith(Config.options.search.prefix.clipboard)) {
            // Clipboard
            const searchString = StringUtils.cleanPrefix(query, Config.options.search.prefix.clipboard);
            const clips = Cliphist.fuzzyQuery(searchString).map((entry, index, array) => {
                const mightBlurImage = Cliphist.entryIsImage(entry) && root.clipboardWorkSafetyActive;
                let shouldBlurImage = mightBlurImage;
                if (mightBlurImage) {
                    shouldBlurImage = shouldBlurImage && (root.containsUnsafeLink(array[index - 1]) || root.containsUnsafeLink(array[index + 1]));
                }
                // cliphist describes a picture as "[[ binary data 30 KiB png 955x1034 ]]"
                const image = entry.match(/\[\[ binary data (.+?) \w+ (\d+)x(\d+) \]\]/);
                return resultComp.createObject(null, {
                    entryKey: `clip:${entry}`,
                    rawValue: entry,
                    name: image ? Translation.tr("Picture  %1 × %2  ·  %3").arg(image[2]).arg(image[3]).arg(image[1])
                        : StringUtils.cleanCliphistEntry(entry),
                    verb: Translation.tr("Copy"),
                    type: "",
                    execute: () => {
                        Cliphist.copy(entry);
                    },
                    actions: [resultComp.createObject(null, {
                            name: Translation.tr("Copy"),
                            iconName: "content_copy",
                            iconType: LauncherSearchResult.IconType.Material,
                            execute: () => {
                                Cliphist.copy(entry);
                            }
                        }), resultComp.createObject(null, {
                            name: Translation.tr("Delete"),
                            iconName: "delete",
                            iconType: LauncherSearchResult.IconType.Material,
                            execute: () => {
                                Cliphist.deleteEntry(entry);
                            }
                        })],
                    blurImage: shouldBlurImage
                });
            }).filter(Boolean);
            const wipe = searchString === "" && clips.length > 0 ? SearchIndex.all.find(e => e.id === "find.wipe") : null;
            return wipe ? clips.concat(root.row(wipe)) : clips;
        } else if (query.startsWith(Config.options.search.prefix.emojis)) {
            // Clipboard
            const searchString = StringUtils.cleanPrefix(query, Config.options.search.prefix.emojis);
            return Emojis.fuzzyQuery(searchString).map(entry => {
                const emoji = entry.match(/^\s*(\S+)/)?.[1] || "";
                return resultComp.createObject(null, {
                    rawValue: entry,
                    name: entry.replace(/^\s*\S+\s+/, ""),
                    iconName: emoji,
                    iconType: LauncherSearchResult.IconType.Text,
                    verb: Translation.tr("Copy"),
                    type: "",
                    execute: () => {
                        Quickshell.clipboardText = entry.match(/^\s*(\S+)/)?.[1];
                    }
                });
            }).filter(Boolean);
        } else if (query.startsWith(Cockpit.prefix)) {
            // Ashura cockpits (services/Cockpit.qml): open one, or add a repo.
            const q = StringUtils.cleanPrefix(query, Cockpit.prefix).toLowerCase();
            const matches = name => name.toLowerCase().includes(q);
            const cockpitRows = Cockpit.cockpits.filter(c => matches(c.name)).map(c => {
                const windows = Cockpit.windowsOf(c.id);
                const onStage = Cockpit.current === c.id && Cockpit.visible;
                const g = c.git ?? {};
                const changed = (g.dirty ?? 0) + (g.staged ?? 0) + (g.untracked ?? 0);
                const cache = Cockpit.stateOf(c.id);
                const status = !c.exists ? Translation.tr("folder missing")
                    : onStage ? Translation.tr("on stage")
                    : cache === "session" ? Translation.tr("in the session cache")
                    : cache === "deep" ? Translation.tr("in the deep cache")
                    : windows > 0 ? Translation.tr("%1 windows waiting").arg(windows)
                    : Translation.tr("not open");
                const bits = [g.branch, changed > 0 ? Translation.tr("%1 changed").arg(changed) : null, status].filter(Boolean);
                const actions = [];
                if (windows > 0 && cache !== "session") actions.push(resultComp.createObject(null, {
                    name: Translation.tr("Session cache: keep in RAM"),
                    iconName: "bedtime",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => Cockpit.rest(c.id)
                }));
                if (windows > 0) actions.push(resultComp.createObject(null, {
                    name: Translation.tr("Deep cache: save to disk"),
                    iconName: "save",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => Cockpit.shelve(c.id)
                }));
                if (windows > 0) actions.push(resultComp.createObject(null, {
                    name: Translation.tr("Close fully"),
                    iconName: "close",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => Cockpit.close(c.id)
                }));
                actions.push(resultComp.createObject(null, {
                    name: Translation.tr("Remove cockpit"),
                    iconName: "delete",
                    iconType: LauncherSearchResult.IconType.Material,
                    execute: () => Cockpit.remove(c.id)
                }));
                return resultComp.createObject(null, {
                    name: c.name,
                    iconName: onStage ? "rocket_launch" : "folder_open",
                    iconType: LauncherSearchResult.IconType.Material,
                    verb: Translation.tr("Open"),
                    type: bits.join(" · "),
                    execute: () => Cockpit.open(c.id),
                    actions: actions
                });
            });
            const addRows = Cockpit.candidates.filter(c => matches(c.name)).map(c => resultComp.createObject(null, {
                name: c.name,
                iconName: "add",
                iconType: LauncherSearchResult.IconType.Material,
                verb: Translation.tr("Add"),
                type: Translation.tr("Add as a cockpit"),
                execute: () => Cockpit.add(c.path)
            }));
            return cockpitRows.concat(addRows);
        }

        if (query.startsWith(prefix.shellCommand))
            return [root.commandRow(StringUtils.cleanPrefix(query, prefix.shellCommand))];
        if (query.startsWith(prefix.webSearch))
            return [root.webRow(StringUtils.cleanPrefix(query, prefix.webSearch))];
        if (query.startsWith(prefix.math))
            return root.mathResult ? [root.mathRow()] : [];
        if (query.startsWith(prefix.app))
            return SearchIndex.browse("apps", StringUtils.cleanPrefix(query, prefix.app)).map(e => root.row(e));

        // "/name args" still runs an action or one of your scripts directly.
        const slash = query.startsWith(prefix.action);
        const result = [];
        if (slash) {
            const name = query.slice(prefix.action.length).split(" ")[0];
            // the whole name runs with what follows it; the start of one suggests it
            const exact = root.allActions.find(a => a.action === name);
            const matches = exact ? [exact] : root.allActions.filter(a => a.action.startsWith(name));
            for (const action of matches) result.push(root.plain(`action:${action.action}`, {
                name: exact ? query : prefix.action + action.action, verb: Translation.tr("Run"),
                group: Translation.tr("Action"), iconName: "settings_suggest",
                execute: () => action.execute(query.split(" ").slice(1).join(" "))
            }));
        }
        const text = slash ? query.slice(prefix.action.length) : query;

        // "webapp name address", "tui name command"
        if (!slash && /^(webapp|tui)(\s|$)/i.test(text.trim())) return [root.row(SystemMenus.appRow(text))];
        // "share" or "convert" alone: browse for the file.
        const bare = slash ? null : /^(share|send|convert|transcode)$/i.exec(text.trim());
        if (bare) result.push(root.row(SystemMenus.pickRow(/^(share|send)$/i.test(bare[1]))));

        // "share words" and "convert words" pick a file to act on.
        const onFile = slash ? null : /^(share|send|convert)\s+(\S.*)$/i.exec(text.trim());
        if (onFile) {
            const sending = onFile[1].toLowerCase() !== "convert";
            // Nothing until the search is back: a browse row alone would take the selection.
            // Under three letters files are not searched.
            if (onFile[2].length >= 3 && SearchIndex.filesFor !== onFile[2]) return [];
            const files = SearchIndex.files.filter(f => SearchIndex.filesFor === onFile[2] && !f.dir && (sending || SystemMenus.kindOf(f.path)));
            const rows = files.map(f => {
                const row = root.fileRow(f);
                row.verb = sending ? Translation.tr("Send") : Translation.tr("Convert");
                row.keepOpen = !sending || !SystemMenus.canShare;
                row.execute = () => !sending ? root.openDetail(`file:${f.path}`) : SystemMenus.canShare ? SystemMenus.share([f.path]) : SystemMenus.installShare();
                return row;
            });
            return rows.concat(root.row(SystemMenus.pickRow(sending))); // not the one you meant? browse
        }
        const pkg = slash ? null : root.packageQuery(text);
        if (pkg) return (pkg.remove ? SystemMenus.installedRows(pkg.words) : SystemMenus.searchRows(pkg.words)).map(e => root.row(e));

        const asked = slash ? null : Agents.question(text);
        if (asked) result.push(root.plain(`ask:${asked.agent.id}`, {
            name: asked.prompt, verb: Translation.tr("Ask"), status: asked.agent.label, iconName: "smart_toy",
            execute: () => Agents.ask(asked.agent, asked.prompt)
        }));

        const value = Rank.parseValue(text);
        if (value) result.push(root.valueRow(value));
        const math = Rank.isMath(text);
        if (math && root.mathResult) result.push(root.mathRow());

        const found = value || math || asked ? [] : SearchIndex.search(text, 8);
        for (const e of found) result.push(root.row(e));
        if (!slash && !asked && SearchIndex.filesFor === text.trim())
            for (const f of SearchIndex.files.slice(0, Math.max(0, Math.min(4, 9 - found.length)))) result.push(root.fileRow(f));

        if (!value && !math && !slash) {
            if (found.length === 0 && !asked && SearchIndex.programs[text.trim().split(" ")[0]]) result.push(root.commandRow(text.trim()));
            result.push(root.webRow(text));
        }
        return result;
    }

    Component {
        id: resultComp
        LauncherSearchResult {}
    }
}
