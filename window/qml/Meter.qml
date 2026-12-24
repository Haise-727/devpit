import QtQuick
import QtQuick.Layouts
import "kit"

// A name, its number and a bar for its share.
ColumnLayout {
    id: root
    property string name
    property string value
    property real share: 0
    Layout.fillWidth: true
    spacing: 4
    RowLayout {
        StyledText { Layout.fillWidth: true; text: root.name; elide: Text.ElideRight }
        StyledText { text: root.value; font.weight: Font.DemiBold }
    }
    StyledProgressBar { Layout.fillWidth: true; value: root.share }
}
