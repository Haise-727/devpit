import QtQuick
import QtQuick.Layouts
import "kit"

// A page that scrolls: panels one under another.
StyledFlickable {
    id: root
    default property alias content: column.data
    clip: true
    contentHeight: column.implicitHeight
    ColumnLayout {
        id: column
        width: root.width
        spacing: 8
    }
}
