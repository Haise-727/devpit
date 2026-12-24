pragma Singleton
import QtQuick

// The icons, carried with the window so that it looks the same everywhere.
QtObject {
    readonly property FontLoader line: FontLoader { source: Qt.resolvedUrl("../../fonts/icons.ttf") }
    readonly property FontLoader solid: FontLoader { source: Qt.resolvedUrl("../../fonts/icons-filled.ttf") }
}
