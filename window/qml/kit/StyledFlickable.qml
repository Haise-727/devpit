import QtQuick

Flickable {
    id: root
    boundsBehavior: Flickable.StopAtBounds
    flickDeceleration: 10000
    maximumFlickVelocity: 3500

    Rectangle { // how far down you are, shown only when there is more
        parent: root
        visible: root.contentHeight > root.height + 1
        anchors.right: parent.right
        anchors.rightMargin: -6
        width: 3
        radius: 2
        y: root.visibleArea.yPosition * root.height
        height: root.visibleArea.heightRatio * root.height
        color: Appearance.m3colors.m3outlineVariant
    }
}
