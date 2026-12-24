import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// Asks before something that cannot be taken back.
Item {
    id: root
    property bool shown: false
    property string title
    property string body
    property string yes
    property var then: null

    function open(title, body, yes, then) {
        root.title = title;
        root.body = body;
        root.yes = yes;
        root.then = then;
        root.shown = true;
    }
    visible: fade.opacity > 0

    Rectangle {
        id: fade
        anchors.fill: parent
        color: Qt.rgba(0, 0, 0, 0.5)
        opacity: root.shown ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        MouseArea { anchors.fill: parent; hoverEnabled: true; onClicked: root.shown = false }
    }
    Rectangle {
        anchors.centerIn: parent
        width: Math.min(440, parent.width - 60)
        height: column.implicitHeight + 40
        radius: Appearance.rounding.normal
        color: Appearance.m3colors.m3surfaceContainerHigh
        opacity: fade.opacity
        scale: 0.96 + 0.04 * fade.opacity
        MouseArea { anchors.fill: parent }
        ColumnLayout {
            id: column
            anchors { fill: parent; margins: 20 }
            spacing: 12
            StyledText {
                Layout.fillWidth: true
                text: root.title
                wrapMode: Text.Wrap
                font { family: Appearance.font.family.title; pixelSize: Appearance.font.pixelSize.larger }
            }
            StyledText { Layout.fillWidth: true; text: root.body; wrapMode: Text.Wrap; color: Appearance.colors.colSubtext }
            RowLayout {
                Layout.topMargin: 6
                Item { Layout.fillWidth: true }
                RippleButtonWithIcon {
                    materialIcon: "close"
                    mainText: Translation.tr("Cancel")
                    onClicked: root.shown = false
                }
                HoldButton {
                    objectName: "confirm"
                    implicitWidth: 190
                    materialIcon: "warning"
                    mainText: root.yes
                    onHeld: { root.shown = false; root.then(); }
                    StyledToolTip { text: Translation.tr("Hold to confirm") }
                }
            }
        }
    }
}
