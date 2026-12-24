pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// What runs on the machine for your work: containers, listening ports, Python
// environments and failed services.
Sheet {
    id: root
    required property var library
    readonly property var machine: library.machine
    readonly property var docker: machine?.docker ?? null

    function act(action, target, doing) {
        library.run(["do", action].concat(target ? [target] : [], ["--yes", "--json"]), doing, d => {
            if (d && d.ok === false) library.tell(d.error ?? d.output, true);
        });
    }

    StyledText {
        visible: root.machine === null
        text: Translation.tr("Looking…")
        color: Appearance.colors.colSubtext
    }

    Panel {
        visible: !!root.docker?.available
        title: Translation.tr("Containers")
        note: root.docker ? Translation.tr("%1 running, %2 stopped").arg(root.docker.running).arg(root.docker.stopped) : ""
        tools: [
            HoldButton {
                implicitWidth: 150
                holdTime: 1600
                materialIcon: "delete"
                mainText: Translation.tr("Clean up")
                onHeld: root.act("docker.prune", "", Translation.tr("Cleaning up Docker…"))
                StyledToolTip { text: Translation.tr("Hold to remove stopped containers, unused images and networks") }
            }
        ]
        Repeater {
            model: root.docker?.containers ?? []
            delegate: Line {
                id: box
                required property var modelData
                readonly property bool up: modelData.state === "running"
                glyph: "deployed_code"
                marked: up
                name: modelData.name
                about: [modelData.image, modelData.status, modelData.ports].filter(x => x).join("  ·  ")
                RoundButton {
                    glyph: box.up ? "stop" : "play_arrow"
                    onClicked: root.act(box.up ? "container.stop" : "container.start", box.modelData.name, Translation.tr("Working…"))
                    StyledToolTip { text: box.up ? Translation.tr("Stop") : Translation.tr("Start") }
                }
                RoundButton {
                    visible: box.up
                    glyph: "restart_alt"
                    onClicked: root.act("container.restart", box.modelData.name, Translation.tr("Restarting…"))
                    StyledToolTip { text: Translation.tr("Restart") }
                }
                HoldButton {
                    implicitWidth: 122
                    mainText: Translation.tr("Remove")
                    onHeld: root.act("container.remove", box.modelData.name, Translation.tr("Removing…"))
                    StyledToolTip { text: Translation.tr("Hold to delete the container. Named volumes are kept.") }
                }
            }
        }
        Repeater {
            model: Object.entries(root.docker?.usage ?? {})
            delegate: RowLayout {
                required property var modelData
                StyledText {
                    Layout.fillWidth: true
                    text: modelData[0].replace(/_/g, " ")
                    color: Appearance.colors.colSubtext
                    font.pixelSize: Appearance.font.pixelSize.smaller
                }
                StyledText {
                    text: Translation.tr("%1, %2 can be freed").arg(modelData[1].size).arg(modelData[1].reclaimable)
                    color: Appearance.colors.colSubtext
                    font.pixelSize: Appearance.font.pixelSize.smaller
                }
            }
        }
    }

    Panel {
        visible: root.machine !== null
        title: Translation.tr("Listening ports")
        Repeater {
            model: (root.machine?.ports ?? []).filter(p => !p.noise)
            delegate: Line {
                id: port
                required property var modelData
                glyph: "lan"
                name: `${modelData.port}  ${modelData.proc ?? ""}`
                about: modelData.loopback ? Translation.tr("only this machine") : Translation.tr("open to the network")
                HoldButton {
                    visible: !!port.modelData.pid
                    implicitWidth: 90
                    materialIcon: "stop"
                    mainText: Translation.tr("Stop")
                    onHeld: root.act("port.kill", String(port.modelData.port), Translation.tr("Stopping it…"))
                    StyledToolTip { text: Translation.tr("Hold to end the program listening here") }
                }
            }
        }
        StyledText {
            visible: (root.machine?.ports ?? []).filter(p => !p.noise).length === 0
            text: Translation.tr("Nothing is listening")
            color: Appearance.colors.colSubtext
        }
    }

    Panel {
        visible: (root.machine?.venvs?.length ?? 0) > 0
        title: Translation.tr("Python environments")
        Repeater {
            model: root.machine?.venvs ?? []
            delegate: Line {
                id: venv
                required property var modelData
                glyph: "terminal"
                name: root.library.short(modelData.path)
                about: [root.library.sizeText(modelData.mb),
                        modelData.python ? `Python ${modelData.python}` : "",
                        modelData.orphaned ? Translation.tr("its project is gone") : "",
                        modelData.stale ? Translation.tr("unused for %1 days").arg(modelData.stale_days) : ""].filter(x => x).join("  ·  ")
                HoldButton {
                    implicitWidth: 122
                    holdTime: 1600
                    mainText: Translation.tr("Delete")
                    onHeld: root.act("venv.remove", venv.modelData.path, Translation.tr("Deleting it…"))
                    StyledToolTip { text: Translation.tr("Hold to delete this environment's folder") }
                }
            }
        }
    }

    Panel {
        visible: (root.machine?.units_failed?.length ?? 0) > 0
        title: Translation.tr("Failed services")
        Repeater {
            model: root.machine?.units_failed ?? []
            delegate: Line {
                required property var modelData
                glyph: "error"
                name: modelData.unit ?? modelData.name ?? String(modelData)
                about: modelData.description ?? modelData.scope ?? ""
            }
        }
    }
}
