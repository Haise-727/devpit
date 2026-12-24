import QtQuick
import QtQuick.Layouts
import "kit"

// One thing in a list: a symbol, its name, what is known about it, and buttons.
Rectangle {
    id: root
    property string glyph
    property string name
    property string about
    property bool marked: false
    default property alias buttons: end.data
    Layout.fillWidth: true
    implicitHeight: Math.max(50, row.implicitHeight + 12)
    radius: Appearance.rounding.small
    color: marked ? Appearance.colors.colSecondaryContainer : Appearance.colors.colLayer2

    RowLayout {
        id: row
        anchors { fill: parent; leftMargin: 14; rightMargin: 8 }
        spacing: 12
        MaterialSymbol {
            visible: root.glyph !== ""
            text: root.glyph
            iconSize: 20
            fill: root.marked ? 1 : 0
            color: Appearance.colors.colPrimary
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            StyledText { Layout.fillWidth: true; text: root.name; elide: Text.ElideMiddle; color: Appearance.colors.colOnLayer2 }
            StyledText {
                Layout.fillWidth: true
                visible: text !== ""
                text: root.about
                elide: Text.ElideRight
                color: Appearance.colors.colSubtext
                font.pixelSize: Appearance.font.pixelSize.smaller
            }
        }
        RowLayout { id: end; spacing: 6 }
    }
}
