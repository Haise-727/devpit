import QtQuick

// An icon by its name. `fill` above a half picks the solid drawing.
Text {
    property real iconSize: 16
    property real fill: 0
    font { family: (fill > 0.5 ? Icons.solid : Icons.line).name; pixelSize: iconSize }
    color: Appearance.colors.colOnLayer0
    renderType: Text.NativeRendering // the solid drawings overlap, which Qt's own renderer breaks up
    verticalAlignment: Text.AlignVCenter
}
