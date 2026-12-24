import QtQuick

// Shows on or off. The row it sits in is what gets pressed.
Item {
    id: root
    property bool checked
    implicitWidth: 39
    implicitHeight: 24

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: root.checked ? Appearance.colors.colPrimary : Appearance.m3colors.m3surfaceContainerHighest
        border { width: 2; color: root.checked ? Appearance.colors.colPrimary : Appearance.m3colors.m3outline }
        Behavior on color { ColorAnimation { duration: 150 } }
    }
    Rectangle {
        width: root.checked ? 18 : 12
        height: width
        radius: width / 2
        anchors.verticalCenter: parent.verticalCenter
        x: root.checked ? root.width - width - 3 : 6
        color: root.checked ? Appearance.colors.colOnPrimary : Appearance.m3colors.m3outline
        Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: 150 } }
    }
}
