import QtQuick
import QtQuick.Layouts
import "kit"

// A card with a heading, the block every page is made from.
Rectangle {
    id: root
    property string title
    property string note
    default property alias content: body.data
    property alias tools: top.data
    Layout.fillWidth: true
    implicitHeight: column.implicitHeight + 28
    radius: Appearance.rounding.normal
    color: Appearance.m3colors.m3surfaceContainerLow

    ColumnLayout {
        id: column
        anchors { fill: parent; margins: 14 }
        spacing: 10
        RowLayout {
            visible: root.title !== ""
            spacing: 8
            StyledText {
                text: root.title
                font { family: Appearance.font.family.title; pixelSize: Appearance.font.pixelSize.larger }
            }
            StyledText {
                Layout.fillWidth: true
                text: root.note
                elide: Text.ElideRight
                color: Appearance.colors.colSubtext
                font.pixelSize: Appearance.font.pixelSize.smaller
            }
            RowLayout { id: top; spacing: 6 }
        }
        ColumnLayout { id: body; spacing: 6 }
    }
}
