pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// How much disk each repo takes, the biggest first, and what in it takes it.
Sheet {
    id: root
    required property var library
    property string unfolded: ""

    readonly property var list: Object.values(library.sizes ?? {}).sort((a, b) => b.total_mb - a.total_mb)
    readonly property real most: list.length ? Math.max(1, list[0].total_mb) : 1
    readonly property real total: list.reduce((sum, r) => sum + r.total_mb, 0)
    readonly property real free: list.reduce((sum, r) => sum + r.reclaimable_mb, 0)

    Panel {
        title: Translation.tr("Disk")
        note: root.library.sizes === null ? ""
              : Translation.tr("%1 in %2 repos, %3 can be rebuilt").arg(root.library.sizeText(root.total))
                    .arg(root.list.length).arg(root.library.sizeText(root.free))
        tools: [
            RippleButtonWithIcon {
                materialIcon: "refresh"
                mainText: root.library.measuring ? Translation.tr("Measuring…") : Translation.tr("Measure again")
                enabled: !root.library.measuring
                onClicked: root.library.measure(true)
            }
        ]
        StyledIndeterminateProgressBar { Layout.fillWidth: true; visible: root.library.measuring }
        Repeater {
            model: root.list
            delegate: Rectangle {
                id: repo
                required property var modelData
                readonly property bool wide: root.unfolded === modelData.path
                Layout.fillWidth: true
                implicitHeight: body.implicitHeight + 20
                radius: Appearance.rounding.small
                color: mouse.containsMouse ? Appearance.colors.colLayer3 : Appearance.colors.colLayer2

                MouseArea {
                    id: mouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.unfolded = repo.wide ? "" : repo.modelData.path
                }
                ColumnLayout {
                    id: body
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
                    spacing: 6
                    RowLayout {
                        StyledText {
                            Layout.fillWidth: true
                            text: repo.modelData.path.split("/").pop()
                            elide: Text.ElideRight
                        }
                        StyledText {
                            visible: repo.modelData.reclaimable_mb > 0
                            text: Translation.tr("%1 can be rebuilt").arg(root.library.sizeText(repo.modelData.reclaimable_mb))
                            color: Appearance.colors.colSubtext
                            font.pixelSize: Appearance.font.pixelSize.smaller
                        }
                        StyledText {
                            Layout.preferredWidth: 80
                            horizontalAlignment: Text.AlignRight
                            text: root.library.sizeText(repo.modelData.total_mb)
                            font.weight: Font.DemiBold
                        }
                        MaterialSymbol { text: repo.wide ? "expand_less" : "expand_more"; iconSize: 18 }
                    }
                    StyledProgressBar { Layout.fillWidth: true; value: repo.modelData.total_mb / root.most }
                    Repeater {
                        model: repo.wide ? repo.modelData.eaters : []
                        delegate: RowLayout {
                            required property var modelData
                            StyledText {
                                Layout.fillWidth: true
                                text: modelData.name + (modelData.known ? "  ·  " + Translation.tr("can be rebuilt") : "")
                                color: Appearance.colors.colSubtext
                                font.pixelSize: Appearance.font.pixelSize.smaller
                            }
                            StyledText {
                                text: root.library.sizeText(modelData.mb)
                                color: Appearance.colors.colSubtext
                                font.pixelSize: Appearance.font.pixelSize.smaller
                            }
                        }
                    }
                }
            }
        }
    }
}
