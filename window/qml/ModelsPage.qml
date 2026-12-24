pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// The local models: what the server holds, which model answers by default, and
// adding or removing them.
Sheet {
    id: root
    required property var library
    readonly property var server: library.server
    readonly property var list: library.models.models ?? []
    readonly property var gpu: server.gpu ?? null

    function chat(name) {
        if (!Shell.terminal(["devpit", "agent", "start", "--user", "--model", name], Shell.home))
            library.tell(Translation.tr("No terminal found. Set TERMINAL to yours."), true);
    }
    function add() {
        const repo = field.text.trim();
        if (!repo || repo.startsWith("-")) return;
        library.fetch(repo);
        field.text = "";
    }

    Panel {
        title: Translation.tr("Model server")
        note: !root.server.url ? "" : root.server.running
              ? Translation.tr("running at %1").arg(root.server.url) : Translation.tr("stopped")
        tools: [
            RippleButtonWithIcon {
                visible: !root.server.running
                materialIcon: "play_arrow"
                mainText: Translation.tr("Start")
                onClicked: root.library.run(["server", "start", "--json"], Translation.tr("Starting the server…"))
            },
            RippleButtonWithIcon {
                visible: !!root.server.running && (root.server.loaded?.length ?? 0) > 0
                materialIcon: "eject"
                mainText: Translation.tr("Unload")
                onClicked: root.library.run(["server", "unload", "--json"], Translation.tr("Freeing the memory…"))
            },
            RippleButtonWithIcon {
                visible: !!root.server.running
                materialIcon: "stop"
                mainText: Translation.tr("Stop")
                onClicked: root.library.run(["server", "stop", "--json"], Translation.tr("Stopping the server…"))
            }
        ]
        StyledText {
            Layout.fillWidth: true
            visible: !!root.server.running
            text: (root.server.loaded?.length ?? 0) > 0
                  ? Translation.tr("%1 is loaded and holds %2 GB").arg(root.server.loaded.join(", ")).arg(root.server.memory_gb)
                  : Translation.tr("Nothing is loaded. A model loads when something asks it.")
            wrapMode: Text.Wrap
        }
        RowLayout {
            spacing: 24
            Meter {
                visible: root.gpu !== null
                name: Translation.tr("GPU memory")
                value: root.gpu ? `${(root.gpu.used_mib / 1024).toFixed(1)} / ${(root.gpu.total_mib / 1024).toFixed(1)} GB, ${root.gpu.temp_c}°C` : ""
                share: root.gpu ? root.gpu.used_mib / root.gpu.total_mib : 0
            }
            Meter {
                name: Translation.tr("RAM")
                value: root.server.ram_total_gb
                       ? `${(root.server.ram_total_gb - root.server.ram_free_gb).toFixed(1)} / ${root.server.ram_total_gb} GB` : ""
                share: root.server.ram_total_gb ? 1 - root.server.ram_free_gb / root.server.ram_total_gb : 0
            }
        }
        RowLayout {
            Layout.topMargin: 4
            spacing: 12
            StyledText { text: Translation.tr("Thinking") }
            ConfigSelectionArray {
                currentValue: root.library.speed
                options: [{ displayName: Translation.tr("Fast"), value: "fast" },
                          { displayName: Translation.tr("Balanced"), value: "balanced" },
                          { displayName: Translation.tr("Best"), value: "best" }]
                onSelected: value => root.library.run(["speed", value, "--json"], Translation.tr("Saving…"))
            }
            StyledText {
                text: ({ fast: Translation.tr("answers without thinking first"),
                         balanced: Translation.tr("thinks a little first"),
                         best: Translation.tr("thinks as long as it likes") })[root.library.speed] ?? ""
                color: Appearance.colors.colSubtext
                font.pixelSize: Appearance.font.pixelSize.smaller
            }
        }
        RippleButton {
            Layout.fillWidth: true
            implicitHeight: 40
            onClicked: root.library.run(["server", root.server.at_login ? "disable" : "enable", "--json"], Translation.tr("Saving…"))
            contentItem: RowLayout {
                StyledText { Layout.fillWidth: true; Layout.leftMargin: 4; text: Translation.tr("Start the server when you log in") }
                StyledSwitch { checked: !!root.server.at_login }
            }
        }
    }

    Panel {
        title: Translation.tr("Models")
        note: root.library.models.store ? Translation.tr("kept in %1").arg(root.library.short(root.library.models.store)) : ""
        Repeater {
            model: root.list
            delegate: Line {
                id: line
                required property var modelData
                readonly property bool isDefault: modelData.name === root.library.models.default
                readonly property bool loaded: (root.server.loaded ?? []).includes(modelData.name)
                glyph: "neurology"
                marked: isDefault
                name: modelData.name
                about: [Translation.tr("%1 GB").arg(modelData.gb),
                        isDefault ? Translation.tr("default") : "",
                        loaded ? Translation.tr("loaded") : "",
                        modelData.mmproj ? Translation.tr("sees pictures") : ""].filter(x => x).join("  ·  ")
                RippleButtonWithIcon {
                    visible: !line.isDefault
                    materialIcon: "check_circle"
                    mainText: Translation.tr("Make default")
                    onClicked: root.library.run(["model", "use", line.modelData.name, "--json"], Translation.tr("Saving…"))
                }
                RippleButtonWithIcon {
                    materialIcon: "chat"
                    mainText: Translation.tr("Chat")
                    onClicked: root.chat(line.modelData.name)
                }
                HoldButton {
                    implicitWidth: 112
                    holdTime: 1600
                    mainText: Translation.tr("Delete")
                    onHeld: root.library.run(["model", "remove", line.modelData.name, "--yes", "--json"], Translation.tr("Deleting it…"))
                    StyledToolTip { text: Translation.tr("Hold to delete its files from disk") }
                }
            }
        }
        StyledText {
            visible: root.list.length === 0
            text: Translation.tr("No models yet")
            color: Appearance.colors.colSubtext
        }
    }

    Panel {
        title: Translation.tr("Add a model")
        note: Translation.tr("a GGUF repo on Hugging Face, as owner/name")
        RowLayout {
            visible: root.library.fetching === ""
            spacing: 8
            MaterialTextField {
                id: field
                Layout.fillWidth: true
                placeholderText: "owner/model-GGUF"
                onAccepted: root.add()
            }
            RippleButtonWithIcon {
                materialIcon: "download"
                mainText: Translation.tr("Download")
                enabled: field.text.trim() !== ""
                onClicked: root.add()
            }
        }
        Meter {
            visible: root.library.fetching !== ""
            name: Translation.tr("Downloading %1").arg(root.library.fetching)
            value: root.library.percent + "%"
            share: root.library.percent / 100
        }
    }
}
