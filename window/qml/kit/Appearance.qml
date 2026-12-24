pragma Singleton
import QtQuick
import Devpit

// Colours, sizes and fonts. The colours come from Python: the desktop's own
// under Ashura (made from the wallpaper), else a calm set of devpit's.
QtObject {
    id: root
    readonly property var p: Shell.palette
    readonly property real textScale: ({ small: 0.9, large: 1.15 })[Config.options.textSize] ?? 1

    // the rows of the lists grow by the whole step, what is written in them by half
    readonly property real boxScale: ({ large: 1.25, huge: 1.5 })[Config.options.listSize] ?? 1
    function box(pixels) { return Math.round(pixels * boxScale); }
    function boxText(pixels) { return Math.round(pixels * (boxScale + 1) / 2); }

    // `share` of a, the rest b
    function mix(a, b, share) {
        const rest = 1 - share;
        return Qt.rgba(a.r * share + b.r * rest, a.g * share + b.g * rest, a.b * share + b.b * rest,
                       a.a * share + b.a * rest);
    }
    function size(pixels) { return Math.round(pixels * textScale); }

    readonly property QtObject m3colors: QtObject {
        readonly property color m3background: root.p.background
        readonly property color m3surfaceContainerLow: root.p.surface_container_low
        readonly property color m3surfaceContainer: root.p.surface_container
        readonly property color m3surfaceContainerHigh: root.p.surface_container_high
        readonly property color m3surfaceContainerHighest: root.p.surface_container_highest
        readonly property color m3outline: root.p.outline
        readonly property color m3outlineVariant: root.p.outline_variant
        readonly property color m3onPrimary: root.p.on_primary
    }
    readonly property QtObject colors: QtObject {
        readonly property color colSubtext: root.p.outline
        readonly property color colOnLayer0: root.p.on_background
        readonly property color colLayer1: root.p.surface_container_low
        readonly property color colOnLayer1: root.p.on_surface_variant
        readonly property color colLayer1Hover: root.mix(colLayer1, colOnLayer1, 0.92)
        readonly property color colLayer1Active: root.mix(colLayer1, colOnLayer1, 0.85)
        readonly property color colLayer2: root.p.surface_container
        readonly property color colOnLayer2: root.p.on_surface
        readonly property color colLayer2Hover: root.mix(colLayer2, colOnLayer2, 0.9)
        readonly property color colLayer3: root.p.surface_container_high
        readonly property color colPrimary: root.p.primary
        readonly property color colOnPrimary: root.p.on_primary
        readonly property color colPrimaryHover: root.mix(colPrimary, colLayer1Hover, 0.87)
        readonly property color colPrimaryActive: root.mix(colPrimary, colLayer1Active, 0.7)
        readonly property color colSecondaryContainer: root.p.secondary_container
        readonly property color colOnSecondaryContainer: root.p.on_secondary_container
        readonly property color colSecondaryContainerHover: root.mix(colSecondaryContainer, colOnSecondaryContainer, 0.9)
        readonly property color colSecondaryContainerActive: root.mix(colSecondaryContainer, colOnSecondaryContainer, 0.54)
        readonly property color colError: root.p.error
        readonly property color colOnError: root.p.on_error
    }
    readonly property QtObject rounding: QtObject {
        readonly property int unsharpen: 2
        readonly property int verysmall: 8
        readonly property int small: 12
        readonly property int normal: 17
        readonly property int large: 23
        readonly property int full: 9999
    }
    readonly property QtObject font: QtObject {
        readonly property QtObject family: QtObject {
            readonly property string main: Config.options.font || Shell.desktopFonts.main
            readonly property string title: Config.options.titleFont || Shell.desktopFonts.title
        }
        readonly property QtObject pixelSize: QtObject {
            readonly property int smallest: root.size(10)
            readonly property int smaller: root.size(12)
            readonly property int small: root.size(15)
            readonly property int normal: root.size(16)
            readonly property int larger: root.size(19)
            readonly property int huge: root.size(22)
            readonly property int title: root.size(22)
        }
    }
}
