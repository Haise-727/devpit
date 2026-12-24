import QtQuick

Item {
    id: root
    implicitWidth: 120
    implicitHeight: 4
    clip: true
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Appearance.colors.colSecondaryContainer
    }
    Rectangle {
        id: part
        height: parent.height
        width: parent.width * 0.35
        radius: height / 2
        color: Appearance.colors.colPrimary
        NumberAnimation on x {
            running: root.visible
            loops: Animation.Infinite
            from: -part.width
            to: root.width
            duration: 1300
            easing.type: Easing.InOutQuad
        }
    }
}
