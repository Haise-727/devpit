pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// The agents running now, and the local agent's chats by the place they belong
// to: your own space or a repo.
Sheet {
    id: root
    required property var library
    property bool active: false
    property string place: "" // a repo path; empty is your own space
    property var chats: null

    readonly property var places: [{ path: "", label: Translation.tr("Your own space") }]
        .concat(library.rows.filter(r => r.entry && !r.error).map(r => ({ path: r.path, label: r.label })))
    readonly property var placeArgs: place === "" ? ["--user"] : ["--repo", place]

    function load() {
        if (!active) return;
        chats = null;
        list.running = false;
        list.running = true;
    }
    function start(extra) {
        const where = place === "" ? Shell.home : place;
        const words = ["devpit", "agent", "start"].concat(place === "" ? ["--user"] : [place], extra);
        if (!Shell.terminal(words, where))
            library.tell(Translation.tr("No terminal found. Set TERMINAL to yours."), true);
    }
    onActiveChanged: load()
    onPlaceChanged: load()

    Process {
        id: list
        command: ["devpit", "chat", "list"].concat(root.placeArgs, ["--json"])
        stdout: StdioCollector {
            onStreamFinished: {
                const d = root.library.parse(text);
                root.chats = d?.chats ?? [];
                if (d?.error) root.library.tell(d.error, true);
            }
        }
    }

    Panel {
        title: Translation.tr("Running now")
        Repeater {
            model: root.library.agents
            delegate: Line {
                required property var modelData
                glyph: "smart_toy"
                name: modelData.command
                about: [root.library.short(modelData.cwd), modelData.state].filter(x => x).join("  ·  ")
                marked: modelData.state === "working"
            }
        }
        StyledText {
            visible: root.library.agents.length === 0
            text: Translation.tr("No coding agent is running")
            color: Appearance.colors.colSubtext
        }
    }

    Panel {
        title: Translation.tr("Chats")
        note: Translation.tr("with the local agent")
        tools: [
            RippleButtonWithIcon {
                materialIcon: "add"
                mainText: Translation.tr("New chat")
                onClicked: root.start([])
            }
        ]
        Flow {
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: root.places
                delegate: RippleButton {
                    id: chip
                    required property var modelData
                    implicitHeight: 32
                    horizontalPadding: 14
                    buttonRadius: height / 2
                    toggled: root.place === modelData.path
                    colBackground: Appearance.colors.colLayer2
                    onClicked: root.place = modelData.path
                    contentItem: StyledText {
                        text: chip.modelData.label
                        verticalAlignment: Text.AlignVCenter
                        color: chip.toggled ? Appearance.colors.colOnPrimary : Appearance.colors.colOnLayer2
                    }
                }
            }
        }
        Repeater {
            model: root.chats ?? []
            delegate: Line {
                required property var modelData
                glyph: "chat"
                name: modelData.title || modelData.id
                about: modelData.updated ? new Date(modelData.updated).toLocaleString(Qt.locale(), "d MMM, HH:mm") : ""
                RippleButtonWithIcon {
                    materialIcon: "play_arrow"
                    mainText: Translation.tr("Carry on")
                    onClicked: root.start(["--session", modelData.id])
                }
            }
        }
        StyledText {
            visible: root.chats === null || root.chats.length === 0
            text: root.chats === null ? Translation.tr("Looking…") : Translation.tr("No chats here yet")
            color: Appearance.colors.colSubtext
        }
    }
}
