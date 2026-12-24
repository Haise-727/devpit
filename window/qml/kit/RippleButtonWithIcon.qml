import QtQuick
import QtQuick.Layouts

RippleButton {
    id: root
    property string materialIcon
    property bool materialIconFill: true
    property string mainText
    property bool boxed: false // in a list row, and growing with it

    implicitHeight: boxed ? Appearance.box(35) : 35
    horizontalPadding: 10
    colBackground: Appearance.colors.colLayer2
    colBackgroundHover: Appearance.colors.colLayer2Hover

    contentItem: RowLayout {
        spacing: 8
        MaterialSymbol {
            text: root.materialIcon
            iconSize: root.boxed ? Appearance.boxText(Appearance.font.pixelSize.larger) : Appearance.font.pixelSize.larger
            fill: root.materialIconFill ? 1 : 0
            color: Appearance.colors.colOnLayer2
        }
        StyledText {
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: root.mainText
            font.pixelSize: root.boxed ? Appearance.boxText(Appearance.font.pixelSize.small) : Appearance.font.pixelSize.small
            color: Appearance.colors.colOnLayer2
        }
    }
}
