pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// What is kept for one repo: notes, chats, what opening it starts, its web
// pages and what takes its disk space.
Rectangle {
    id: root
    required property var library
    property var repo: null
    property bool shown: false
    signal closed

    readonly property string path: repo?.path ?? ""
    readonly property var entry: repo?.entry ?? null
    property var note: null
    property var chats: null
    property var launch: []
    property var eaters: null

    radius: Appearance.rounding.normal
    color: Appearance.m3colors.m3surfaceContainer

    function load() {
        if (!shown || !path) return;
        note = chats = eaters = null;
        launch = [];
        for (const ask of [noteAsk, chatAsk, sizeAsk].concat(entry ? [appsAsk] : [])) {
            ask.running = false;
            ask.running = true;
        }
    }
    onShownChanged: load()
    onPathChanged: load()

    Ask {
        id: noteAsk
        words: ["note", "show", "--repo", root.path, "--json"]
        onAnswer: d => root.note = d
    }
    Ask { id: chatAsk; words: ["chat", "list", "--repo", root.path, "--json"]; onAnswer: d => root.chats = d.chats }
    Ask { id: appsAsk; words: ["apps", root.entry?.id ?? "", "--json"]; onAnswer: d => root.launch = d.launch }
    Ask {
        id: sizeAsk
        words: ["size", "--repo", root.path, "--json"]
        onAnswer: d => root.eaters = Object.values(d.sizes)[0] ?? null
    }
    component Ask: Process {
        id: ask
        property var words: []
        signal answer(var data)
        command: ["devpit"].concat(words)
        stdout: StdioCollector {
            onStreamFinished: {
                const d = root.library.parse(text);
                if (d && !d.error) ask.answer(d);
            }
        }
    }
    component Head: StyledText {
        Layout.topMargin: 10
        color: Appearance.colors.colPrimary
        font.pixelSize: Appearance.font.pixelSize.smaller
    }
    component Quiet: StyledText {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Appearance.colors.colSubtext
        font.pixelSize: Appearance.font.pixelSize.smaller
    }

    function addNote() {
        const text = noteField.text.trim();
        if (!text) return;
        // the leading space keeps a note that starts with a dash from being read as an option
        library.run(["note", "add", " " + text, "--repo", path], Translation.tr("Noting it…"), () => noteAsk.running = true);
        noteField.text = "";
    }
    function saveUrls() {
        const urls = urlField.text.split(/\s+/).filter(u => u && !u.startsWith("-"));
        library.run(["cockpit", "urls", entry.id].concat(urls, ["--json"]), Translation.tr("Saving the pages…"));
    }

    ColumnLayout {
        anchors { fill: parent; margins: 14 }
        spacing: 6
        RowLayout {
            StyledText {
                Layout.fillWidth: true
                text: root.repo?.label ?? ""
                elide: Text.ElideRight
                font { family: Appearance.font.family.title; pixelSize: Appearance.font.pixelSize.title }
            }
            RoundButton { glyph: "close"; onClicked: root.closed() }
        }
        StyledFlickable {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: column.implicitHeight
            ColumnLayout {
                id: column
                width: parent.width
                spacing: 5

                Head { text: Translation.tr("Notes") }
                RowLayout {
                    MaterialTextField {
                        id: noteField
                        Layout.fillWidth: true
                        placeholderText: Translation.tr("Add a note, then Enter")
                        onAccepted: root.addNote()
                    }
                }
                Quiet { visible: !!root.note?.pinned; text: root.note?.pinned ?? "" }
                Repeater {
                    model: (root.note?.entries ?? []).slice(0, 8)
                    delegate: StyledText {
                        required property string modelData
                        Layout.fillWidth: true
                        text: modelData
                        wrapMode: Text.Wrap
                        font.pixelSize: Appearance.font.pixelSize.smaller
                    }
                }
                Quiet { visible: root.note !== null && root.note.entries.length === 0; text: Translation.tr("No notes yet") }

                Head { text: Translation.tr("Chats with the local agent") }
                Repeater {
                    model: (root.chats ?? []).slice(0, 6)
                    delegate: Line {
                        required property var modelData
                        glyph: "chat"
                        name: modelData.title || modelData.id
                        RoundButton {
                            glyph: "play_arrow"
                            onClicked: Shell.terminal(["devpit", "agent", "start", root.path, "--session", modelData.id], root.path)
                            StyledToolTip { text: Translation.tr("Carry on with this chat") }
                        }
                    }
                }
                Quiet {
                    visible: root.chats === null || root.chats.length === 0
                    text: root.chats === null ? Translation.tr("Looking…") : Translation.tr("No chats here yet")
                }

                Head { visible: root.entry !== null; text: Translation.tr("Opening it starts") }
                Repeater {
                    model: root.entry ? root.launch : []
                    delegate: Quiet {
                        required property var modelData
                        text: modelData.app ?? modelData.cmd[0]
                        color: Appearance.colors.colOnLayer1
                    }
                }

                Head { visible: root.entry !== null; text: Translation.tr("Web pages to open with it") }
                MaterialTextField {
                    id: urlField
                    visible: root.entry !== null
                    Layout.fillWidth: true
                    placeholderText: Translation.tr("Addresses with spaces between, then Enter")
                    text: (root.entry?.urls ?? []).join(" ")
                    onAccepted: root.saveUrls()
                }

                Head { text: Translation.tr("On disk") }
                Quiet {
                    text: root.eaters ? root.library.sizeText(root.eaters.total_mb) : Translation.tr("Measuring…")
                    color: Appearance.colors.colOnLayer1
                }
                Repeater {
                    model: (root.eaters?.eaters ?? []).slice(0, 5)
                    delegate: Quiet {
                        required property var modelData
                        text: `${modelData.name}  ${root.library.sizeText(modelData.mb)}`
                    }
                }
            }
        }
    }
}
