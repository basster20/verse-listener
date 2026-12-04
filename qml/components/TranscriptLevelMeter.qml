import QtQuick

/*
 * VSL transcript header level meter.
 *
 * Geometry and behaviour:
 *   - six bars, bottom-aligned, 2 px apart, 32 px total width
 *   - bar heights 4, 6, 8, 10, 12, 14 px
 *   - 1 px corner radius, 100 ms ease-out colour/height/opacity transition
 *   - filled bar count = ceil(level * 6), at least one for any level above 0.01
 *   - a filled bar grows from 72% to 100% of its height with the level inside
 *     that bar; an unfilled bar sits at 55% height and 65% opacity
 *   - colours: bars 0-3 excellent, bar 4 mid, bar 5 poor; muted overrides all
 *
 * This is not an invented equaliser: every bar is driven by the one measured
 * input level the audio service already publishes, and the component has no
 * timer or animation loop of its own.
 */
Item {
    id: root

    objectName: "transcriptLevelMeter"

    // Measured 0..1 input level from the authoritative capture stream.
    property real level: 0
    // True only while the microphone is open and delivering audio.
    property bool listening: false
    // Microphone unavailable, failed, or input muted: no fabricated activity.
    property bool muted: false

    readonly property real bars: 6
    readonly property var heights: [4, 6, 8, 10, 12, 14]
    readonly property real gap: 2
    readonly property real barWidth: (width - gap * (bars - 1)) / bars
    readonly property real clampedLevel: Math.max(0, Math.min(level, 1))
    readonly property int filled: (!listening || muted || clampedLevel <= 0.01)
                                   ? 0
                                   : Math.max(1, Math.ceil(clampedLevel * bars))

    implicitWidth: 32
    implicitHeight: 14
    width: 32
    height: 14

    function barColor(index, active) {
        if (muted)
            return Design.meterMuted
        if (!active)
            return Design.meterIdle
        if (index < 4)
            return Design.meterExcellent
        if (index < 5)
            return Design.meterMid
        return Design.meterPoor
    }

    function barHeight(index, active) {
        if (!active)
            return heights[index] * 0.55
        const portion = muted || !listening
                        ? 0
                        : Math.max(0, clampedLevel - index / bars)
        const scaled = Math.min(1, portion * bars)
        return heights[index] * (0.72 + scaled * 0.28)
    }

    Repeater {
        model: 6

        Rectangle {
            required property int index

            readonly property bool active: index < root.filled

            // Bottom-aligned, exactly as the VSL flex row with
            // items-end: every bar's baseline is the same pixel.
            x: index * (root.barWidth + root.gap)
            y: root.implicitHeight - height
            width: root.barWidth
            height: root.barHeight(index, active)
            radius: 1
            color: root.barColor(index, active)
            opacity: active ? 1 : 0.65
            antialiasing: true

            Behavior on height {
                NumberAnimation { duration: 100; easing.type: Easing.OutQuad }
            }
            Behavior on color {
                ColorAnimation { duration: 100; easing.type: Easing.OutQuad }
            }
            Behavior on opacity {
                NumberAnimation { duration: 100; easing.type: Easing.OutQuad }
            }
        }
    }
}
