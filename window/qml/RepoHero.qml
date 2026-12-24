pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// The chosen repo across the top: what it is, how it stands, and its buttons.
Rectangle {
    id: root
    property var repo: null
    required property var library
    signal detailsRequested
    signal ask(string title, string body, string yes, var then)

    readonly property var entry: repo?.entry ?? null
    readonly property string mode: repo?.state ?? "closed"
    readonly property int changed: repo ? (repo.dirty ?? 0) + (repo.staged ?? 0) + (repo.untracked ?? 0) : 0

    radius: Appearance.rounding.normal
    gradient: Gradient {
        orientation: Gradient.Horizontal
        GradientStop { position: 0; color: Appearance.m3colors.m3surfaceContainerLow }
        GradientStop { position: 1; color: Appearance.mix(Appearance.colors.colPrimary, Appearance.m3colors.m3surfaceContainerLow, 0.09) }
    }
    implicitHeight: words.implicitHeight + 40

    // closing with unsaved work is asked about first
    function close(flags, doing) {
        const id = entry.id, name = repo.label;
        library.run(["close", id].concat(flags, ["--json"]), doing, d => {
            if (!d || d.closed !== false) return;
            root.ask(Translation.tr("%1 is still open").arg(name),
                     Translation.tr("%1. Close anyway and lose unsaved work?").arg((d.left ?? []).slice(0, 3).join("; ")),
                     Translation.tr("Close anyway"),
                     () => root.library.run(["close", id].concat(flags, ["--force", "--json"]), doing));
        });
    }
    function primary() {
        if (!repo) return;
        if (!entry) library.run(["cockpit", "add", repo.path, "--json"], Translation.tr("Adding it…"));
        else library.run(["open", entry.id, "--json"], Translation.tr("Opening %1…").arg(repo.label));
    }

    // the words settle into place when another repo is chosen
    readonly property string path: repo?.path ?? ""
    onPathChanged: settle.restart()
    ParallelAnimation {
        id: settle
        NumberAnimation { target: words; property: "opacity"; from: 0; to: 1; duration: 220 }
        NumberAnimation { target: shift; property: "y"; from: 10; to: 0; duration: 280; easing.type: Easing.OutCubic }
    }

    component Chip: Rectangle {
        id: chip
        property string glyph
        property string label
        property bool strong: false
        implicitWidth: chipRow.implicitWidth + 20
        implicitHeight: 26
        radius: 13
        color: strong ? Appearance.colors.colSecondaryContainer : Appearance.colors.colLayer3
        RowLayout {
            id: chipRow
            anchors.centerIn: parent
            spacing: 5
            MaterialSymbol { text: chip.glyph; iconSize: 15; color: Appearance.colors.colOnLayer2 }
            StyledText { text: chip.label; font.pixelSize: Appearance.font.pixelSize.smaller; color: Appearance.colors.colOnLayer2 }
        }
    }
    component Act: RippleButton {
        id: act
        property string glyph
        property string tip
        implicitWidth: 42
        implicitHeight: 42
        buttonRadius: height / 2
        colBackground: Appearance.m3colors.m3surfaceContainerHigh
        contentItem: MaterialSymbol {
            horizontalAlignment: Text.AlignHCenter
            text: act.glyph
            iconSize: 20
            color: Appearance.colors.colOnLayer2
        }
        StyledToolTip { text: act.tip }
    }

    ColumnLayout {
        id: words
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 20 }
        spacing: 8
        transform: Translate { id: shift }
        visible: root.repo !== null

        StyledText {
            Layout.fillWidth: true
            Layout.rightMargin: 100
            text: root.repo?.label ?? ""
            elide: Text.ElideRight
            font { family: Appearance.font.family.title; pixelSize: Math.round(32 * Appearance.font.pixelSize.huge / 22); weight: Font.DemiBold }
        }
        StyledText {
            Layout.fillWidth: true
            text: [root.library.short(root.repo?.path), root.repo?.remote].filter(x => x).join("  ·  ")
            elide: Text.ElideRight
            color: Appearance.colors.colSubtext
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Chip { visible: !!root.repo?.branch; glyph: "code"; label: root.repo?.branch ?? "" }
            Chip { visible: !!root.repo?.error; glyph: "warning"; label: root.repo?.error ?? "" }
            Chip { visible: root.changed > 0; glyph: "edit"; strong: true; label: Translation.tr("%1 changed").arg(root.changed) }
            Chip { visible: (root.repo?.ahead ?? 0) > 0; glyph: "upload"; strong: true; label: Translation.tr("%1 to push").arg(root.repo?.ahead ?? 0) }
            Chip { visible: (root.repo?.behind ?? 0) > 0; glyph: "download"; label: Translation.tr("%1 behind").arg(root.repo?.behind ?? 0) }
            Chip { visible: (root.repo?.stashes ?? 0) > 0; glyph: "save"; label: Translation.tr("%1 stashed").arg(root.repo?.stashes ?? 0) }
            Chip { visible: root.mode === "open"; glyph: "play_circle"; strong: true; label: Translation.tr("open, %1").arg(root.library.sizeText(root.repo?.ram_mb ?? 0)) }
            Chip { visible: root.mode === "session"; glyph: "bedtime"; strong: true; label: Translation.tr("%1 in RAM").arg(root.library.sizeText(root.repo?.ram_mb ?? 0)) }
            Chip { visible: root.mode === "deep"; glyph: "save"; label: Translation.tr("on disk") }
        }
        StyledText {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.repo?.last_commit_subject ?? ""
            elide: Text.ElideRight
            color: Appearance.colors.colOnLayer1
        }
        RowLayout {
            Layout.topMargin: 4
            spacing: 10
            RippleButton {
                implicitWidth: root.entry ? 140 : 190
                implicitHeight: 44
                buttonRadius: height / 2
                enabled: !!root.repo && !root.repo.error
                colBackground: Appearance.colors.colPrimary
                colBackgroundHover: Appearance.colors.colPrimaryHover
                colRipple: Appearance.colors.colPrimaryActive
                onClicked: root.primary()
                contentItem: Item {
                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 6
                        MaterialSymbol {
                            text: root.entry ? "play_arrow" : "add"
                            fill: 1
                            iconSize: 24
                            color: Appearance.colors.colOnPrimary
                        }
                        StyledText {
                            text: !root.entry ? Translation.tr("Add to repo mode")
                                : root.mode === "session" ? Translation.tr("Wake")
                                : root.mode === "open" ? Translation.tr("Show") : Translation.tr("Open")
                            font.pixelSize: Appearance.font.pixelSize.normal
                            color: Appearance.colors.colOnPrimary
                        }
                    }
                }
            }
            Act {
                glyph: "chat"
                tip: Translation.tr("Start the local agent here (Ctrl+T)")
                enabled: !!root.repo && !root.repo.error
                onClicked: if (!Shell.terminal(["devpit", "agent", "start", root.repo.path], root.repo.path))
                    root.library.tell(Translation.tr("No terminal found. Set TERMINAL to yours."), true)
            }
            Act { glyph: "notes"; tip: Translation.tr("Notes, chats and more (Ctrl+O)"); onClicked: root.detailsRequested() }
            Act { glyph: "folder_open"; tip: Translation.tr("Open the folder"); onClicked: Shell.execDetached(["xdg-open", root.repo.path]) }
            Act {
                visible: root.mode === "open" && root.library.sessionCache
                glyph: "bedtime"
                tip: Translation.tr("Session cache: stays in compressed RAM, back at once")
                onClicked: root.close(["--session"], Translation.tr("Putting it to sleep…"))
            }
            Act {
                visible: root.mode === "open" || root.mode === "session"
                glyph: "save"
                tip: Translation.tr("Deep cache: saved to disk, uses no RAM")
                onClicked: root.close(["--deep"], Translation.tr("Saving it to disk…"))
            }
            Act {
                visible: root.mode === "open" || root.mode === "session"
                objectName: "close"
                glyph: "close"
                tip: Translation.tr("Close its windows and programs")
                onClicked: root.close([], Translation.tr("Closing…"))
            }
            HoldButton {
                objectName: "remove"
                visible: root.entry !== null
                implicitHeight: 42
                implicitWidth: 120
                buttonRadius: 21
                holdTime: 1400
                materialIcon: "delete_forever"
                mainText: Translation.tr("Remove")
                onHeld: root.close(["--forget", "--yes"], Translation.tr("Removing it from repo mode…"))
                StyledToolTip { text: Translation.tr("Hold to remove from repo mode. Your code is not touched.") }
            }
        }
    }
}
