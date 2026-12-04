import QtQuick

/*
 * VSL input-level meter: sixteen 4 px segments with 3 px gaps.
 * It reads the same live capture level as the rest of VSL; it is not an
 * animation. The three status colours are VSL's measured tokens.
 */
Row {
    id: root

    property real level: 0
    property bool active: true
    readonly property int segments: 16
    readonly property int filled: {
        const value = Math.max(0, Math.min(1, Number(root.level) || 0))
        return value <= 0.01 ? 0 : Math.max(1, Math.round(value * root.segments))
    }

    spacing: 3

    Repeater {
        model: root.segments

        Rectangle {
            required property int index
            width: 4
            height: 16
            radius: 1
            color: index >= root.filled || !root.active
                   ? Design.surface3
                   : index >= 14 ? "#ff383c"
                   : index >= 11 ? "#ffc300"
                   : "#00ec66"
        }
    }
}
