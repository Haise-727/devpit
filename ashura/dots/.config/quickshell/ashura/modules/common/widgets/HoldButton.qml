import qs.modules.common
import qs.modules.common.functions
import qs.modules.common.widgets
import QtQuick
import QtQuick.Layouts

// A button that has to be held down, for things that cannot be taken back. The
// bar fills while it is held. Let go early and it drains at the same pace, and
// pressing again carries on from where the bar is. `ring` draws the same thing
// around a round, icon only button.
RippleButton {
    id: root
    property string materialIcon: "delete"
    property string mainText
    property int holdTime: 1000
    property real progress: 0
    property bool ring: false
    signal held

    implicitHeight: 36
    horizontalPadding: ring ? 0 : 10
    buttonRadius: Appearance.rounding.small
    colBackground: Appearance.colors.colLayer2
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
        visible: !root.ring && root.progress > 0
        radius: root.buttonRadius
        color: ColorUtils.transparentize(Appearance.colors.colError, 0.45)
    }

    CircularProgress {
        anchors.centerIn: parent
        visible: root.ring && root.progress > 0
        implicitSize: Math.min(root.width, root.height)
        lineWidth: 3
        gapAngle: 0
        value: root.progress
        enableAnimation: false
        colPrimary: Appearance.colors.colError
        colSecondary: "transparent"
    }

    contentItem: RowLayout {
        spacing: 8
        MaterialSymbol {
            text: root.materialIcon
            iconSize: Appearance.font.pixelSize.larger
            color: Appearance.colors.colOnLayer2
            Layout.fillWidth: root.ring
            horizontalAlignment: Text.AlignHCenter
        }
        StyledText {
            visible: !root.ring
            Layout.fillWidth: true
            elide: Text.ElideRight
            text: root.mainText
            font.pixelSize: Appearance.font.pixelSize.small
            color: Appearance.colors.colOnLayer2
        }
    }
}
