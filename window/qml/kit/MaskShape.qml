import QtQuick

// The rounded shape something is cut to, used as a RoundMask's maskSource.
Item {
    property real radius
    anchors.fill: parent
    layer.enabled: true
    visible: false
    Rectangle {
        anchors.fill: parent
        radius: parent.radius
        color: "black"
    }
}
