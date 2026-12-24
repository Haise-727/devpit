import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T

T.ComboBox {
    id: root
    property string glyph: "" // set: a round button holding it, in place of the words
    property color colBackground: Appearance.colors.colSecondaryContainer
    property color colBackgroundHover: Appearance.colors.colSecondaryContainerHover
    Layout.fillWidth: true
    implicitWidth: glyph ? 40 : 200
    implicitHeight: 40
    leftPadding: glyph ? 0 : 14
    rightPadding: glyph ? 0 : 34
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    opacity: enabled ? 1 : 0.4

    HoverHandler { cursorShape: Qt.PointingHandCursor }

    background: Rectangle {
        radius: Appearance.rounding.full
        color: root.hovered ? root.colBackgroundHover : root.colBackground
        Behavior on color { ColorAnimation { duration: 120 } }
    }
    contentItem: StyledText {
        visible: !root.glyph
        text: root.displayText
        elide: Text.ElideRight
        color: Appearance.colors.colOnSecondaryContainer
    }
    indicator: MaterialSymbol {
        x: root.glyph ? (root.width - width) / 2 : root.width - width - 12
        y: (root.height - height) / 2
        text: root.glyph || "expand_more"
        iconSize: root.glyph ? 20 : 18
        color: root.glyph ? Appearance.colors.colOnLayer2 : Appearance.colors.colOnSecondaryContainer
        rotation: !root.glyph && root.popup.visible ? 180 : 0
    }
    delegate: T.ItemDelegate {
        id: choice
        required property int index
        width: ListView.view.width
        implicitHeight: 34
        leftPadding: 10
        hoverEnabled: true
        contentItem: StyledText {
            text: root.textAt(choice.index)
            elide: Text.ElideRight
            color: root.currentIndex === choice.index ? Appearance.colors.colOnPrimary : Appearance.colors.colOnLayer2
        }
        background: Rectangle {
            radius: Appearance.rounding.verysmall
            color: root.currentIndex === choice.index ? Appearance.colors.colPrimary
                 : choice.hovered ? Appearance.colors.colLayer2Hover : "transparent"
        }
    }
    popup: T.Popup {
        x: root.glyph ? root.width - width : 0
        y: root.height + 4
        width: root.glyph ? 180 : root.width
        height: Math.min(contentItem.implicitHeight + 12, 320)
        padding: 6
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
        }
        background: Rectangle {
            radius: Appearance.rounding.small
            color: Appearance.m3colors.m3surfaceContainerHigh
            border { width: 1; color: Appearance.m3colors.m3outlineVariant }
        }
    }
}
