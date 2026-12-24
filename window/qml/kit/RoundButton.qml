import QtQuick

// A round button holding one icon.
RippleButton {
    id: root
    property string glyph
    property real glyphSize: 20
    property bool filled: false
    property bool boxed: false // in a list row, and growing with it
    property color glyphColor: Appearance.colors.colOnLayer1

    implicitWidth: boxed ? Appearance.box(34) : 34
    implicitHeight: implicitWidth
    buttonRadius: Appearance.rounding.full
    contentItem: MaterialSymbol {
        horizontalAlignment: Text.AlignHCenter
        text: root.glyph
        iconSize: root.boxed ? Appearance.boxText(root.glyphSize) : root.glyphSize
        fill: root.filled ? 1 : 0
        color: root.glyphColor
    }
}
