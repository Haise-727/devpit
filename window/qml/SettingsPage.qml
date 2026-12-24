pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// How the window looks, where devpit looks for repos, and whether the programs
// it uses are there.
Sheet {
    id: root
    required property var library
    readonly property string configFile: Shell.home + "/.config/devpit/config.json"

    component Choice: RowLayout {
        id: choice
        property string label
        property alias options: array.options
        property alias currentValue: array.currentValue
        signal selected(var value)
        spacing: 12
        StyledText { Layout.preferredWidth: 90; text: choice.label }
        ConfigSelectionArray { id: array; onSelected: value => choice.selected(value) }
    }

    Panel {
        title: Translation.tr("Look")
        Choice {
            label: Translation.tr("Theme")
            currentValue: Config.options.theme
            options: [{ displayName: Translation.tr("Follow the desktop"), value: "auto" },
                      { displayName: Translation.tr("Dark"), value: "dark" },
                      { displayName: Translation.tr("Light"), value: "light" }]
            onSelected: value => Config.options.theme = value
        }
        Choice {
            label: Translation.tr("Text size")
            currentValue: Config.options.textSize
            options: [{ displayName: Translation.tr("Small"), value: "small" },
                      { displayName: Translation.tr("Normal"), value: "normal" },
                      { displayName: Translation.tr("Large"), value: "large" }]
            onSelected: value => Config.options.textSize = value
        }
    }

    Panel {
        title: Translation.tr("Repos and models")
        note: Translation.tr("folders to search and where models are kept")
        tools: [
            RippleButtonWithIcon {
                materialIcon: "open_in_new"
                mainText: Translation.tr("Edit the settings file")
                onClicked: Shell.execDetached(["xdg-open", root.configFile])
            }
        ]
        StyledText { text: root.library.short(root.configFile); color: Appearance.colors.colSubtext }
        StyledText {
            visible: !!root.library.models.store
            text: Translation.tr("Models are kept in %1").arg(root.library.short(root.library.models.store))
        }
    }

    Panel {
        title: Translation.tr("Doctor")
        note: Translation.tr("the programs devpit uses")
        Repeater {
            model: root.library.checks ?? []
            delegate: Line {
                required property var modelData
                glyph: modelData.found ? "check_circle" : modelData.needed ? "error" : "warning"
                marked: !modelData.found && modelData.needed
                name: modelData.name
                about: modelData.found ? modelData.about : [modelData.about, modelData.fix].filter(x => x).join("  ·  ")
                RoundButton {
                    visible: !modelData.found && !!modelData.fix
                    glyph: "content_copy"
                    onClicked: { Shell.copy(modelData.fix); root.library.tell(Translation.tr("Copied"), false); }
                }
            }
        }
    }
}
