pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Devpit
import "kit"

// The chosen repo across the top and every repo under it, with a drawer of what
// is kept for the chosen one.
Item {
    id: root
    required property var library
    property string filter: "all"
    property string search: ""
    property bool searching: false
    property bool details: false
    property string selected: ""
    signal ask(string title, string body, string yes, var then)

    readonly property string order: Config.options.order
    readonly property var shown: {
        const want = search.toLowerCase();
        const list = library.rows.filter(r => library.matches(r, filter) && r.label.toLowerCase().includes(want));
        const weight = r => r.state === "open" ? 3 : r.state === "session" ? 2 : r.entry ? 1 : 0;
        if (order === "name") list.sort((a, b) => a.label.localeCompare(b.label));
        else if (order === "commit") list.sort((a, b) => (b.last_commit_at ?? 0) > (a.last_commit_at ?? 0) ? 1 : -1);
        else list.sort((a, b) => weight(b) - weight(a) || ((b.last_commit_at ?? 0) > (a.last_commit_at ?? 0) ? 1 : -1));
        return list;
    }
    readonly property var current: shown.find(r => r.path === selected) ?? shown[0] ?? null
    onCurrentChanged: if (!current) details = false

    // the keyboard rests here; typing brings the search box out
    function rest() { keyboard.forceActiveFocus(); }
    function look(text) {
        searching = true;
        field.forceActiveFocus();
        if (text) field.insert(field.cursorPosition, text);
    }
    function endSearch() {
        searching = false;
        field.text = "";
        rest();
    }
    function choose(path) {
        endSearch();
        selected = path;
        grid.reveal(path);
    }
    function step(by) {
        const at = shown.findIndex(r => r.path === current?.path) + by;
        if (at < 0 || at >= shown.length) return;
        selected = shown[at].path;
        grid.reveal(selected);
    }
    function toggleDetails() { if (current && !current.error) details = !details; }
    function startAgent() {
        if (current && !current.error) Shell.terminal(["devpit", "agent", "start", current.path], current.path);
    }
    function browse(event, typing) {
        const by = { [Qt.Key_Up]: -grid.columns, [Qt.Key_Down]: grid.columns,
                     [Qt.Key_Left]: -1, [Qt.Key_Right]: 1 }[event.key];
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) hero.primary();
        else if (by !== undefined && !(typing && Math.abs(by) === 1)) step(by);
        else return false;
        event.accepted = true;
        return true;
    }
    Item {
        id: keyboard
        focus: true
        Keys.onPressed: event => {
            if (root.browse(event, false)) return;
            const held = event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier);
            if (held || !/^[^\x00-\x20\x7f]$/.test(event.text)) return;
            root.look(event.text);
            event.accepted = true;
        }
    }
    Component.onCompleted: rest()

    ColumnLayout {
        anchors.fill: parent
        spacing: 8

        RepoHero {
            id: hero
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(implicitHeight, Math.min(root.height * 0.34, 300))
            visible: root.current !== null
            library: root.library
            repo: root.current
            onDetailsRequested: root.toggleDetails()
            onAsk: (title, body, yes, then) => root.ask(title, body, yes, then)
        }
        RepoGrid {
            id: grid
            Layout.fillWidth: true
            Layout.fillHeight: true
            visible: root.library.rows.length > 0
            library: root.library
            shown: root.shown
            selected: root.current?.path ?? ""
            onPicked: path => { root.selected = path; root.rest(); }
            onActivated: hero.primary()

            StyledText {
                anchors.centerIn: parent
                visible: root.library.rows.length > 0 && root.shown.length === 0
                color: Appearance.colors.colSubtext
                text: Translation.tr("Nothing here")
            }
        }
    }
    // search and order, over the banner
    RowLayout {
        anchors { right: parent.right; top: parent.top; margins: 12 }
        visible: root.library.rows.length > 0
        spacing: 6
        ToolbarTextField {
            id: field
            visible: root.searching
            implicitWidth: 220
            placeholderText: Translation.tr("Search")
            onTextChanged: root.search = text
            onActiveFocusChanged: if (!activeFocus && text === "") root.searching = false
            Keys.onPressed: event => root.browse(event, text !== "")
        }
        RoundButton {
            visible: !root.searching
            implicitWidth: 40
            implicitHeight: 40
            glyph: "search"
            colBackground: Appearance.m3colors.m3surfaceContainer
            colBackgroundHover: Appearance.m3colors.m3surfaceContainerHigh
            onClicked: root.look("")
            StyledToolTip { text: Translation.tr("Search: just type, or Ctrl+F") }
        }
        StyledComboBox {
            Layout.fillWidth: false
            glyph: "sort"
            colBackground: Appearance.m3colors.m3surfaceContainer
            colBackgroundHover: Appearance.m3colors.m3surfaceContainerHigh
            textRole: "name"
            model: [{ name: Translation.tr("Open first"), key: "active" },
                    { name: Translation.tr("By name"), key: "name" },
                    { name: Translation.tr("Last commit"), key: "commit" }]
            currentIndex: Math.max(0, ["active", "name", "commit"].indexOf(root.order))
            onActivated: index => Config.options.order = model[index].key
        }
    }
    ColumnLayout { // nothing to show yet
        anchors.centerIn: parent
        visible: root.library.loaded && root.library.rows.length === 0
        spacing: 10
        MaterialSymbol {
            Layout.alignment: Qt.AlignHCenter
            text: "folder"
            iconSize: 56
            color: Appearance.colors.colSubtext
        }
        StyledText {
            Layout.alignment: Qt.AlignHCenter
            color: Appearance.colors.colSubtext
            text: Translation.tr("No git repos found. Set where to look in the settings.")
        }
    }

    // ---------------- the drawer
    Rectangle {
        anchors.fill: parent
        radius: Appearance.rounding.normal
        color: Qt.rgba(0, 0, 0, 0.4)
        opacity: root.details ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        MouseArea { anchors.fill: parent; onClicked: { root.details = false; root.rest(); } }
    }
    Item {
        property real out: root.details ? 1 : 0
        width: 380
        height: parent.height
        x: parent.width + 8 - out * (width + 8)
        visible: out > 0
        enabled: root.details
        Behavior on out { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        RepoDetails {
            anchors.fill: parent
            library: root.library
            repo: root.current
            shown: root.details
            onClosed: { root.details = false; root.rest(); }
        }
    }
}
