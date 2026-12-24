pragma Singleton
import QtQuick
import Devpit

// How you like the window. Kept in ~/.config/devpit/window.json; a change made
// there by hand, or by another program, shows at once.
QtObject {
    id: root
    readonly property QtObject options: QtObject {
        property string textSize: Shell.setting("textSize")
        property string listSize: "normal"
        property string font: Shell.setting("font")
        property string titleFont: Shell.setting("titleFont")
        property string order: Shell.setting("order")
        property string theme: Shell.setting("theme")
        onTextSizeChanged: Shell.save("textSize", textSize)
        onOrderChanged: Shell.save("order", order)
        onThemeChanged: Shell.save("theme", theme)
    }
    readonly property Connections outside: Connections {
        target: Shell
        function onSettingChanged(key, value) { root.options[key] = value; }
    }
}
