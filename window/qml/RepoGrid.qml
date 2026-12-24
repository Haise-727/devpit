pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// The repos as cards. The list is kept by path, so that filtering, sorting and
// searching move the cards around instead of redrawing them.
GridView {
    id: root
    required property var library
    property var shown: []
    property string selected: ""
    signal picked(string path)
    signal activated

    readonly property var byPath: {
        const map = {};
        for (const r of library.rows) map[r.path] = r;
        return map;
    }
    readonly property int columns: Math.max(1, Math.floor(width / 230))
    cellWidth: Math.floor(width / columns)
    cellHeight: 112
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    model: ListModel { id: keys }

    function sync() {
        const want = shown.map(r => r.path);
        for (let i = keys.count - 1; i >= 0; i--)
            if (!want.includes(keys.get(i).path)) keys.remove(i);
        want.forEach((path, at) => {
            let from = -1;
            for (let i = at; i < keys.count; i++)
                if (keys.get(i).path === path) { from = i; break; }
            if (from < 0) keys.insert(at, { path: path });
            else if (from !== at) keys.move(from, at, 1);
        });
    }
    function reveal(path) {
        const at = shown.findIndex(r => r.path === path);
        if (at >= 0) positionViewAtIndex(at, GridView.Contain);
    }
    onShownChanged: sync()
    Component.onCompleted: sync()

    populate: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 250 } }
    add: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 200 }
        NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 250; easing.type: Easing.OutCubic }
    }
    remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 150 } }
    displaced: Transition {
        NumberAnimation { properties: "x,y"; duration: 260; easing.type: Easing.OutCubic }
        NumberAnimation { properties: "opacity,scale"; to: 1; duration: 150 }
    }
    move: displaced

    delegate: Item {
        id: cell
        required property string path
        readonly property var repo: root.byPath[path] ?? null
        readonly property bool chosen: root.selected === path
        readonly property int changed: repo ? (repo.dirty ?? 0) + (repo.staged ?? 0) + (repo.untracked ?? 0) : 0
        width: root.cellWidth
        height: root.cellHeight

        Rectangle {
            anchors { fill: parent; margins: 4 }
            radius: Appearance.rounding.normal
            color: mouse.containsMouse ? Appearance.colors.colLayer3 : Appearance.colors.colLayer2
            border.width: cell.chosen ? 3 : 0
            border.color: Appearance.colors.colPrimary
            Behavior on color { ColorAnimation { duration: 120 } }

            ColumnLayout {
                anchors { fill: parent; margins: 14 }
                spacing: 2
                RowLayout {
                    spacing: 7
                    Rectangle { // open repos carry a dot, sleeping ones a ring
                        visible: cell.repo?.state === "open" || cell.repo?.state === "session"
                        width: 9
                        height: 9
                        radius: 5
                        color: cell.repo?.state === "open" ? Appearance.colors.colPrimary : "transparent"
                        border { width: 2; color: Appearance.colors.colPrimary }
                    }
                    StyledText {
                        Layout.fillWidth: true
                        text: cell.repo?.label ?? ""
                        elide: Text.ElideRight
                        font.pixelSize: Appearance.font.pixelSize.normal
                        color: Appearance.colors.colOnLayer2
                    }
                    MaterialSymbol {
                        visible: !!cell.repo?.entry
                        text: "rocket_launch"
                        iconSize: 16
                        color: Appearance.colors.colSubtext
                    }
                }
                StyledText {
                    Layout.fillWidth: true
                    text: cell.repo?.error ?? cell.repo?.branch ?? ""
                    elide: Text.ElideRight
                    font.pixelSize: Appearance.font.pixelSize.smaller
                    color: cell.repo?.error ? Appearance.colors.colError : Appearance.colors.colSubtext
                }
                Item { Layout.fillHeight: true }
                StyledText {
                    Layout.fillWidth: true
                    text: [cell.changed > 0 ? Translation.tr("%1 changed").arg(cell.changed) : "",
                           (cell.repo?.ahead ?? 0) > 0 ? Translation.tr("%1 to push").arg(cell.repo.ahead) : "",
                           (cell.repo?.behind ?? 0) > 0 ? Translation.tr("%1 behind").arg(cell.repo.behind) : ""]
                          .filter(x => x).join("  ·  ") || (cell.repo?.branch ? Translation.tr("clean") : "")
                    elide: Text.ElideRight
                    font.pixelSize: Appearance.font.pixelSize.smaller
                    color: cell.changed > 0 || (cell.repo?.ahead ?? 0) > 0 ? Appearance.colors.colPrimary : Appearance.colors.colSubtext
                }
            }
            MouseArea {
                id: mouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.picked(cell.path)
                onDoubleClicked: { root.picked(cell.path); root.activated(); }
            }
        }
    }
}
