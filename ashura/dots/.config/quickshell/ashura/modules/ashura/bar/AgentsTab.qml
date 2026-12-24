pragma ComponentBehavior: Bound
import qs
import qs.services
import qs.modules.common
import qs.modules.common.widgets
import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io

// The dashboard's Agents tab: your coding agents (open or resume one, add your
// own), how much of your Claude limits is used, the local models devpit keeps
// (click one to make it the agent's default), tokens over the last week, and
// the sessions running now (click one to go to it). Usage is Claude Code's
// only, from `devpit agent usage`. Everything is read while the tab is open.
GridLayout {
    id: tab
    property bool active: false
    property var usage: ({})
    property var store: ({})       // devpit model list --json
    property var server: ({})      // devpit server status --json
    readonly property var loaded: tab.server.loaded ?? []
    signal picked(var session)
    signal launched()

    Binding { target: Agents; property: "watching"; value: tab.active }

    columns: 3
    rowSpacing: 10
    columnSpacing: 10

    function count(n) {
        if (n === undefined) return "…";
        if (n >= 1e6) return `${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M`;
        if (n >= 1e3) return `${Math.round(n / 1e3)}k`;
        return `${n}`;
    }

    Process {
        id: proc
        command: Cockpit.devpit(["agent", "usage", "--json"])
        stdout: StdioCollector { onStreamFinished: { try { tab.usage = JSON.parse(text); } catch (e) {} } }
    }
    Timer {
        interval: 60000; repeat: true; triggeredOnStart: true
        running: tab.active
        onTriggered: if (!proc.running) proc.running = true
    }

    function parse(text) {
        try { return JSON.parse(text); } catch (e) { return null; }
    }
    function readModels() {
        for (const p of [storeProc, serverProc])
            if (!p.running) p.running = true;
    }
    Process {
        id: storeProc
        command: Cockpit.devpit(["model", "list", "--json"])
        stdout: StdioCollector { onStreamFinished: tab.store = tab.parse(text) ?? tab.store }
    }
    Process {
        id: serverProc
        command: Cockpit.devpit(["server", "status", "--json"])
        stdout: StdioCollector { onStreamFinished: tab.server = tab.parse(text) ?? tab.server }
    }
    Timer {
        interval: 5000; repeat: true; triggeredOnStart: true
        running: tab.active
        onTriggered: tab.readModels()
    }
    // One change at a time; the models are read again when it ends.
    Process {
        id: change
        stdout: StdioCollector {
            onStreamFinished: {
                const d = tab.parse(text);
                if (d?.error) Quickshell.execDetached(["notify-send", "devpit", d.error, "-a", "Shell"]);
            }
        }
        onExited: tab.readModels()
    }
    function run(args) {
        if (change.running) return;
        change.command = Cockpit.devpit(args.concat(["--json"]));
        change.running = true;
    }
    function chat(name) {
        tab.launched();
        Quickshell.execDetached({
            command: Config.options.apps.terminal.split(" ").concat(["-e"], Cockpit.devpit(["agent", "start", "--model", name])),
            workingDirectory: Agents.folder()
        });
    }

    component Card: Rectangle {
        radius: Appearance.rounding.large
        color: Appearance.colors.colLayer2
    }
    component Label: StyledText {
        color: Appearance.colors.colOnLayer2
    }
    component SubLabel: StyledText {
        color: Appearance.colors.colSubtext
        font.pixelSize: Appearance.font.pixelSize.smaller
    }
    // A name, its number and a bar for its share
    component Meter: ColumnLayout {
        id: meter
        property string name
        property string value
        property string note
        property real share: 0
        property bool hot: false
        spacing: 3
        RowLayout {
            Label { text: meter.name; Layout.fillWidth: true; elide: Text.ElideRight }
            Label { text: meter.value; font.weight: Font.DemiBold }
        }
        StyledProgressBar {
            Layout.fillWidth: true
            valueBarHeight: 6
            value: meter.share
            highlightColor: meter.hot ? Appearance.colors.colError : Appearance.colors.colPrimary
        }
        SubLabel { visible: meter.note.length > 0; text: meter.note }
    }

    component SmallButton: RippleButton {
        id: small
        property string symbol
        property string tip
        implicitWidth: 30
        implicitHeight: 30
        buttonRadius: 15
        colBackground: Appearance.colors.colLayer1
        contentItem: MaterialSymbol {
            horizontalAlignment: Text.AlignHCenter
            text: small.symbol
            iconSize: 18
            color: Appearance.colors.colOnLayer1
        }
        StyledToolTip { text: small.tip }
    }

    // The agents on this machine
    RowLayout {
        Layout.columnSpan: 3
        Layout.fillWidth: true
        spacing: 8
        Repeater {
            model: Agents.installed
            delegate: Card {
                id: chip
                required property var modelData
                implicitWidth: chipRow.implicitWidth + 16
                implicitHeight: 40
                RowLayout {
                    id: chipRow
                    anchors.centerIn: parent
                    spacing: 6
                    Label { Layout.leftMargin: 4; text: chip.modelData.label }
                    SmallButton {
                        symbol: "add"
                        tip: Translation.tr("Open")
                        onClicked: { tab.launched(); Agents.open(chip.modelData); }
                    }
                    SmallButton {
                        visible: !!chip.modelData.resume
                        symbol: "history"
                        tip: Translation.tr("Resume")
                        onClicked: { tab.launched(); Agents.resume(chip.modelData); }
                    }
                }
            }
        }
        SmallButton {
            symbol: "edit_note"
            tip: Translation.tr("Add or change an agent")
            onClicked: { tab.launched(); Agents.edit(); }
        }
        SmallButton {
            symbol: "download"
            tip: Translation.tr("Find one to install")
            onClicked: { tab.launched(); Agents.getMore(); }
        }
        Item { Layout.fillWidth: true }
    }

    // Limits, and under them the local models
    ColumnLayout {
        Layout.preferredWidth: 250
        Layout.maximumWidth: 250
        Layout.fillHeight: true
        spacing: 10

        Card {
            Layout.fillWidth: true
            Layout.preferredHeight: limits.implicitHeight + 28
            ColumnLayout {
                id: limits
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 14 }
                spacing: 12
                Label { text: Translation.tr("Claude limits"); font.weight: Font.DemiBold }
                Repeater {
                    model: tab.usage.limits ?? []
                    delegate: Meter {
                        required property var modelData
                        Layout.fillWidth: true
                        name: modelData.label
                        value: `${modelData.used}%`
                        share: modelData.used / 100
                        hot: modelData.used >= 85
                        note: modelData.resets ? Translation.tr("resets %1").arg(modelData.resets) : ""
                    }
                }
                SubLabel {
                    visible: (tab.usage.limits ?? []).length === 0
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: proc.running ? Translation.tr("Asking Claude Code…") : Translation.tr("Claude Code reported no limits")
                }
            }
        }

        Card {
            Layout.fillWidth: true
            Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 6
                RowLayout {
                    Label { Layout.leftMargin: 4; Layout.fillWidth: true; text: Translation.tr("Local models"); font.weight: Font.DemiBold }
                    SmallButton {
                        symbol: "open_in_new"
                        tip: Translation.tr("Open devpit")
                        onClicked: { tab.launched(); Quickshell.execDetached(Cockpit.devpit(["window", "models"])); }
                    }
                }
                StyledListView {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: ScriptModel { values: tab.store.models ?? []; objectProp: "name" }
                    delegate: RippleButton {
                        id: row
                        required property var modelData
                        readonly property bool inUse: tab.loaded.includes(modelData.name)
                        readonly property bool chosen: tab.store.default === modelData.name
                        width: ListView.view.width
                        implicitHeight: 44
                        buttonRadius: 12
                        colBackground: chosen ? Appearance.colors.colSecondaryContainer : Appearance.colors.colLayer1
                        onClicked: if (!row.chosen) tab.run(["model", "use", row.modelData.name])
                        contentItem: RowLayout {
                            spacing: 4
                            Column {
                                Layout.fillWidth: true
                                Layout.leftMargin: 6
                                Label { width: parent.width; elide: Text.ElideRight; text: row.modelData.name }
                                SubLabel {
                                    width: parent.width; elide: Text.ElideRight
                                    text: [`${row.modelData.gb} GB`, row.inUse ? Translation.tr("loaded") : "",
                                        row.chosen ? Translation.tr("default") : ""].filter(s => s).join(" · ")
                                }
                            }
                            SmallButton {
                                colBackground: "transparent"
                                symbol: "chat"
                                tip: Translation.tr("Open the agent on this model")
                                onClicked: tab.chat(row.modelData.name)
                            }
                        }
                    }
                }
                RowLayout {
                    SubLabel {
                        Layout.fillWidth: true
                        Layout.leftMargin: 4
                        elide: Text.ElideRight
                        text: (tab.store.models ?? []).length === 0 && !storeProc.running ? Translation.tr("No models yet")
                            : !tab.server.running ? Translation.tr("Server off")
                            : tab.loaded.length > 0 ? Translation.tr("Loaded, %1 GB").arg(tab.server.memory_gb)
                            : Translation.tr("Server on")
                    }
                    SmallButton {
                        visible: tab.loaded.length > 0
                        symbol: "eject"
                        tip: Translation.tr("Unload the model")
                        onClicked: tab.run(["server", "unload"])
                    }
                    SmallButton {
                        symbol: tab.server.running ? "stop" : "play_arrow"
                        tip: tab.server.running ? Translation.tr("Stop the model server") : Translation.tr("Start the model server")
                        onClicked: tab.run(["server", tab.server.running ? "stop" : "start"])
                    }
                }
            }
        }
    }

    // Tokens: today, the week, one bar a day, where they went
    Card {
        Layout.preferredWidth: 300
        Layout.fillHeight: true
        ColumnLayout {
            id: tokenColumn
            anchors.fill: parent
            anchors.margins: 14
            spacing: 10
            readonly property var t: tab.usage.tokens ?? ({})
            readonly property real peak: Math.max(1, ...(t.days ?? []).map(d => d.tokens))
            RowLayout {
                spacing: 24
                Repeater {
                    model: [{ name: Translation.tr("Today"), sum: tokenColumn.t.today },
                            { name: Translation.tr("7 days"), sum: tokenColumn.t.week }]
                    delegate: Column {
                        id: total
                        required property var modelData
                        SubLabel { text: total.modelData.name }
                        Label {
                            text: tab.count(total.modelData.sum ? total.modelData.sum.input + total.modelData.sum.output : undefined)
                            font.pixelSize: Appearance.font.pixelSize.huge
                            font.weight: Font.DemiBold
                        }
                        SubLabel { text: Translation.tr("%1 cached").arg(tab.count(total.modelData.sum?.cached)) }
                    }
                }
            }
            Row {
                Layout.fillWidth: true
                Layout.preferredHeight: 100
                spacing: 8
                Repeater {
                    model: tokenColumn.t.days ?? []
                    delegate: Item {
                        id: bar
                        required property var modelData
                        width: 31; height: 100
                        Rectangle {
                            anchors { bottom: day.top; bottomMargin: 4; horizontalCenter: parent.horizontalCenter }
                            width: 18; radius: 5
                            height: Math.max(3, 80 * bar.modelData.tokens / tokenColumn.peak)
                            color: Appearance.colors.colPrimary
                        }
                        SubLabel { id: day; anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter } text: bar.modelData.day }
                    }
                }
            }
            SubLabel { text: Translation.tr("By project, 7 days") }
            Repeater {
                model: tokenColumn.t.projects ?? []
                delegate: RowLayout {
                    id: project
                    required property var modelData
                    Label { text: project.modelData.name; Layout.fillWidth: true; elide: Text.ElideRight }
                    SubLabel { text: tab.count(project.modelData.tokens) }
                }
            }
            SubLabel {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: (tokenColumn.t.models ?? []).map(m => `${m.name} ${tab.count(m.tokens)}`).join("  ·  ")
            }
            Item { Layout.fillHeight: true }
        }
    }

    // Sessions
    Card {
        Layout.fillWidth: true
        Layout.fillHeight: true
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 14
            spacing: 8
            Label { text: Translation.tr("Sessions"); font.weight: Font.DemiBold }
            StyledListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 6
                model: ScriptModel { values: AgentSessions.sessions.concat(Agents.others); objectProp: "id" }
                delegate: RippleButton {
                    id: row
                    required property var modelData
                    readonly property bool wants: modelData.state === "needs" || modelData.state === "failed"
                    width: ListView.view.width
                    implicitHeight: 46
                    buttonRadius: 14
                    colBackground: wants ? Appearance.colors.colSecondaryContainer : Appearance.colors.colLayer1
                    onClicked: tab.picked(row.modelData)
                    contentItem: RowLayout {
                        spacing: 8
                        MaterialSymbol {
                            Layout.leftMargin: 6
                            iconSize: Appearance.font.pixelSize.larger
                            fill: 1
                            color: Appearance.colors.colPrimary
                            text: row.wants ? "front_hand" : row.modelData.state === "running" ? "smart_toy" : row.modelData.state === "working" ? "autorenew"
                                : row.modelData.state === "done" ? "task_alt" : "bedtime"
                        }
                        Column {
                            Layout.fillWidth: true
                            Label { width: parent.width; elide: Text.ElideRight; text: row.modelData.name }
                            SubLabel {
                                width: parent.width; elide: Text.ElideRight
                                text: row.modelData.detail || (row.modelData.state === "working" ? Translation.tr("working") : Translation.tr("idle"))
                            }
                        }
                        SubLabel {
                            Layout.rightMargin: 6
                            text: row.modelData.at ? Qt.formatTime(new Date(row.modelData.at * 1000), "hh:mm") : ""
                        }
                    }
                }
            }
            SubLabel {
                visible: AgentSessions.sessions.length === 0 && Agents.others.length === 0
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: Translation.tr("No sessions. They appear here once the hooks are set up (devpit agent setup).")
            }
        }
    }
}
