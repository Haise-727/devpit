import QtQuick
import QtQuick.Effects
import QtQuick.Templates as T

// The button everything else is made from.
T.AbstractButton {
    id: root
    property bool toggled
    property real buttonRadius: Appearance.rounding.small
    property bool rippleEnabled: true
    property color colBackground: Qt.rgba(colBackgroundHover.r, colBackgroundHover.g, colBackgroundHover.b, 0)
    property color colBackgroundHover: Appearance.colors.colLayer1Hover
    property color colBackgroundToggled: Appearance.colors.colPrimary
    property color colBackgroundToggledHover: Appearance.colors.colPrimaryHover
    property color colRipple: Appearance.colors.colLayer1Active

    implicitWidth: implicitContentWidth + leftPadding + rightPadding
    implicitHeight: implicitContentHeight + topPadding + bottomPadding
    padding: 6
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    opacity: enabled ? 1 : 0.4

    HoverHandler { cursorShape: Qt.PointingHandCursor }
    onPressedChanged: if (pressed && rippleEnabled) { wave.cx = pressX; wave.cy = pressY; spread.restart(); }

    background: Rectangle {
        radius: root.buttonRadius
        color: root.toggled ? (root.hovered ? root.colBackgroundToggledHover : root.colBackgroundToggled)
             : root.hovered || root.down ? root.colBackgroundHover : root.colBackground
        Behavior on color { ColorAnimation { duration: 120 } }

        Item {
            anchors.fill: parent
            visible: wave.opacity > 0
            layer.enabled: visible
            layer.effect: RoundMask { maskSource: shape }
            Rectangle {
                id: wave
                property real cx
                property real cy
                property real reach: 0
                x: cx - reach
                y: cy - reach
                width: reach * 2
                height: reach * 2
                radius: reach
                color: root.colRipple
                opacity: 0
            }
            MaskShape { id: shape; radius: root.buttonRadius }
        }
        ParallelAnimation {
            id: spread
            NumberAnimation { target: wave; property: "reach"; from: 0; to: Math.hypot(root.width, root.height); duration: 500; easing.type: Easing.OutCubic }
            NumberAnimation { target: wave; property: "opacity"; from: 0.6; to: 0; duration: 600 }
        }
    }
}
