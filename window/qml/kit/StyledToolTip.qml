import QtQuick
import QtQuick.Templates as T

T.ToolTip {
    id: root
    visible: parent?.hovered ?? false
    delay: 500
    x: (parent.width - width) / 2
    y: -height - 6
    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    padding: 8
    verticalPadding: 5
    margins: 6
    contentItem: StyledText {
        text: root.text
        font.pixelSize: Appearance.font.pixelSize.smaller
        color: Appearance.colors.colOnLayer2
    }
    background: Rectangle {
        radius: Appearance.rounding.verysmall
        color: Appearance.m3colors.m3surfaceContainerHighest
    }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 } }
}
