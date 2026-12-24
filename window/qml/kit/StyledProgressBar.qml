import QtQuick

Item {
    id: root
    property real value: 0
    implicitWidth: 120
    implicitHeight: 6
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Appearance.colors.colSecondaryContainer
    }
    Rectangle {
        height: parent.height
        width: Math.max(value > 0 ? height : 0, parent.width * Math.min(1, root.value))
        radius: height / 2
        color: Appearance.colors.colPrimary
        Behavior on width { NumberAnimation { duration: 250; easing.type: Easing.OutCubic } }
    }
}
