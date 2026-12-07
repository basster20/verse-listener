import QtQuick
import QtQuick.Controls

/*
 * One scrollbar style for the whole VSL operator interface.
 *
 * Geometry:
 *   width 6 px, ``rounded-full`` thumb, NO track, 4 px inset at the top/right,
 *   thumb length max(24, ratio * (viewport - 8)), colour ``gray-400/50`` with
 *   ``gray-500/70`` on hover and while dragging, 150 ms transition, inherited
 *   corner clipping. The native scrollbar is hidden.
 *
 * Documented deviation: the VSL thumb fades in only while the scroll area
 * is hovered. VSL keeps the thumb visible at rest, because an operator who does
 * not hover a panel cannot discover that it scrolls; this is the N-1.11.0H
 * requirement and the reason the opacity binding below stays at 1.
 */
ScrollBar {
    id: root

    objectName: "vslScrollBar"

    hoverEnabled: true

    // VSL 6 px bar plus the 4 px inset on each side of the thumb.
    property int thickness: 6
    property int inset: 4

    readonly property bool isHorizontal: orientation === Qt.Horizontal
    readonly property bool dragging: pressed
    readonly property bool lit: hovered || active || pressed

    readonly property color fill: pressed ? Design.scrollThumbPress
                                 : lit ? Design.scrollThumbHover
                                 : Design.scrollThumb

    implicitWidth: isHorizontal ? 0 : thickness
    implicitHeight: isHorizontal ? thickness : 0
    policy: ScrollBar.AsNeeded
    minimumSize: 0.08

    visible: policy === ScrollBar.AlwaysOn
             || (policy === ScrollBar.AsNeeded && size < 1.0)

    contentItem: Item {
        id: gutter

        implicitWidth: root.isHorizontal ? 0 : root.thickness
        implicitHeight: root.isHorizontal ? root.thickness : 0

        // No track: the VSL bar is a bare thumb over the panel.
        Rectangle {
            id: thumb

            readonly property real length: Math.max(24,
                (root.isHorizontal ? gutter.width : gutter.height) * root.size)

            x: root.isHorizontal ? root.inset + root.visualPosition * (gutter.width - width - root.inset * 2)
                                 : 0
            y: root.isHorizontal ? 0
                                 : root.inset + root.visualPosition * (gutter.height - height - root.inset * 2)
            width: root.isHorizontal ? length : root.thickness
            height: root.isHorizontal ? root.thickness : length
            radius: Math.min(width, height) / 2
            color: root.fill
            opacity: root.enabled ? 1 : 0.4

            Behavior on color { ColorAnimation { duration: Design.motionBase; easing.type: Easing.OutCubic } }
        }
    }

    Accessible.role: Accessible.ScrollBar
}
