pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Devpit
import "kit"

// The window of devpit. Pages and repo filters on the left, the chosen page on
// the right.
ApplicationWindow {
    id: root
    title: "devpit"
    visible: true
    minimumWidth: 940
    minimumHeight: 600
    width: 1200
    height: 800
    color: Appearance.m3colors.m3background

    property string page: "repos" // repos, models, chats, machine, disk or settings
    property string filter: "all"

    readonly property var filters: [
        { key: "all", icon: "folder", name: Translation.tr("All repos") },
        { key: "mine", icon: "rocket_launch", name: Translation.tr("Repo mode") },
        { key: "open", icon: "play_circle", name: Translation.tr("Open") },
        { key: "changed", icon: "edit", name: Translation.tr("Changed") },
        { key: "push", icon: "upload", name: Translation.tr("To push") }
    ]
    function open(which) {
        repos.details = false;
        page = which;
        which === "repos" ? repos.rest() : pages.forceActiveFocus();
    }
    function back() {
        if (ask.shown) ask.shown = false;
        else if (repos.details) { repos.details = false; repos.rest(); }
        else if (page === "repos") repos.endSearch();
        else open("repos");
    }
    function confirm(title, body, yes, then) { ask.open(title, body, yes, then); }

    DevData { id: dev; page: root.page; focused: root.active }

    Connections { // asked to come forward: devpit window was run again
        target: Shell
        function onRaised() { root.show(); root.raise(); root.requestActivate(); }
        function onPageRequested(which) { root.open(which); }
    }

    Shortcut { sequences: ["Ctrl+W", "Ctrl+Q"]; onActivated: root.close() }
    Shortcut { sequence: "Ctrl+F"; onActivated: { root.open("repos"); repos.look(""); } }
    Shortcut { sequence: "Ctrl+O"; onActivated: if (root.page === "repos") repos.toggleDetails() }
    Shortcut { sequence: "Ctrl+T"; onActivated: if (root.page === "repos") repos.startAgent() }
    Shortcut { sequence: "Ctrl+,"; onActivated: root.open("settings") }
    Shortcut { sequence: "F5"; onActivated: dev.refresh() }
    Shortcut { sequence: "Escape"; onActivated: root.back() }

    component NavButton: RippleButton {
        id: nav
        property string glyph
        property string label
        property string count
        Layout.fillWidth: true
        implicitHeight: root.height < 700 ? 34 : 40 // so Settings stays on screen
        buttonRadius: Appearance.rounding.small
        colBackgroundToggled: Appearance.colors.colSecondaryContainer
        colBackgroundToggledHover: Appearance.colors.colSecondaryContainerHover
        contentItem: RowLayout {
            spacing: 12
            MaterialSymbol {
                Layout.leftMargin: 6
                text: nav.glyph
                iconSize: 20
                fill: nav.toggled ? 1 : 0
                color: nav.toggled ? Appearance.colors.colOnSecondaryContainer : Appearance.colors.colOnLayer1
            }
            StyledText {
                Layout.fillWidth: true
                text: nav.label
                elide: Text.ElideRight
                color: nav.toggled ? Appearance.colors.colOnSecondaryContainer : Appearance.colors.colOnLayer1
            }
            StyledText {
                Layout.rightMargin: 6
                text: nav.count
                font.pixelSize: Appearance.font.pixelSize.smaller
                color: Appearance.colors.colSubtext
            }
        }
    }
    // A page fades and rises into place.
    component Page: Item {
        id: sheet
        property bool shown
        anchors.fill: parent
        opacity: shown ? 1 : 0
        visible: opacity > 0
        enabled: shown
        Behavior on opacity { NumberAnimation { duration: 180 } }
        transform: Translate { y: (1 - sheet.opacity) * 14 }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: 8
        spacing: 8

        // ---------------- filters and pages
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 200
            radius: Appearance.rounding.normal
            color: Appearance.m3colors.m3surfaceContainerLow
            StyledFlickable {
                anchors.fill: parent
                anchors.margins: 10
                clip: true
                contentHeight: Math.max(height, side.implicitHeight)
                ColumnLayout {
                    id: side
                    width: parent.width
                    height: parent.height
                    spacing: 4
                    RowLayout {
                        Layout.margins: 8
                        spacing: 10
                        Image {
                            source: Shell.asset("devpit")
                            sourceSize: Qt.size(64, 64)
                            Layout.preferredWidth: 30
                            Layout.preferredHeight: 30
                        }
                        StyledText {
                            Layout.fillWidth: true
                            text: "devpit"
                            font { family: Appearance.font.family.title; pixelSize: Appearance.font.pixelSize.title }
                        }
                    }
                    Repeater {
                        model: root.filters
                        delegate: NavButton {
                            required property var modelData
                            glyph: modelData.icon
                            label: modelData.name
                            count: dev.rows.filter(r => dev.matches(r, modelData.key)).length || ""
                            toggled: root.page === "repos" && root.filter === modelData.key
                            onClicked: { root.filter = modelData.key; root.open("repos"); }
                        }
                    }
                    Item { Layout.fillHeight: true; Layout.minimumHeight: 8 }
                    StyledText {
                        Layout.leftMargin: 6
                        visible: dev.open.length > 0
                        text: Translation.tr("Open now")
                        font.pixelSize: Appearance.font.pixelSize.smaller
                        color: Appearance.colors.colPrimary
                    }
                    Repeater {
                        model: dev.open.slice(0, 3)
                        delegate: NavButton {
                            required property var modelData
                            glyph: modelData.state === "session" ? "bedtime" : "play_circle"
                            label: modelData.label
                            count: dev.sizeText(modelData.ram_mb ?? 0)
                            onClicked: { root.filter = "all"; root.open("repos"); repos.choose(modelData.path); }
                        }
                    }
                    Item { visible: dev.open.length > 0; implicitHeight: 6 }
                    Repeater {
                        model: [
                            { key: "models", icon: "neurology", name: Translation.tr("Models") },
                            { key: "chats", icon: "chat", name: Translation.tr("Chats") },
                            { key: "machine", icon: "monitor_heart", name: Translation.tr("Machine") },
                            { key: "disk", icon: "hard_drive", name: Translation.tr("Disk") },
                            { key: "settings", icon: "settings", name: Translation.tr("Settings") }
                        ]
                        delegate: NavButton {
                            required property var modelData
                            glyph: modelData.icon
                            label: modelData.name
                            count: modelData.key === "models" && dev.fetching !== "" ? dev.percent + "%" : ""
                            toggled: root.page === modelData.key
                            onClicked: root.open(modelData.key)
                        }
                    }
                }
            }
        }

        // ---------------- the page
        Item {
            id: pages
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            Page {
                shown: root.page === "repos"
                ReposPage {
                    id: repos
                    anchors.fill: parent
                    library: dev
                    filter: root.filter
                    onAsk: (title, body, yes, then) => root.confirm(title, body, yes, then)
                }
            }
            Page {
                shown: root.page === "models"
                ModelsPage { anchors.fill: parent; library: dev }
            }
            Page {
                shown: root.page === "chats"
                ChatsPage { anchors.fill: parent; library: dev; active: root.page === "chats" }
            }
            Page {
                shown: root.page === "machine"
                MachinePage { anchors.fill: parent; library: dev }
            }
            Page {
                shown: root.page === "disk"
                DiskPage { anchors.fill: parent; library: dev }
            }
            Page {
                shown: root.page === "settings"
                SettingsPage { anchors.fill: parent; library: dev }
            }

            // what just happened, or is happening
            Rectangle {
                readonly property string words: dev.said !== "" ? dev.said : dev.doing
                readonly property bool problem: dev.failed && dev.said !== ""
                anchors { bottom: parent.bottom; horizontalCenter: parent.horizontalCenter; bottomMargin: 12 }
                width: Math.min(parent.width - 24, note.implicitWidth + 36)
                height: note.implicitHeight + 20
                radius: Appearance.rounding.small
                color: Appearance.m3colors.m3surfaceContainerHighest
                border { width: problem ? 2 : 0; color: Appearance.colors.colError }
                opacity: words !== "" ? 1 : 0
                visible: opacity > 0
                Behavior on opacity { NumberAnimation { duration: 180 } }
                StyledText {
                    id: note
                    anchors.centerIn: parent
                    width: Math.min(implicitWidth, pages.width - 60)
                    text: parent.words
                    wrapMode: Text.Wrap
                    color: parent.problem ? Appearance.colors.colError : Appearance.colors.colOnLayer2
                }
                MouseArea { anchors.fill: parent; onClicked: dev.said = "" }
            }
        }
    }

    Confirm {
        id: ask
        anchors.fill: parent
        // keys stay with the question while it is up
        onShownChanged: shown ? forceActiveFocus() : repos.rest()
    }
}
