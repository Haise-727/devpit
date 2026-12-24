import QtQuick
import QtQuick.Layouts

// A button that has to be held down, for things that cannot be taken back. The
// bar fills while it is held. Let go early and it drains at the same pace, and
// pressing again carries on from where the bar is.
RippleButton {
    id: root
    property string materialIcon: "delete"
    property string mainText
    property int holdTime: 1000
    property bool boxed: false // in a list row, and growing with it
    property real progress: 0
    signal held

    implicitHeight: boxed ? Appearance.box(36) : 36
    horizontalPadding: 10
    colBackground: Appearance.colors.colLayer2
    colBackgroundHover: Appearance.colors.colLayer2Hover
    rippleEnabled: false

    onDownChanged: {
        fill.stop();
        drain.stop();
        if (down) {
            fill.from = progress;
            fill.duration = holdTime * (1 - progress);
            fill.start();
        } else if (progress > 0) {
            drain.from = progress;
            drain.duration = holdTime * progress;
            drain.start();
        }
    }
    onVisibleChanged: if (!visible) { fill.stop(); drain.stop(); progress = 0; }

    NumberAnimation {
        id: fill
        target: root
        property: "progress"
        to: 1
        onFinished: { root.progress = 0; root.held(); }
    }
    NumberAnimation { id: drain; target: root; property: "progress"; to: 0 }

    Rectangle {
        anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
        width: parent.width * root.progress
        visible: root.progress > 0
        radius: root.buttonRadius
        color: Qt.rgba(Appearance.colors.colError.r, Appearance.colors.colError.g, Appearance.colors.colError.b, 0.55)
    }

    contentItem: RowLayout {
        spacing: 8
        MaterialSymbol {
            text: root.materialIcon
            iconSize: root.boxed ? Appearance.boxText(Appearance.font.pixelSize.larger) : Appearance.font.pixelSize.larger
            color: Appearance.colors.colOnLayer2
        }
        StyledText {
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: root.mainText
            font.pixelSize: root.boxed ? Appearance.boxText(Appearance.font.pixelSize.small) : Appearance.font.pixelSize.small
            color: Appearance.colors.colOnLayer2
        }
    }
}
