import QtQuick
import QtQuick.Layouts

// One choice out of a few, side by side.
Flow {
    id: root
    property var options: []
    property var currentValue
    signal selected(var value)
    Layout.fillWidth: true
    spacing: 2

    Repeater {
        model: root.options
        delegate: RippleButton {
            id: segment
            required property var modelData
            required property int index
            toggled: root.currentValue === modelData.value
            implicitHeight: 36
            horizontalPadding: 14
            buttonRadius: toggled ? height / 2 : Appearance.rounding.verysmall
            colBackground: Appearance.colors.colSecondaryContainer
            colBackgroundHover: Appearance.colors.colSecondaryContainerHover
            onClicked: root.selected(modelData.value)
            contentItem: Row {
                spacing: 6
                MaterialSymbol {
                    visible: text !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    text: segment.modelData.icon ?? ""
                    iconSize: 18
                    color: label.color
                }
                StyledText {
                    id: label
                    anchors.verticalCenter: parent.verticalCenter
                    text: segment.modelData.displayName
                    color: segment.toggled ? Appearance.colors.colOnPrimary : Appearance.colors.colOnSecondaryContainer
                }
            }
        }
    }
}
